package com.connecttr.outreach.worker;

import java.util.Set;

import org.bson.Document;

/**
 * When a lead's sequence must stop. The Python API's reply and bounce webhooks
 * set these fields; this service checks them right before every send.
 */
final class StopRules {

    /** Lead statuses that mean a person is already talking to them. */
    private static final Set<String> ENGAGED = Set.of("Replied", "Responded", "Meeting booked", "Won", "Lost");

    private StopRules() {
    }

    /** Why this lead must not get another sequence email, or null if sending is fine. */
    static String reasonToStop(Document lead) {
        if (Boolean.TRUE.equals(lead.getBoolean("do_not_contact"))) {
            return "do_not_contact";
        }
        if (Boolean.FALSE.equals(lead.getBoolean("sequence_active"))) {
            String why = lead.getString("sequence_reason_stopped");
            return why == null ? "sequence stopped" : why;
        }
        String status = lead.getString("status");
        if (status != null && ENGAGED.contains(status)) {
            return "lead status is " + status;
        }
        return null;
    }
}
