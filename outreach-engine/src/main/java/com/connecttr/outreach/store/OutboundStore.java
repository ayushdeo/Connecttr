package com.connecttr.outreach.store;

import static org.springframework.data.mongodb.core.query.Criteria.where;

import java.time.Duration;
import java.time.Instant;
import java.util.Date;
import java.util.Optional;
import java.util.UUID;

import org.bson.Document;
import org.springframework.data.domain.Sort;
import org.springframework.data.mongodb.core.FindAndModifyOptions;
import org.springframework.data.mongodb.core.MongoTemplate;
import org.springframework.data.mongodb.core.index.Index;
import org.springframework.data.mongodb.core.query.Query;
import org.springframework.data.mongodb.core.query.Update;
import org.springframework.stereotype.Component;

import com.connecttr.outreach.model.MessageStatus;
import com.connecttr.outreach.model.OutboundMessage;
import com.connecttr.outreach.send.SendResult;
import com.connecttr.outreach.send.ThreadRef;

/**
 * Every read and write this service makes to MongoDB. Status changes are
 * conditional updates on the current status, so two workers can never send the
 * same message: only the one whose claim matched {@code approved} owns it.
 */
@Component
public class OutboundStore {

    public static final String MESSAGES = "outbound_messages";
    public static final String LEADS = "leads";
    public static final String EMAILS = "emails";
    public static final String EVENTS = "events";

    private final MongoTemplate mongo;

    public OutboundStore(MongoTemplate mongo) {
        this.mongo = mongo;
    }

    /** Indexes this service relies on (the Python index script creates the same ones). */
    public void ensureIndexes() {
        var ops = mongo.indexOps(MESSAGES);
        ops.createIndex(new Index().on("id", Sort.Direction.ASC).unique());
        // one message per lead, campaign and step: approving twice can't double-send
        ops.createIndex(new Index().on("org_id", Sort.Direction.ASC).on("campaign_id", Sort.Direction.ASC)
                .on("lead_id", Sort.Direction.ASC).on("step", Sort.Direction.ASC).unique());
        ops.createIndex(new Index().on("status", Sort.Direction.ASC).on("send_after", Sort.Direction.ASC));
    }

    /**
     * Atomically takes the oldest due approved message and marks it {@code sending}
     * with a lease, or returns empty if nothing is due.
     */
    public Optional<OutboundMessage> claimNextDue(Instant now, String workerId, Duration lease) {
        Query q = new Query(where("status").is(MessageStatus.APPROVED).and("send_after").lte(Date.from(now)))
                .with(Sort.by(Sort.Direction.ASC, "send_after"));
        Update u = new Update()
                .set("status", MessageStatus.SENDING)
                .set("worker_id", workerId)
                .set("lease_until", Date.from(now.plus(lease)))
                .set("updated_at", Date.from(now))
                .inc("attempts", 1);
        Document doc = mongo.findAndModify(q, u, FindAndModifyOptions.options().returnNew(true), Document.class, MESSAGES);
        return Optional.ofNullable(doc).map(OutboundMessage::from);
    }

    public void markSent(OutboundMessage m, SendResult result, ThreadRef thread, Instant now) {
        Update u = new Update()
                .set("status", MessageStatus.SENT)
                .set("provider", result.provider())
                .set("provider_msg_id", result.providerId())
                .set("sent_at", Date.from(now))
                .set("last_error", null)
                .unset("lease_until");
        threadFields(m, result, thread).forEach(u::set);
        update(m, MessageStatus.SENDING, u);
    }

    /** Our Message-ID, the References chain and (Gmail only) the thread id, so later steps and replies stay in one thread. */
    private static java.util.Map<String, Object> threadFields(OutboundMessage m, SendResult result, ThreadRef thread) {
        java.util.Map<String, Object> f = new java.util.LinkedHashMap<>();
        if (result.threadId() == null && result.rfcMessageId() == null) {
            return f;
        }
        java.util.List<String> refs = new java.util.ArrayList<>(thread.references());
        if (thread.isReply()) {
            refs.add(thread.inReplyTo());
        }
        if (result.threadId() != null) {
            f.put("thread_id", result.threadId()); // left out for Postmark: Python's Gmail lookup keys on it
        }
        f.put("rfc_message_id", result.rfcMessageId());
        f.put("references", refs.subList(Math.max(0, refs.size() - 10), refs.size()));
        f.put("mailbox_email", m.fromEmail() == null ? null : m.fromEmail().trim().toLowerCase());
        return f;
    }

    /** Thread of the latest earlier step we know the Message-ID of (Gmail or Postmark), or {@link ThreadRef#NONE}. */
    public ThreadRef threadRefFor(OutboundMessage m) {
        if (m.step() <= 1) {
            return ThreadRef.NONE;
        }
        Query q = new Query(where("org_id").is(m.orgId()).and("campaign_id").is(m.campaignId())
                .and("lead_id").is(m.leadId()).and("status").is(MessageStatus.SENT).and("step").lt(m.step())
                .and("rfc_message_id").ne(null)).with(Sort.by(Sort.Direction.DESC, "step"));
        Document prev = mongo.findOne(q, Document.class, MESSAGES);
        if (prev == null) {
            return ThreadRef.NONE;
        }
        return new ThreadRef(prev.getString("thread_id"), prev.getString("rfc_message_id"),
                prev.getList("references", String.class, java.util.List.of()));
    }

    /** Puts the message back in the queue to try again at {@code retryAt}. */
    public void reschedule(OutboundMessage m, Instant retryAt, String reason, boolean countsAsAttempt) {
        Update u = new Update()
                .set("status", MessageStatus.APPROVED)
                .set("send_after", Date.from(retryAt))
                .set("last_error", reason)
                .unset("lease_until");
        if (!countsAsAttempt) {
            u.inc("attempts", -1); // waiting for the mailbox cap is not a failed attempt
        }
        update(m, MessageStatus.SENDING, u);
    }

