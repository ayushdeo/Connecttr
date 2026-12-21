package com.connecttr.outreach.worker;

import static org.assertj.core.api.Assertions.assertThat;
import static org.springframework.data.mongodb.core.query.Criteria.where;

import java.time.Clock;
import java.time.Duration;
import java.time.Instant;
import java.time.ZoneOffset;
import java.util.ArrayList;
import java.util.Date;
import java.util.List;
import java.util.concurrent.Callable;
import java.util.concurrent.ExecutorService;
import java.util.concurrent.Executors;

import org.bson.Document;
import org.junit.jupiter.api.BeforeEach;
import org.junit.jupiter.api.Test;
import org.springframework.data.mongodb.core.MongoTemplate;
import org.springframework.data.mongodb.core.query.Query;
import org.testcontainers.junit.jupiter.Container;
import org.testcontainers.junit.jupiter.Testcontainers;
import org.testcontainers.mongodb.MongoDBContainer;

import com.connecttr.outreach.config.OutreachProperties;
import com.connecttr.outreach.model.MessageStatus;
import com.connecttr.outreach.model.OutboundMessage;
import com.connecttr.outreach.send.EmailSender;
import com.connecttr.outreach.send.SendException;
import com.connecttr.outreach.send.SendResult;
import com.connecttr.outreach.send.ThreadRef;
import com.connecttr.outreach.store.MailboxQuota;
import com.connecttr.outreach.store.OrgGate;
import com.connecttr.outreach.store.OutboundStore;
import com.mongodb.client.MongoClients;

/** The send loop against a real MongoDB (Testcontainers; skipped when Docker isn't running). */
@Testcontainers(disabledWithoutDocker = true)
class OutreachWorkerIntegrationTest {

    @Container
    static final MongoDBContainer MONGO = new MongoDBContainer("mongo:7");

    private static final Instant NOW = Instant.parse("2026-12-14T15:00:00Z");

    private MongoTemplate mongo;
    private OutboundStore store;
    private MailboxQuota quota;
    private OrgGate orgs;
    private FakeSender sender;

    @BeforeEach
    void setUp() {
        mongo = new MongoTemplate(MongoClients.create(MONGO.getConnectionString()), "outreach_test");
        mongo.getDb().drop();
        store = new OutboundStore(mongo);
        store.ensureIndexes();
        quota = new MailboxQuota(mongo);
        orgs = new OrgGate(mongo);
        sender = new FakeSender();
        lead("lead1", "maya@brightside.example.com");
    }

    private OutreachWorker worker(int dailyCap) {
        var props = new OutreachProperties(Duration.ofSeconds(30), 20, Duration.ofMinutes(5), 3, dailyCap, 1000, "log",
                "test-worker", null, null, null, null);
        return new OutreachWorker(store, quota, orgs, sender, props, Clock.fixed(NOW, ZoneOffset.UTC));
    }

    private void lead(String id, String email) {
        mongo.insert(new Document("id", id).append("org_id", "orgA").append("email", email).append("status", "New"),
                OutboundStore.LEADS);
    }

    private void message(String id, String leadId, int step, int delayDays, Instant sendAfter) {
        mongo.insert(new Document("id", id).append("org_id", "orgA").append("campaign_id", "camp1")
                .append("lead_id", leadId).append("step", step).append("delay_days", delayDays)
                .append("from_email", "me@studio.example.com").append("subject", "Step " + step)
                .append("body", "Hello").append("status", MessageStatus.APPROVED)
                .append("send_after", sendAfter == null ? null : Date.from(sendAfter)).append("attempts", 0),
                OutboundStore.MESSAGES);
    }

    private Document msg(String id) {
        return mongo.findOne(new Query(where("id").is(id)), Document.class, OutboundStore.MESSAGES);
    }

