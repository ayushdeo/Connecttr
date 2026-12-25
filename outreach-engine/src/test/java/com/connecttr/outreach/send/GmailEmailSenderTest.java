package com.connecttr.outreach.send;

import static org.assertj.core.api.Assertions.assertThat;
import static org.assertj.core.api.Assertions.assertThatThrownBy;
import static org.mockito.Mockito.mock;
import static org.mockito.Mockito.never;
import static org.mockito.Mockito.verify;
import static org.mockito.Mockito.when;

import java.io.IOException;
import java.net.InetSocketAddress;
import java.net.http.HttpClient;
import java.nio.charset.StandardCharsets;
import java.time.Clock;
import java.time.Instant;
import java.time.ZoneOffset;
import java.util.ArrayList;
import java.util.Base64;
import java.util.List;
import java.util.Optional;

import org.bson.Document;
import org.junit.jupiter.api.AfterEach;
import org.junit.jupiter.api.BeforeEach;
import org.junit.jupiter.api.Test;

import com.connecttr.outreach.config.OutreachProperties;
import com.connecttr.outreach.model.OutboundMessage;
import com.connecttr.outreach.store.MailboxStore;
import com.sun.net.httpserver.HttpServer;

import tools.jackson.databind.JsonNode;
import tools.jackson.databind.ObjectMapper;
import tools.jackson.databind.json.JsonMapper;

/** Sends through a local stand-in for Google's token endpoint and the Gmail API. */
class GmailEmailSenderTest {

    /** Same key and a token encrypted by the Python API (app/services/mailbox_crypto.py). */
    static final String KEY = "AAECAwQFBgcICQoLDA0ODxAREhMUFRYXGBkaGxwdHh8=";
    static final String PY_TOKEN = "v1.I7HhhdasPfXrLxlF33IeQNMAsp592cKSskE88TCcKeAcAbfIKgGRUsvHQszf_8SlV2wPgw";

    private final ObjectMapper json = JsonMapper.builder().build();
    private final Clock clock = Clock.fixed(Instant.parse("2026-12-14T15:00:00Z"), ZoneOffset.UTC);
    private HttpServer server;
    private final List<String> tokenForms = new ArrayList<>();
    private final List<JsonNode> sends = new ArrayList<>();
    private int tokenStatus = 200;
    private String tokenBody = "{\"access_token\":\"at-1\",\"expires_in\":3600}";
    private int sendStatus = 200;
    private MailboxStore mailboxes;

    private final Document mailbox = new Document("id", "mb1").append("org_id", "orgA")
            .append("email", "maya@brightstudio.example.com").append("name", "Maya Chen")
            .append("provider", "gmail").append("status", "active").append("refresh_token_enc", PY_TOKEN);

    private final OutboundMessage message = new OutboundMessage("m2", "orgA", "camp1", "lead1", 2, 3,
            "Maya@BrightStudio.example.com", null, "Re: Launch photos", "Hi Raj, any thoughts?", "sending", null, 1,
            "--\nStudio, 1 Main St", "https://app.example.com/api/u/tok");

    @BeforeEach
    void start() throws IOException {
        server = HttpServer.create(new InetSocketAddress("127.0.0.1", 0), 0);
        server.createContext("/token", ex -> {
            tokenForms.add(new String(ex.getRequestBody().readAllBytes(), StandardCharsets.UTF_8));
            reply(ex, tokenStatus, tokenBody);
        });
        server.createContext("/gmail/messages/send", ex -> {
            JsonNode body = json.readTree(ex.getRequestBody().readAllBytes());
            sends.add(body);
            assertThat(ex.getRequestHeaders().getFirst("Authorization")).isEqualTo("Bearer at-1");
            reply(ex, sendStatus, sendStatus == 200 ? "{\"id\":\"g-77\",\"threadId\":\"t-1\"}"
                    : "{\"error\":{\"message\":\"rateLimitExceeded\"}}");
        });
        server.start();
        mailboxes = mock(MailboxStore.class);
    }

    private static void reply(com.sun.net.httpserver.HttpExchange ex, int status, String body) throws IOException {
        byte[] out = body.getBytes(StandardCharsets.UTF_8);
        ex.sendResponseHeaders(status, out.length);
        ex.getResponseBody().write(out);
        ex.close();
    }

    @AfterEach
    void stop() {
        server.stop(0);
    }

    private GmailEmailSender sender(String key) {
        String base = "http://127.0.0.1:" + server.getAddress().getPort();
        var cfg = new OutreachProperties.Gmail(key, "cid", "csecret", base + "/token", base + "/gmail");
        GmailClient client = new GmailClient(cfg, mailboxes, HttpClient.newHttpClient(), json, clock);
        return new GmailEmailSender(client, mailboxes, clock);
    }

    @Test
    void readsTokensThePythonApiEncrypted() {
        assertThat(new TokenCipher(KEY).decrypt(PY_TOKEN)).isEqualTo("1//rt-secret-from-python");
    }

