package com.connecttr.outreach.worker;

import static org.springframework.data.mongodb.core.query.Criteria.where;

import java.nio.charset.StandardCharsets;
import java.time.Clock;
import java.time.Duration;
import java.util.Base64;
import java.util.HashMap;
import java.util.LinkedHashMap;
import java.util.Map;
import java.util.Optional;

import org.bson.Document;
import org.slf4j.Logger;
import org.slf4j.LoggerFactory;
import org.springframework.data.domain.Sort;
import org.springframework.data.mongodb.core.MongoTemplate;
import org.springframework.data.mongodb.core.query.Query;
import org.springframework.scheduling.annotation.Scheduled;
import org.springframework.stereotype.Component;

import com.connecttr.outreach.model.MessageStatus;
import com.connecttr.outreach.send.GmailClient;
import com.connecttr.outreach.send.SendException;
import com.connecttr.outreach.store.MailboxStore;
import com.connecttr.outreach.store.OutboundStore;

import tools.jackson.databind.JsonNode;

/**
 * Replies to Gmail sends land in the user's inbox, not in a webhook. Every few
 * minutes this reads the threads we started in the last 30 days and hands each
 * new message from someone else to the Python API (reply, or a bounce from
 * mailer-daemon). The API ignores ones it has already stored.
 */
@Component
public class ReplyPoller {

    private static final Logger log = LoggerFactory.getLogger(ReplyPoller.class);
    static final Duration WINDOW = Duration.ofDays(30);

    private final MongoTemplate mongo;
    private final MailboxStore mailboxes;
    private final GmailClient gmail;
    private final ApiClient api;
    private final Clock clock;

    public ReplyPoller(MongoTemplate mongo, MailboxStore mailboxes, GmailClient gmail, ApiClient api, Clock clock) {
        this.mongo = mongo;
        this.mailboxes = mailboxes;
        this.gmail = gmail;
        this.api = api;
        this.clock = clock;
    }

    @Scheduled(fixedDelayString = "${outreach.reply-poll-interval:5m}", initialDelayString = "20s")
    public void poll() {
        if (!gmail.configured() || !api.configured()) {
            return;
        }
        try {
            int found = runOnce();
            if (found > 0) {
                log.info("reply poller handed {} new message(s) to the API", found);
            }
        } catch (RuntimeException e) {
            log.error("reply poll failed", e);
        }
    }

    /** One pass. Returns how many new messages were posted to the API. */
    public int runOnce() {
        Query q = new Query(where("status").is(MessageStatus.SENT).and("thread_id").ne(null)
                .and("sent_at").gte(java.util.Date.from(clock.instant().minus(WINDOW))))
                .with(Sort.by(Sort.Direction.DESC, "sent_at")).limit(2000);
        Map<String, Document> threads = new LinkedHashMap<>();
        for (Document m : mongo.find(q, Document.class, OutboundStore.MESSAGES)) {
            threads.putIfAbsent(m.getString("org_id") + "|" + m.getString("thread_id"), m);
        }
        Map<String, Optional<Document>> boxes = new HashMap<>();
        int posted = 0;
        for (Document m : threads.values()) {
            String boxKey = m.getString("org_id") + "|" + m.getString("mailbox_email");
            Optional<Document> mb = boxes.computeIfAbsent(boxKey,
                    k -> mailboxes.find(m.getString("org_id"), m.getString("mailbox_email")));
            if (mb.isEmpty() || "reconnect".equals(mb.get().getString("status"))
                    || Boolean.FALSE.equals(mb.get().getBoolean("can_read_replies"))) {
                continue;
            }
            try {
                posted += checkThread(m, mb.get());
            } catch (SendException e) {
                if (e.needsUser()) {
                    boxes.put(boxKey, Optional.empty()); // skip this mailbox's other threads this pass
                }
                log.warn("could not read thread {}: {}", m.getString("thread_id"), e.getMessage());
            }
        }
        return posted;
    }

    int checkThread(Document sent, Document mailbox) throws SendException {
        JsonNode thread = gmail.thread(mailbox, sent.getString("thread_id"));
        if (thread == null) {
            return 0;
        }
        String own = mailbox.getString("email").toLowerCase();
        int posted = 0;
        for (JsonNode msg : thread.path("messages")) {
            Map<String, String> h = headers(msg.path("payload"));
            String from = h.getOrDefault("from", "");
            if (from.toLowerCase().contains(own)) {
                continue; // ours
            }
            String gmailId = msg.path("id").asString("");
            if (mongo.exists(new Query(where("provider").is("gmail").and("provider_msg_id").is(gmailId)
                    .and("org_id").is(sent.getString("org_id"))), OutboundStore.EMAILS)) {
                continue; // already stored
            }
            String f = from.toLowerCase();
            boolean bounce = f.contains("mailer-daemon") || f.contains("postmaster@");
            Map<String, Object> body = new LinkedHashMap<>();
            body.put("org_id", sent.getString("org_id"));
            body.put("lead_id", sent.getString("lead_id"));
            body.put("campaign_id", sent.getString("campaign_id"));
            body.put("kind", bounce ? "bounce" : "reply");
            body.put("gmail_message_id", gmailId);
            body.put("rfc_message_id", h.get("message-id"));
            body.put("thread_id", sent.getString("thread_id"));
            body.put("mailbox_email", own);
            body.put("sender", from);
            body.put("subject", h.getOrDefault("subject", ""));
            body.put("text", plainText(msg.path("payload"), msg.path("snippet").asString("")));
            try {
                String status = api.postInbound(body);
                if (!"duplicate".equals(status)) {
                    posted++;
                }
            } catch (java.io.IOException e) {
                log.warn("API refused reply {}: {}", gmailId, e.getMessage());
            } catch (InterruptedException e) {
                Thread.currentThread().interrupt();
                return posted;
            }
        }
        return posted;
    }

    static Map<String, String> headers(JsonNode payload) {
        Map<String, String> out = new HashMap<>();
        for (JsonNode h : payload.path("headers")) {
            out.putIfAbsent(h.path("name").asString("").toLowerCase(), h.path("value").asString(""));
        }
        return out;
    }

    /** The first text/plain part, decoded; the snippet if there is none. Quoted history is left for the API. */
    static String plainText(JsonNode payload, String fallback) {
        if (payload.path("mimeType").asString("").equals("text/plain")) {
            String data = payload.path("body").path("data").asString("");
            if (!data.isEmpty()) {
                return new String(Base64.getUrlDecoder().decode(data), StandardCharsets.UTF_8);
            }
        }
        for (JsonNode part : payload.path("parts")) {
            String t = plainText(part, null);
            if (t != null) {
                return t;
            }
        }
        return fallback;
    }
}
