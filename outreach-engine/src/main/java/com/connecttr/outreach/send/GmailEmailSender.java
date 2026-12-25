package com.connecttr.outreach.send;

import java.time.Clock;
import java.time.ZonedDateTime;
import java.util.LinkedHashMap;
import java.util.Map;
import java.util.Optional;

import org.bson.Document;

import com.connecttr.outreach.model.OutboundMessage;
import com.connecttr.outreach.store.MailboxStore;

import tools.jackson.databind.JsonNode;

/**
 * Sends from the user's own Gmail / Google Workspace mailbox when the message's
 * from address is a connected mailbox. Anything else waits, with the reason on the
 * message, so nothing leaves from an address the user didn't connect.
 */
public class GmailEmailSender implements EmailSender {

    private final GmailClient gmail;
    private final MailboxStore mailboxes;
    private final Clock clock;

    public GmailEmailSender(GmailClient gmail, MailboxStore mailboxes, Clock clock) {
        this.gmail = gmail;
        this.mailboxes = mailboxes;
        this.clock = clock;
    }

    @Override
    public String name() {
        return "gmail";
    }

    @Override
    public SendResult send(OutboundMessage m, String toEmail, ThreadRef thread) throws SendException {
        Optional<Document> mailbox = mailboxes.find(m.orgId(), m.fromEmail());
        // Hold the message: logging it instead would mark an email as sent that never left
        if (!gmail.configured()) {
            throw SendException.needsUser("Gmail sending isn't set up on the server (MAILBOX_TOKEN_KEY and Google client)");
        }
        if (mailbox.isEmpty()) {
            throw SendException.needsUser("connect " + m.fromEmail() + " in Settings → Outreach to send this");
        }
        Document mb = mailbox.get();
        if ("reconnect".equals(mb.getString("status"))) {
            throw SendException.needsUser("reconnect " + mb.getString("email") + " in Settings; Google access expired");
        }
        Map<String, String> headers = new LinkedHashMap<>();
        if (m.unsubscribeUrl() != null && !m.unsubscribeUrl().isBlank()) {
            headers.put("List-Unsubscribe", "<" + m.unsubscribeUrl() + ">");
            headers.put("List-Unsubscribe-Post", "List-Unsubscribe=One-Click");
        }
        headers.put("X-Connecttr-Message", m.id());
        var built = MimeMessageBuilder.build(mb.getString("name"), mb.getString("email"), toEmail, m.subject(),
                m.fullBody(), thread, headers, ZonedDateTime.now(clock));
        JsonNode sent = gmail.send(mb, built.bytes(), thread == null ? null : thread.threadId());
        return new SendResult("gmail", sent.path("id").asString(""), sent.path("threadId").asString(null),
                built.messageId());
    }
}
