package com.connecttr.outreach.send;

import java.nio.charset.StandardCharsets;
import java.time.ZoneOffset;
import java.time.ZonedDateTime;
import java.time.format.DateTimeFormatter;
import java.util.ArrayList;
import java.util.Base64;
import java.util.LinkedHashMap;
import java.util.List;
import java.util.Map;
import java.util.UUID;

/**
 * A plain-text RFC 5322 message for the Gmail API's {@code raw} field. Non-ASCII
 * subjects and names use RFC 2047 encoded words; the body is base64 UTF-8.
 */
public final class MimeMessageBuilder {

    private MimeMessageBuilder() {
    }

    public record Built(byte[] bytes, String messageId) {
    }

    public static Built build(String fromName, String fromEmail, String to, String subject, String body,
                              ThreadRef thread, Map<String, String> extraHeaders, ZonedDateTime now) {
        String domain = fromEmail.substring(fromEmail.indexOf('@') + 1);
        String messageId = "<" + UUID.randomUUID().toString().replace("-", "") + "@" + domain + ">";
        Map<String, String> h = new LinkedHashMap<>();
        h.put("From", fromName == null || fromName.isBlank() ? fromEmail : word(fromName) + " <" + fromEmail + ">");
        h.put("To", to);
        h.put("Subject", word(subject == null ? "" : subject));
        h.put("Date", now.withZoneSameInstant(ZoneOffset.UTC).format(DateTimeFormatter.RFC_1123_DATE_TIME));
        h.put("Message-ID", messageId);
        if (thread != null && thread.isReply()) {
            List<String> refs = new ArrayList<>(thread.references());
            refs.add(thread.inReplyTo());
            h.put("In-Reply-To", thread.inReplyTo());
            h.put("References", String.join(" ", refs.subList(Math.max(0, refs.size() - 10), refs.size())));
        }
        if (extraHeaders != null) {
            extraHeaders.forEach(h::put);
        }
        h.put("MIME-Version", "1.0");
        h.put("Content-Type", "text/plain; charset=UTF-8");
        h.put("Content-Transfer-Encoding", "base64");

        StringBuilder sb = new StringBuilder();
        h.forEach((k, v) -> sb.append(k).append(": ").append(v.replaceAll("[\r\n]+", " ")).append("\r\n"));
        sb.append("\r\n");
        sb.append(Base64.getMimeEncoder(76, "\r\n".getBytes(StandardCharsets.US_ASCII))
                .encodeToString((body == null ? "" : body).replace("\r\n", "\n").replace("\n", "\r\n")
                        .getBytes(StandardCharsets.UTF_8)));
        sb.append("\r\n");
        return new Built(sb.toString().getBytes(StandardCharsets.US_ASCII), messageId);
    }

    /** RFC 2047 encoded word when the text is not plain ASCII. */
    static String word(String text) {
        boolean ascii = text.chars().allMatch(c -> c >= 0x20 && c < 0x7f);
        if (ascii) {
            return text;
        }
        return "=?UTF-8?B?" + Base64.getEncoder().encodeToString(text.getBytes(StandardCharsets.UTF_8)) + "?=";
    }
}
