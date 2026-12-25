package com.connecttr.outreach.send;

import static org.assertj.core.api.Assertions.assertThat;
import static org.assertj.core.api.Assertions.assertThatThrownBy;

import java.io.IOException;
import java.net.InetSocketAddress;
import java.net.http.HttpClient;
import java.nio.charset.StandardCharsets;
import java.util.List;
import java.util.concurrent.atomic.AtomicReference;

import org.junit.jupiter.api.AfterEach;
import org.junit.jupiter.api.Test;

import com.connecttr.outreach.config.OutreachProperties;
import com.connecttr.outreach.model.OutboundMessage;
import com.sun.net.httpserver.HttpServer;

import tools.jackson.databind.JsonNode;
import tools.jackson.databind.ObjectMapper;
import tools.jackson.databind.json.JsonMapper;

/** Talks to a local stand-in for Postmark's API. */
class PostmarkEmailSenderTest {

    private final ObjectMapper json = JsonMapper.builder().build();
    private HttpServer server;

    private final OutboundMessage message = new OutboundMessage("m1", "orgA", "camp1", "lead1", 2, 3,
            "me@studio.example.com", null, "Following up", "Hi Maya, ...", "sending", null, 1,
            "--\nStudio, 1 Main St\nUnsubscribe: https://app.example.com/api/u/tok", "https://app.example.com/api/u/tok");

    @AfterEach
    void stop() {
        if (server != null) server.stop(0);
    }

    private PostmarkEmailSender senderReplying(int status, String body, AtomicReference<String> seen,
                                               AtomicReference<String> token) throws IOException {
        server = HttpServer.create(new InetSocketAddress("127.0.0.1", 0), 0);
        server.createContext("/email", ex -> {
            seen.set(new String(ex.getRequestBody().readAllBytes(), StandardCharsets.UTF_8));
            token.set(ex.getRequestHeaders().getFirst("X-Postmark-Server-Token"));
            byte[] out = body.getBytes(StandardCharsets.UTF_8);
            ex.sendResponseHeaders(status, out.length);
            ex.getResponseBody().write(out);
            ex.close();
        });
        server.start();
        String url = "http://127.0.0.1:" + server.getAddress().getPort() + "/email";
        var config = new OutreachProperties.Postmark("pm-token", "broadcast", "reply.example.com", url);
        return new PostmarkEmailSender(config, HttpClient.newHttpClient(), json);
    }

    @Test
    void sendsSamePayloadAsPythonSender() throws Exception {
        var seen = new AtomicReference<String>();
        var token = new AtomicReference<String>();
        var sender = senderReplying(200, "{\"ErrorCode\":0,\"MessageID\":\"pm-123\"}", seen, token);

        assertThat(sender.send(message, "maya@brightside.example.com", ThreadRef.NONE).providerId()).isEqualTo("pm-123");

        JsonNode sent = json.readTree(seen.get());
        assertThat(token.get()).isEqualTo("pm-token");
        assertThat(sent.path("To").asString()).isEqualTo("maya@brightside.example.com");
        assertThat(sent.path("ReplyTo").asString()).isEqualTo("r+camp1.lead1@reply.example.com");
        assertThat(sent.path("MessageStream").asString()).isEqualTo("broadcast");
        assertThat(sent.path("Headers").toString()).contains("X-Lead-ID", "lead1", "X-Campaign-ID", "camp1");
    }

    @Test
    void followUpRepliesToTheEarlierEmail() throws Exception {
        var seen = new AtomicReference<String>();
        var sender = senderReplying(200, "{\"MessageID\":\"pm-2\"}", seen, new AtomicReference<>());
        var thread = new ThreadRef(null, "<s1@studio.example.com>", List.of("<s0@studio.example.com>"));

        SendResult result = sender.send(message, "maya@brightside.example.com", thread);

        String headers = json.readTree(seen.get()).path("Headers").toString();
        assertThat(result.rfcMessageId()).matches("<[0-9a-f]{32}@studio\\.example\\.com>");
        assertThat(result.threadId()).isNull();
        assertThat(headers).contains("\"Message-ID\"", result.rfcMessageId())
                .contains("In-Reply-To", "<s1@studio.example.com>")
                .contains("<s0@studio.example.com> <s1@studio.example.com>");
    }

    @Test
    void firstEmailHasNoReplyHeaders() throws Exception {
        var seen = new AtomicReference<String>();
        var sender = senderReplying(200, "{\"MessageID\":\"pm-1\"}", seen, new AtomicReference<>());
        sender.send(message, "maya@brightside.example.com", ThreadRef.NONE);
        String headers = json.readTree(seen.get()).path("Headers").toString();
        assertThat(headers).contains("Message-ID").doesNotContain("In-Reply-To", "References");
    }

    @Test
    void addsFooterAndOneClickUnsubscribe() throws Exception {
        var seen = new AtomicReference<String>();
        var sender = senderReplying(200, "{\"MessageID\":\"pm-1\"}", seen, new AtomicReference<>());
        sender.send(message, "maya@brightside.example.com", ThreadRef.NONE);

        JsonNode sent = json.readTree(seen.get());
        assertThat(sent.path("TextBody").asString()).startsWith("Hi Maya, ...\n--").contains("1 Main St");
        assertThat(sent.path("Headers").toString())
                .contains("List-Unsubscribe", "<https://app.example.com/api/u/tok>", "List-Unsubscribe=One-Click");
    }

    @Test
    void serverErrorsAreRetryable() throws Exception {
        var sender = senderReplying(503, "unavailable", new AtomicReference<>(), new AtomicReference<>());
        assertThatThrownBy(() -> sender.send(message, "maya@brightside.example.com", ThreadRef.NONE))
                .isInstanceOfSatisfying(SendException.class, e -> assertThat(e.retryable()).isTrue());
    }

    @Test
    void rejectedRecipientIsNotRetried() throws Exception {
        var sender = senderReplying(422, "{\"ErrorCode\":406,\"Message\":\"Inactive recipient\"}",
                new AtomicReference<>(), new AtomicReference<>());
        assertThatThrownBy(() -> sender.send(message, "maya@brightside.example.com", ThreadRef.NONE))
                .isInstanceOfSatisfying(SendException.class, e -> {
                    assertThat(e.retryable()).isFalse();
                    assertThat(e.getMessage()).contains("Inactive recipient");
                });
    }

    @Test
    void refusesToStartWithoutSettings() {
        var empty = new OutreachProperties.Postmark(null, null, null, null);
        assertThatThrownBy(() -> new PostmarkEmailSender(empty, HttpClient.newHttpClient(), json))
                .isInstanceOf(IllegalStateException.class).hasMessageContaining("POSTMARK_TOKEN");
    }
}
