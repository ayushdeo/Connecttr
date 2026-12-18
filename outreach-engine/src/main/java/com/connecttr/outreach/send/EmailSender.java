package com.connecttr.outreach.send;

import com.connecttr.outreach.model.OutboundMessage;

/** Hands one message to an email provider. */
public interface EmailSender {

    /** Provider name for logs (e.g. "gmail", "postmark", "log"). */
    String name();

    /**
     * Sends the message to {@code toEmail}; a follow-up goes into {@code thread}.
     *
     * @throws SendException when the provider refuses or cannot be reached
     */
    SendResult send(OutboundMessage message, String toEmail, ThreadRef thread) throws SendException;
}