    public void markFailed(OutboundMessage m, String reason) {
        update(m, MessageStatus.SENDING, new Update()
                .set("status", MessageStatus.FAILED)
                .set("last_error", reason)
                .unset("lease_until"));
    }

    /** Cancels this message and every unsent later step for the same lead and campaign. */
    public long cancelSequence(OutboundMessage m, String reason, Instant now) {
        Query q = new Query(where("org_id").is(m.orgId()).and("campaign_id").is(m.campaignId())
                .and("lead_id").is(m.leadId())
                .and("status").in(MessageStatus.DRAFT, MessageStatus.APPROVED, MessageStatus.SENDING)
                .and("step").gte(m.step()));
        Update u = new Update().set("status", MessageStatus.CANCELLED).set("last_error", reason)
                .set("updated_at", Date.from(now)).unset("lease_until");
        return mongo.updateMulti(q, u, MESSAGES).getModifiedCount();
    }

    /**
     * Once step N is sent, step N+1 (if approved and not yet scheduled) becomes
     * due {@code delay_days} after now.
     */
    public void scheduleNextStep(OutboundMessage sent, Instant now) {
        Query q = new Query(where("org_id").is(sent.orgId()).and("campaign_id").is(sent.campaignId())
                .and("lead_id").is(sent.leadId()).and("step").is(sent.step() + 1)
                .and("status").is(MessageStatus.APPROVED).and("send_after").is(null));
        Document next = mongo.findOne(q, Document.class, MESSAGES);
        if (next == null) {
            return;
        }
        int delayDays = OutboundMessage.from(next).delayDays();
        mongo.updateFirst(q, new Update().set("send_after", Date.from(now.plus(Duration.ofDays(delayDays))))
                .set("updated_at", Date.from(now)), MESSAGES);
    }

    /**
     * Messages whose worker stopped mid-send (crash, deploy). The provider may or
     * may not have sent them, so they go to a person instead of being resent.
     */
    public long parkExpiredLeases(Instant now) {
        Query q = new Query(where("status").is(MessageStatus.SENDING).and("lease_until").lt(Date.from(now)));
        Update u = new Update().set("status", MessageStatus.NEEDS_REVIEW)
                .set("last_error", "worker stopped during send; check the mailbox before resending")
                .set("updated_at", Date.from(now)).unset("lease_until");
        return mongo.updateMulti(q, u, MESSAGES).getModifiedCount();
    }

    /** The lead document, matched by public id or by Mongo _id, always within the org. */
    public Optional<Document> findLead(String orgId, String leadId) {
        Query q = new Query(where("org_id").is(orgId).and("id").is(leadId));
        Document lead = mongo.findOne(q, Document.class, LEADS);
        if (lead == null && org.bson.types.ObjectId.isValid(leadId)) {
            lead = mongo.findOne(new Query(where("org_id").is(orgId).and("_id").is(new org.bson.types.ObjectId(leadId))),
                    Document.class, LEADS);
        }
        return Optional.ofNullable(lead);
    }

    /** Writes the sent email into the lead's thread and moves the lead to Sent. */
    public void recordSentEmail(OutboundMessage m, Document lead, String toEmail, SendResult result,
                                ThreadRef thread, Instant now) {
        String provider = result.provider();
        String providerMessageId = result.providerId();
        Document email = new Document()
                .append("id", UUID.randomUUID().toString().replace("-", ""))
                .append("org_id", m.orgId())
                .append("lead_id", m.leadId())
                .append("campaign_id", m.campaignId())
                .append("direction", "outbound")
                .append("provider", provider)
                .append("provider_msg_id", providerMessageId)
                .append("to_email", toEmail)
                .append("from_email", m.fromEmail())
                .append("subject", m.subject())
                .append("text", m.fullBody())
                .append("sequence_step", m.step())
                .append("outbound_message_id", m.id())
                // the Python API stores epoch seconds here (time.time())
                .append("created_at", now.toEpochMilli() / 1000.0)
                .append("events", new java.util.ArrayList<>());
        threadFields(m, result, thread).forEach(email::append);
        mongo.insert(email, EMAILS);

        Query byId = new Query(where("_id").is(lead.get("_id")).and("org_id").is(m.orgId()));
        mongo.updateFirst(byId, new Update().set("sequence_step", m.step())
                .set("last_contacted_at", now.toEpochMilli() / 1000.0), LEADS);
        // a follow-up must not move an "Opened" or "Responded" lead back to "Sent"
        Query notContactedYet = new Query(where("_id").is(lead.get("_id")).and("org_id").is(m.orgId())
                .orOperator(where("status").exists(false), where("status").in("New", "Needs Email", "Sent")));
        mongo.updateFirst(notContactedYet, new Update().set("status", "Sent"), LEADS);

        // one analytics event per send, same shape the Python API writes (app/services/events.py)
        mongo.insert(new Document()
                .append("id", UUID.randomUUID().toString().replace("-", ""))
                .append("org_id", m.orgId())
                .append("type", "sent")
                .append("lead_id", m.leadId())
                .append("campaign_id", m.campaignId())
                .append("step", m.step())
                .append("variant", null)
                .append("at", Date.from(now))
                .append("meta", new Document("provider", provider).append("message_id", m.id())), EVENTS);
    }

    private void update(OutboundMessage m, String expectedStatus, Update u) {
        u.set("updated_at", new Date());
        mongo.updateFirst(new Query(where("id").is(m.id()).and("status").is(expectedStatus)), u, MESSAGES);
    }
}
