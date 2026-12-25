package com.connecttr.outreach.model;

/**
 * Lifecycle of an outbound message. The Python API creates drafts and approves
 * them; this service moves approved messages through the rest.
 *
 * <pre>
 * draft -> approved -> sending -> sent
 *                         |-> approved (retry later, or mailbox cap reached)
 *                         |-> failed (permanent error or out of attempts)
 *                         |-> needs_review (worker died mid-send; never resent automatically)
 * approved -> cancelled (lead replied, bounced or unsubscribed)
 * </pre>
 */
public final class MessageStatus {
    public static final String DRAFT = "draft";
    public static final String APPROVED = "approved";
    public static final String SENDING = "sending";
    public static final String SENT = "sent";
    public static final String FAILED = "failed";
    public static final String CANCELLED = "cancelled";
    public static final String NEEDS_REVIEW = "needs_review";

    private MessageStatus() {
    }
}