    @Test
    void sendsDueStepAndSchedulesTheNextOne() {
        message("s1", "lead1", 1, 0, NOW.minusSeconds(60));
        message("s2", "lead1", 2, 3, null);

        assertThat(worker(30).runOnce()).isEqualTo(1);

        assertThat(sender.sent).containsExactly("s1->maya@brightside.example.com");
        Document s1 = msg("s1");
        assertThat(s1.getString("status")).isEqualTo(MessageStatus.SENT);
        assertThat(s1.getString("provider_msg_id")).isEqualTo("fake-s1");
        // step 2 is now due three days after step 1 went out
        assertThat(msg("s2").getDate("send_after").toInstant()).isEqualTo(NOW.plus(Duration.ofDays(3)));
        // the email shows up in the lead's thread, and the lead moved on
        Document email = mongo.findOne(new Query(where("outbound_message_id").is("s1")), Document.class, "emails");
        assertThat(email.getString("direction")).isEqualTo("outbound");
        Document lead = mongo.findOne(new Query(where("id").is("lead1")), Document.class, "leads");
        assertThat(lead.getString("status")).isEqualTo("Sent");
        // and analytics got one "sent" event for step 1
        Document event = mongo.findOne(new Query(where("type").is("sent")), Document.class, OutboundStore.EVENTS);
        assertThat(event.getString("lead_id")).isEqualTo("lead1");
        assertThat(event.getInteger("step")).isEqualTo(1);
    }

    @Test
    void followUpDoesNotMoveAnOpenedLeadBackToSent() {
        mongo.updateFirst(new Query(where("id").is("lead1")),
                new org.springframework.data.mongodb.core.query.Update().set("status", "Opened"), "leads");
        message("s2", "lead1", 2, 3, NOW.minusSeconds(5));
        worker(30).runOnce();
        Document lead = mongo.findOne(new Query(where("id").is("lead1")), Document.class, "leads");
        assertThat(lead.getString("status")).isEqualTo("Opened");
        assertThat(lead.getInteger("sequence_step")).isEqualTo(2);
    }

    @Test
    void notYetDueMessagesWait() {
        message("s1", "lead1", 1, 0, NOW.plusSeconds(600));
        assertThat(worker(30).runOnce()).isZero();
        assertThat(sender.sent).isEmpty();
    }

    @Test
    void replyStopsTheRestOfTheSequence() {
        mongo.updateFirst(new Query(where("id").is("lead1")),
                new org.springframework.data.mongodb.core.query.Update().set("sequence_active", false)
                        .set("sequence_reason_stopped", "replied"), "leads");
        message("s2", "lead1", 2, 3, NOW.minusSeconds(5));
        message("s3", "lead1", 3, 4, null);

        worker(30).runOnce();

        assertThat(sender.sent).isEmpty();
        assertThat(msg("s2").getString("status")).isEqualTo(MessageStatus.CANCELLED);
        assertThat(msg("s3").getString("status")).isEqualTo(MessageStatus.CANCELLED);
        assertThat(msg("s3").getString("last_error")).isEqualTo("replied");
    }

    @Test
    void dailyCapPushesExtraSendsToTomorrow() {
        for (int i = 1; i <= 3; i++) {
            lead("lead" + (i + 10), "p" + i + "@example.com");
            message("c" + i, "lead" + (i + 10), 1, 0, NOW.minusSeconds(100 - i));
        }

        worker(2).runOnce();

        assertThat(sender.sent).hasSize(2);
        Document waiting = msg("c3");
        assertThat(waiting.getString("status")).isEqualTo(MessageStatus.APPROVED);
        assertThat(waiting.getDate("send_after").toInstant()).isAfterOrEqualTo(Instant.parse("2026-12-15T00:00:00Z"));
        assertThat(waiting.getInteger("attempts")).isZero(); // waiting for the cap isn't a failed attempt
        assertThat(quota.used("orgA", "ME@studio.example.com", NOW.atZone(ZoneOffset.UTC).toLocalDate())).isEqualTo(2);
    }

    /** A message and lead for a real organization document. */
    private String orgMessage(String id, Document orgFields) {
        var orgId = new org.bson.types.ObjectId();
        mongo.insert(new Document(orgFields).append("_id", orgId), OrgGate.ORGS);
        addOrgMessage(id, orgId.toHexString(), "me@studio.example.com");
        return orgId.toHexString();
    }

    private void addOrgMessage(String id, String orgId, String from) {
        mongo.insert(new Document("id", "l-" + id).append("org_id", orgId).append("email", id + "@example.com")
                .append("status", "New"), OutboundStore.LEADS);
        mongo.insert(new Document("id", id).append("org_id", orgId).append("campaign_id", "c").append("lead_id", "l-" + id)
                .append("step", 1).append("delay_days", 0).append("from_email", from).append("subject", "Hi")
                .append("body", "Hello").append("status", MessageStatus.APPROVED)
                .append("send_after", Date.from(NOW.minusSeconds(60))).append("attempts", 0), OutboundStore.MESSAGES);
    }

