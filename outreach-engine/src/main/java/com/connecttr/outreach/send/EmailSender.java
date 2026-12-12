package com.connecttr.outreach.send;

import com.connecttr.outreach.model.OutboundMessage;

/** Hands one message to an email provider. */
public interface EmailSender {

    /** Provider name stored on the sent message (e.g. "postmark", "log"). */
    String name();

    /**
     * Sends the message to {@code toEmail}.
     *
     * @return the provider's message id
     * @throws SendException when the provider refuses or cannot be reached
     */
    String send(OutboundMessage message, String toEmail) throws SendException;
}
