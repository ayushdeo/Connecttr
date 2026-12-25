package com.connecttr.outreach.store;

import static org.springframework.data.mongodb.core.query.Criteria.where;

import java.time.LocalDate;
import java.time.ZoneOffset;
import java.util.Date;
import java.util.Locale;

import org.bson.Document;
import org.springframework.dao.DuplicateKeyException;
import org.springframework.data.mongodb.core.MongoTemplate;
import org.springframework.data.mongodb.core.query.Query;
import org.springframework.data.mongodb.core.query.Update;
import org.springframework.stereotype.Component;

/**
 * Per-mailbox daily send counter in {@code mailbox_usage}, one document per
 * org + from address + UTC day. Taking a slot is a single conditional update,
 * so concurrent workers can't push a mailbox past its cap.
 */
@Component
public class MailboxQuota {

    public static final String COLLECTION = "mailbox_usage";

    private final MongoTemplate mongo;

    public MailboxQuota(MongoTemplate mongo) {
        this.mongo = mongo;
    }

    /** Takes one send slot for today; false if the mailbox already hit {@code cap}. */
    public boolean tryAcquire(String orgId, String fromEmail, LocalDate day, int cap) {
        if (cap < 1) {
            return false;
        }
        String key = key(orgId, fromEmail, day);
        if (incrementUnderCap(key, cap)) {
            return true;
        }
        try {
            // first send of the day for this mailbox
            mongo.insert(new Document("_id", key).append("org_id", orgId).append("from_email", normalize(fromEmail))
                    .append("day", day.toString()).append("count", 1)
                    .append("created_at", Date.from(day.atStartOfDay().toInstant(ZoneOffset.UTC))), COLLECTION);
            return true;
        } catch (DuplicateKeyException createdMeanwhile) {
            // Another worker created today's counter between our update and insert:
            // that doesn't mean the cap is reached, so try the conditional update again.
            return incrementUnderCap(key, cap);
        }
    }

    private boolean incrementUnderCap(String key, int cap) {
        Query underCap = new Query(where("_id").is(key).and("count").lt(cap));
        return mongo.updateFirst(underCap, new Update().inc("count", 1), COLLECTION).getMatchedCount() == 1;
    }

    /** Gives a slot back when the send it was taken for did not happen. */
    public void release(String orgId, String fromEmail, LocalDate day) {
        mongo.updateFirst(new Query(where("_id").is(key(orgId, fromEmail, day)).and("count").gt(0)),
                new Update().inc("count", -1), COLLECTION);
    }

    public int used(String orgId, String fromEmail, LocalDate day) {
        Document d = mongo.findById(key(orgId, fromEmail, day), Document.class, COLLECTION);
        return d == null ? 0 : ((Number) d.get("count")).intValue();
    }

    static String key(String orgId, String fromEmail, LocalDate day) {
        return orgId + "|" + normalize(fromEmail) + "|" + day;
    }

    private static String normalize(String email) {
        return email == null ? "" : email.trim().toLowerCase(Locale.ROOT);
    }
}
