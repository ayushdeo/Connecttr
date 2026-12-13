package com.connecttr.outreach.model;

import java.time.Instant;
import java.util.Date;

import org.bson.Document;

/**
 * One email of a lead's sequence, as stored in {@code outbound_messages}.
 * Field names are snake_case because the Python API writes the same documents.
 */
public record OutboundMessage(
        String id,
        String orgId,
        String campaignId,
        String leadId,
        int step,
        int delayDays,
        String fromEmail,
        String toEmail,
        String subject,
        String body,
        String status,
        Instant sendAfter,
        int attempts,
        String footer,
        String unsubscribeUrl) {

    /** Body as sent: the approved text plus the compliance footer (postal address, unsubscribe link). */
    public String fullBody() {
        String text = body == null ? "" : body;
        return footer == null || footer.isBlank() ? text : text.stripTrailing() + "\n" + footer;
    }

    public static OutboundMessage from(Document d) {
        return new OutboundMessage(
                d.getString("id"),
                d.getString("org_id"),
                d.getString("campaign_id"),
                d.getString("lead_id"),
                intValue(d.get("step"), 1),
                intValue(d.get("delay_days"), 0),
                d.getString("from_email"),
                d.getString("to_email"),
                d.getString("subject"),
                d.getString("body"),
                d.getString("status"),
                instant(d.get("send_after")),
                intValue(d.get("attempts"), 0),
                d.getString("footer"),
                d.getString("unsubscribe_url"));
    }

    private static int intValue(Object v, int fallback) {
        return v instanceof Number n ? n.intValue() : fallback;
    }

    private static Instant instant(Object v) {
        return v instanceof Date date ? date.toInstant() : null;
    }
}
