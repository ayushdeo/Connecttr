package com.connecttr.outreach.store;

import static org.springframework.data.mongodb.core.query.Criteria.where;

import java.time.Instant;
import java.time.LocalDate;
import java.time.ZoneOffset;
import java.util.Date;

import org.bson.Document;
import org.bson.types.ObjectId;
import org.springframework.dao.DuplicateKeyException;
import org.springframework.data.mongodb.core.MongoTemplate;
import org.springframework.data.mongodb.core.query.Query;
import org.springframework.data.mongodb.core.query.Update;
import org.springframework.stereotype.Component;

/**
 * Whether an organization may send right now. Shares its documents with the
 * Python API ({@code app/services/org_limits.py}): the pause and deletion flags
 * on {@code organizations}, and the daily counter in {@code org_usage}
 * ({@code org|sends|day}), so Email Hub sends and sequences use one allowance.
 */
@Component
public class OrgGate {

    public static final String ORGS = "organizations";
    public static final String USAGE = "org_usage";
    public static final String STATUS = "service_status";

    private final MongoTemplate mongo;

    public OrgGate(MongoTemplate mongo) {
        this.mongo = mongo;
    }

    /** Null if the organization may send, otherwise why its messages have to wait. */
    public String holdReason(String orgId) {
        Document org = org(orgId);
        if (org == null) {
            return null;
        }
        if (org.get("delete_after") != null) {
            return "organization is scheduled for deletion";
        }
        return org.get("sending_paused") != null ? "cold email is paused for this organization" : null;
    }

    /** The organization's own daily limit ({@code limits.sends}) or the default. */
    public int dailyCap(String orgId, int defaultCap) {
        Document org = org(orgId);
        return org != null && org.get("limits") instanceof Document limits && limits.get("sends") instanceof Number n
                ? n.intValue() : defaultCap;
    }

    /** Takes one of today's sends; false if the organization is at {@code cap}. */
    public boolean tryAcquire(String orgId, LocalDate day, int cap) {
        if (cap < 1) {
            return false;
        }
        String key = key(orgId, day);
        if (incrementUnderCap(key, cap)) {
            return true;
        }
        try {
            mongo.insert(new Document("_id", key).append("org_id", orgId).append("kind", "sends")
                    .append("day", day.toString()).append("count", 1)
                    .append("created_at", Date.from(day.atStartOfDay().toInstant(ZoneOffset.UTC))), USAGE);
            return true;
        } catch (DuplicateKeyException existsAlready) {
            // at the cap, or created by another sender since our update: try once more
            return incrementUnderCap(key, cap);
        }
    }

    /** Gives a send back when it did not happen. */
    public void release(String orgId, LocalDate day) {
        mongo.updateFirst(new Query(where("_id").is(key(orgId, day)).and("count").gt(0)),
                new Update().inc("count", -1), USAGE);
    }

    public int used(String orgId, LocalDate day) {
        Document d = mongo.findById(key(orgId, day), Document.class, USAGE);
        return d == null ? 0 : ((Number) d.get("count")).intValue();
    }

    /** Sign of life for the API's monitoring; {@code error} is the last poll's failure, or null. */
    public void heartbeat(Instant now, String error) {
        mongo.upsert(new Query(where("_id").is("engine")),
                new Update().set("at", Date.from(now)).set("error", error), STATUS);
    }

    private boolean incrementUnderCap(String key, int cap) {
        return mongo.updateFirst(new Query(where("_id").is(key).and("count").lt(cap)), new Update().inc("count", 1),
                USAGE).getMatchedCount() == 1;
    }

    private Document org(String orgId) {
        if (orgId == null || !ObjectId.isValid(orgId)) {
            return null;
        }
        return mongo.findById(new ObjectId(orgId), Document.class, ORGS);
    }

    static String key(String orgId, LocalDate day) {
        return orgId + "|sends|" + day;
    }
}
