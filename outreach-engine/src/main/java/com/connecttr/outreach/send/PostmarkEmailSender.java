package com.connecttr.outreach.send;

import java.io.IOException;
import java.net.URI;
import java.net.http.HttpClient;
import java.net.http.HttpRequest;
import java.net.http.HttpResponse;
import java.time.Duration;
import java.util.ArrayList;
import java.util.LinkedHashMap;
import java.util.List;
import java.util.Map;
import java.util.UUID;

import com.connecttr.outreach.config.OutreachProperties;
import com.connecttr.outreach.model.OutboundMessage;

import tools.jackson.databind.JsonNode;
import tools.jackson.databind.ObjectMapper;

/**
 * Sends through Postmark's /email API with the same Reply-To and headers as the
 * Python sender, so replies and bounce webhooks find the lead the same way.
 */
public class PostmarkEmailSender implements EmailSender {

    private final OutreachProperties.Postmark config;
    private final HttpClient http;
    private final ObjectMapper json;

    public PostmarkEmailSender(OutreachProperties.Postmark config, HttpClient http, ObjectMapper json) {
        if (isBlank(config.token()) || isBlank(config.messageStream()) || isBlank(config.inboundDomain())) {
            throw new IllegalStateException(
                    "outreach.sender=postmark needs POSTMARK_TOKEN, POSTMARK_BROADCAST and INBOUND_DOMAIN "
                            + "(the same settings the Python API uses)");
        }
        this.config = config;
        this.http = http;
        this.json = json;
    }

    @Override
    public String name() {
        return "postmark";
    }

    @Override
    public SendResult send(OutboundMessage m, String toEmail, ThreadRef thread) throws SendException {
        Map<String, Object> payload = new LinkedHashMap<>();
        payload.put("From", m.fromEmail());
        payload.put("To", toEmail);
        payload.put("ReplyTo", "r+" + m.campaignId() + "." + m.leadId() + "@" + config.inboundDomain());
        payload.put("Subject", m.subject());
        payload.put("TextBody", m.fullBody());
        payload.put("MessageStream", config.messageStream());
        List<Map<String, String>> headers = new ArrayList<>(List.of(
                Map.of("Name", "X-Campaign-ID", "Value", m.campaignId()),
                Map.of("Name", "X-Lead-ID", "Value", m.leadId()),
                Map.of("Name", "X-Message-UUID", "Value", m.id())));
        // Our own Message-ID, so later steps and our replies can point back at this email
        // with In-Reply-To / References and mail clients keep the conversation together.
        String from = m.fromEmail() == null ? "" : m.fromEmail().trim();
        String messageId = "<" + UUID.randomUUID().toString().replace("-", "") + "@"
                + (from.contains("@") ? from.substring(from.indexOf('@') + 1) : config.inboundDomain()) + ">";
        headers.add(Map.of("Name", "Message-ID", "Value", messageId));
        if (thread != null && thread.isReply()) {
            List<String> refs = new ArrayList<>(thread.references());
            refs.add(thread.inReplyTo());
            headers.add(Map.of("Name", "In-Reply-To", "Value", thread.inReplyTo()));
            headers.add(Map.of("Name", "References",
                    "Value", String.join(" ", refs.subList(Math.max(0, refs.size() - 10), refs.size()))));
        }
        if (m.unsubscribeUrl() != null && !m.unsubscribeUrl().isBlank()) {
            // RFC 8058 one-click unsubscribe; Gmail and Yahoo require it for bulk senders
            headers.add(Map.of("Name", "List-Unsubscribe", "Value", "<" + m.unsubscribeUrl() + ">"));
            headers.add(Map.of("Name", "List-Unsubscribe-Post", "Value", "List-Unsubscribe=One-Click"));
        }
        payload.put("Headers", headers);
        payload.put("Metadata", Map.of("message_id", m.id(), "step", String.valueOf(m.step())));
        payload.put("TrackOpens", false); // tracking is opt-in; the engine never adds it

        HttpRequest request = HttpRequest.newBuilder(URI.create(config.apiUrl()))
                .timeout(Duration.ofSeconds(30))
                .header("Accept", "application/json")
                .header("Content-Type", "application/json")
                .header("X-Postmark-Server-Token", config.token())
                .POST(HttpRequest.BodyPublishers.ofString(json.writeValueAsString(payload)))
                .build();

        HttpResponse<String> response;
        try {
            response = http.send(request, HttpResponse.BodyHandlers.ofString());
        } catch (IOException e) {
            throw new SendException("Postmark unreachable: " + e.getMessage(), true, e);
        } catch (InterruptedException e) {
            Thread.currentThread().interrupt();
            throw new SendException("interrupted while sending", true, e);
        }

        int status = response.statusCode();
        String body = response.body() == null ? "" : response.body();
        if (status == 200) {
            JsonNode node = json.readTree(body);
            return new SendResult(name(), node.path("MessageID").asString(""), null, messageId);
        }
        // 429 and 5xx are worth retrying; 401/422 (bad token, bad address, inactive recipient) are not
        boolean retryable = status == 429 || status >= 500;
        throw new SendException("Postmark HTTP " + status + ": " + truncate(body, 300), retryable);
    }

    private static boolean isBlank(String s) {
        return s == null || s.isBlank();
    }

    private static String truncate(String s, int max) {
        return s.length() <= max ? s : s.substring(0, max);
    }
}
