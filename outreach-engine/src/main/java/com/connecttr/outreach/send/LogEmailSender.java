package com.connecttr.outreach.send;

import java.util.UUID;

import org.slf4j.Logger;
import org.slf4j.LoggerFactory;

import com.connecttr.outreach.model.OutboundMessage;

/** Dry run: logs the email instead of sending it. The default until a provider is configured. */
public class LogEmailSender implements EmailSender {

    private static final Logger log = LoggerFactory.getLogger(LogEmailSender.class);

    @Override
    public String name() {
        return "log";
    }

    @Override
    public SendResult send(OutboundMessage message, String toEmail, ThreadRef thread) {
        String id = "log-" + UUID.randomUUID();
        log.info("[dry run] would send step {} of campaign {} to {} from {}: {}",
                message.step(), message.campaignId(), toEmail, message.fromEmail(), message.subject());
        return SendResult.of(name(), id);
    }
}