    @Test
    void sendsFromTheConnectedMailboxInsideTheThread() throws Exception {
        when(mailboxes.find("orgA", "Maya@BrightStudio.example.com")).thenReturn(Optional.of(mailbox));
        var thread = new ThreadRef("t-1", "<first@brightstudio.example.com>", List.of());

        SendResult r = sender(KEY).send(message, "raj@acme.example.com", thread);

        assertThat(r.provider()).isEqualTo("gmail");
        assertThat(r.providerId()).isEqualTo("g-77");
        assertThat(r.threadId()).isEqualTo("t-1");
        assertThat(tokenForms.get(0)).contains("refresh_token=1%2F%2Frt-secret-from-python").contains("client_id=cid");
        JsonNode sent = sends.get(0);
        assertThat(sent.path("threadId").asString()).isEqualTo("t-1");
        String raw = new String(Base64.getUrlDecoder().decode(sent.path("raw").asString()), StandardCharsets.US_ASCII);
        assertThat(raw).contains("From: Maya Chen <maya@brightstudio.example.com>\r\n")
                .contains("To: raj@acme.example.com\r\n")
                .contains("In-Reply-To: <first@brightstudio.example.com>\r\n")
                .contains("References: <first@brightstudio.example.com>\r\n")
                .contains("List-Unsubscribe: <https://app.example.com/api/u/tok>\r\n")
                .contains("List-Unsubscribe-Post: List-Unsubscribe=One-Click\r\n")
                .contains("Message-ID: " + r.rfcMessageId() + "\r\n");
        String body = new String(Base64.getMimeDecoder().decode(raw.substring(raw.indexOf("\r\n\r\n") + 4).trim()),
                StandardCharsets.UTF_8);
        assertThat(body).isEqualTo("Hi Raj, any thoughts?\r\n--\r\nStudio, 1 Main St");
    }

    @Test
    void reusesTheAccessTokenUntilItExpires() throws Exception {
        when(mailboxes.find("orgA", "Maya@BrightStudio.example.com")).thenReturn(Optional.of(mailbox));
        GmailEmailSender s = sender(KEY);
        s.send(message, "raj@acme.example.com", ThreadRef.NONE);
        s.send(message, "raj@acme.example.com", ThreadRef.NONE);
        assertThat(tokenForms).hasSize(1);
        assertThat(sends).hasSize(2);
    }

    @Test
    void addressesWithoutAMailboxWait() {
        when(mailboxes.find("orgA", "Maya@BrightStudio.example.com")).thenReturn(Optional.empty());
        assertThatThrownBy(() -> sender(KEY).send(message, "raj@acme.example.com", ThreadRef.NONE))
                .isInstanceOfSatisfying(SendException.class, e -> assertThat(e.needsUser()).isTrue());
        assertThat(sends).isEmpty();
    }

    @Test
    void revokedAccessHoldsTheMessageAndFlagsTheMailbox() {
        when(mailboxes.find("orgA", "Maya@BrightStudio.example.com")).thenReturn(Optional.of(mailbox));
        tokenStatus = 400;
        tokenBody = "{\"error\":\"invalid_grant\"}";
        assertThatThrownBy(() -> sender(KEY).send(message, "raj@acme.example.com", ThreadRef.NONE))
                .isInstanceOfSatisfying(SendException.class, e -> assertThat(e.needsUser()).isTrue());
        verify(mailboxes).markReconnect("mb1", "access revoked or expired");
        assertThat(sends).isEmpty();
    }

    @Test
    void rateLimitsAreRetryable() {
        when(mailboxes.find("orgA", "Maya@BrightStudio.example.com")).thenReturn(Optional.of(mailbox));
        sendStatus = 429;
        assertThatThrownBy(() -> sender(KEY).send(message, "raj@acme.example.com", ThreadRef.NONE))
                .isInstanceOfSatisfying(SendException.class, e -> {
                    assertThat(e.retryable()).isTrue();
                    assertThat(e.needsUser()).isFalse();
                });
    }

    @Test
    void withoutGmailConfigTheMessageWaits() {
        assertThatThrownBy(() -> sender("").send(message, "raj@acme.example.com", ThreadRef.NONE))
                .isInstanceOfSatisfying(SendException.class, e -> assertThat(e.needsUser()).isTrue());
        assertThat(sends).isEmpty();
        verify(mailboxes, never()).markReconnect(org.mockito.ArgumentMatchers.anyString(),
                org.mockito.ArgumentMatchers.anyString());
    }

    @Test
    void nonAsciiSubjectsAreEncoded() {
        assertThat(MimeMessageBuilder.word("Café launch")).isEqualTo("=?UTF-8?B?Q2Fmw6kgbGF1bmNo?=");
        assertThat(MimeMessageBuilder.word("Plain")).isEqualTo("Plain");
    }
}