    @Test
    void pausedOrClosingOrganizationsWaitWithoutLosingAttempts() {
        String paused = orgMessage("p1", new Document("sending_paused", new Document("reason", "bounces")));
        orgMessage("d1", new Document("delete_after", Date.from(NOW.plus(Duration.ofDays(7)))));

        worker(30).runOnce();

        assertThat(sender.sent).isEmpty();
        for (String id : List.of("p1", "d1")) {
            assertThat(msg(id).getString("status")).isEqualTo(MessageStatus.APPROVED);
            assertThat(msg(id).getInteger("attempts")).isZero();
            assertThat(msg(id).getDate("send_after").toInstant()).isAfter(NOW);
        }
        assertThat(orgs.used(paused, NOW.atZone(ZoneOffset.UTC).toLocalDate())).isZero();

        // resumed: it goes out on the next due poll
        mongo.updateFirst(new Query(where("_id").is(new org.bson.types.ObjectId(paused))),
                new org.springframework.data.mongodb.core.query.Update().unset("sending_paused"), OrgGate.ORGS);
        mongo.updateFirst(new Query(where("id").is("p1")), new org.springframework.data.mongodb.core.query.Update()
                .set("send_after", Date.from(NOW.minusSeconds(1))), OutboundStore.MESSAGES);
        worker(30).runOnce();
        assertThat(sender.sent).containsExactly("p1->p1@example.com");
    }

    @Test
    void organizationLimitCoversAllItsMailboxes() {
        String orgId = orgMessage("o1", new Document("limits", new Document("sends", 2)));
        addOrgMessage("o2", orgId, "second@studio.example.com");
        addOrgMessage("o3", orgId, "third@studio.example.com");

        worker(30).runOnce();

        assertThat(sender.sent).hasSize(2);
        assertThat(msg("o3").getString("last_error")).contains("daily limit of 2");
        assertThat(msg("o3").getDate("send_after").toInstant()).isAfterOrEqualTo(Instant.parse("2026-12-15T00:00:00Z"));
        assertThat(orgs.used(orgId, NOW.atZone(ZoneOffset.UTC).toLocalDate())).isEqualTo(2);
    }

    @Test
    void failedAndMailboxCappedSendsDontUseTheOrganizationLimit() {
        var day = NOW.atZone(ZoneOffset.UTC).toLocalDate();
        String orgId = orgMessage("f1", new Document("name", "Org"));
        worker(1).runOnce(); // takes the mailbox's only slot
        addOrgMessage("f2", orgId, "me@studio.example.com");
        worker(1).runOnce();
        assertThat(orgs.used(orgId, day)).isEqualTo(1);

        sender.failWith = new SendException("down", true);
        addOrgMessage("f3", orgId, "other@studio.example.com");
        worker(30).runOnce();
        assertThat(orgs.used(orgId, day)).isEqualTo(1);
    }

    @Test
    void everyPollLeavesAHeartbeat() {
        worker(30).poll();
        Document beat = mongo.findById("engine", Document.class, OrgGate.STATUS);
        assertThat(beat.getDate("at").toInstant()).isEqualTo(NOW);
        assertThat(beat.get("error")).isNull();
    }

    @Test
    void transientErrorRetriesThenFails() {
        sender.failWith = new SendException("Postmark HTTP 503", true);
        message("s1", "lead1", 1, 0, NOW.minusSeconds(60));

        worker(30).runOnce();
        Document afterFirst = msg("s1");
        assertThat(afterFirst.getString("status")).isEqualTo(MessageStatus.APPROVED);
        assertThat(afterFirst.getDate("send_after").toInstant()).isEqualTo(NOW.plus(Duration.ofMinutes(2)));
        assertThat(quota.used("orgA", "me@studio.example.com", NOW.atZone(ZoneOffset.UTC).toLocalDate())).isZero();

        // the third attempt is the last one
        mongo.updateFirst(new Query(where("id").is("s1")),
                new org.springframework.data.mongodb.core.query.Update().set("attempts", 2)
                        .set("send_after", Date.from(NOW.minusSeconds(1))), OutboundStore.MESSAGES);
        worker(30).runOnce();
        assertThat(msg("s1").getString("status")).isEqualTo(MessageStatus.FAILED);
    }

    @Test
    void permanentErrorFailsAtOnce() {
        sender.failWith = new SendException("Postmark HTTP 422: Inactive recipient", false);
        message("s1", "lead1", 1, 0, NOW.minusSeconds(60));
        worker(30).runOnce();
        assertThat(msg("s1").getString("status")).isEqualTo(MessageStatus.FAILED);
        assertThat(msg("s1").getString("last_error")).contains("Inactive recipient");
    }

    @Test
    void crashedMidSendGoesToReviewNotResent() {
        message("s1", "lead1", 1, 0, NOW.minusSeconds(60));
        mongo.updateFirst(new Query(where("id").is("s1")),
                new org.springframework.data.mongodb.core.query.Update().set("status", MessageStatus.SENDING)
                        .set("lease_until", Date.from(NOW.minusSeconds(1))), OutboundStore.MESSAGES);

        worker(30).runOnce();

        assertThat(sender.sent).isEmpty();
        assertThat(msg("s1").getString("status")).isEqualTo(MessageStatus.NEEDS_REVIEW);
    }

    @Test
    void otherOrgsLeadIsNeverUsed() {
        mongo.insert(new Document("id", "leadX").append("org_id", "orgB").append("email", "x@example.com"),
                OutboundStore.LEADS);
        message("s1", "leadX", 1, 0, NOW.minusSeconds(60)); // orgA message pointing at orgB's lead
        worker(30).runOnce();
        assertThat(sender.sent).isEmpty();
        assertThat(msg("s1").getString("status")).isEqualTo(MessageStatus.FAILED);
    }

    @Test
    void concurrentWorkersNeverSendTheSameMessageTwice() throws Exception {
        for (int i = 0; i < 40; i++) {
            lead("bulk" + i, "b" + i + "@example.com");
            message("b" + i, "bulk" + i, 1, 0, NOW.minusSeconds(60));
        }
        ExecutorService pool = Executors.newFixedThreadPool(4);
        List<Callable<Integer>> workers = new ArrayList<>();
        for (int w = 0; w < 4; w++) {
            workers.add(() -> worker(1000).runOnce());
        }
        int handled = pool.invokeAll(workers).stream().mapToInt(f -> {
            try {
                return f.get();
            } catch (Exception e) {
                throw new IllegalStateException(e);
            }
        }).sum();
        pool.shutdown();

        assertThat(handled).isEqualTo(40);
        assertThat(sender.sent).hasSize(40).doesNotHaveDuplicates();
    }

    @Test
    void mailboxCapHoldsUnderConcurrency() throws Exception {
        var day = NOW.atZone(ZoneOffset.UTC).toLocalDate();
        ExecutorService pool = Executors.newFixedThreadPool(8);
        List<Callable<Boolean>> takers = new ArrayList<>();
        for (int i = 0; i < 50; i++) {
            takers.add(() -> quota.tryAcquire("orgA", "me@studio.example.com", day, 7));
        }
        long granted = pool.invokeAll(takers).stream().filter(f -> {
            try {
                return f.get();
            } catch (Exception e) {
                throw new IllegalStateException(e);
            }
        }).count();
        pool.shutdown();

        assertThat(granted).isEqualTo(7);
        assertThat(quota.used("orgA", "me@studio.example.com", day)).isEqualTo(7);
    }

    /** Records sends instead of emailing; can be told to fail. */
    @Test
    void followUpsGoIntoTheFirstEmailsThread() {
        message("s1", "lead1", 1, 0, NOW.minusSeconds(60));
        worker(30).runOnce();
        Document s1 = msg("s1");
        assertThat(s1.getString("thread_id")).isEqualTo("thread-lead1");
        assertThat(s1.getString("rfc_message_id")).isEqualTo("<s1@x>");

        message("s2", "lead1", 2, 0, NOW.minusSeconds(30));
        worker(30).runOnce();
        assertThat(sender.threads.get(0)).isEqualTo(ThreadRef.NONE);
        assertThat(sender.threads.get(1).threadId()).isEqualTo("thread-lead1");
        assertThat(sender.threads.get(1).inReplyTo()).isEqualTo("<s1@x>");
        assertThat(msg("s2").getList("references", String.class)).containsExactly("<s1@x>");
    }

    static class FakeSender implements EmailSender {
        final List<String> sent = java.util.Collections.synchronizedList(new ArrayList<>());
        final List<ThreadRef> threads = java.util.Collections.synchronizedList(new ArrayList<>());
        SendException failWith;

        @Override
        public String name() {
            return "fake";
        }

        @Override
        public SendResult send(OutboundMessage m, String toEmail, ThreadRef thread) throws SendException {
            if (failWith != null) throw failWith;
            sent.add(m.id() + "->" + toEmail);
            threads.add(thread);
            return new SendResult("fake", "fake-" + m.id(), "thread-" + m.leadId(), "<" + m.id() + "@x>");
        }
    }
}
