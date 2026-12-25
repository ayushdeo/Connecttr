package com.connecttr.outreach.send;

import java.io.IOException;
import java.net.URI;
import java.net.URLEncoder;
import java.net.http.HttpClient;
import java.net.http.HttpRequest;
import java.net.http.HttpResponse;
import java.nio.charset.StandardCharsets;
import java.time.Clock;
import java.time.Duration;
import java.time.Instant;
import java.util.LinkedHashMap;
import java.util.Map;
import java.util.concurrent.ConcurrentHashMap;

import org.bson.Document;

import com.connecttr.outreach.config.OutreachProperties;
import com.connecttr.outreach.store.MailboxStore;

import tools.jackson.databind.JsonNode;
import tools.jackson.databind.ObjectMapper;

/**
 * Talks to Google for one connected mailbox: trades the stored refresh token
 * for a short-lived access token (cached until a minute before it expires),
 * sends raw messages and reads threads.
 */
public class GmailClient {

    private record Cached(String token, Instant expires) {
    }

    private final OutreachProperties.Gmail config;
    private final TokenCipher cipher;
    private final MailboxStore mailboxes;
    private final HttpClient http;
    private final ObjectMapper json;
    private final Clock clock;
    private final Map<String, Cached> cache = new ConcurrentHashMap<>();

    public GmailClient(OutreachProperties.Gmail config, MailboxStore mailboxes, HttpClient http, ObjectMapper json,
                       Clock clock) {
        this.config = config;
        this.cipher = config.configured() ? new TokenCipher(config.tokenKey()) : null;
        this.mailboxes = mailboxes;
        this.http = http;
        this.json = json;
        this.clock = clock;
    }

    /** False until MAILBOX_TOKEN_KEY, GOOGLE_CLIENT_ID and GOOGLE_CLIENT_SECRET are set. */
    public boolean configured() {
        return cipher != null;
    }

    public String accessToken(Document mailbox) throws SendException {
        if (cipher == null) {
            throw SendException.needsUser("Gmail sending isn't configured on the engine "
                    + "(MAILBOX_TOKEN_KEY, GOOGLE_CLIENT_ID, GOOGLE_CLIENT_SECRET)");
        }
        String id = mailbox.getString("id");
        Cached c = cache.get(id);
        if (c != null && c.expires().isAfter(clock.instant().plusSeconds(60))) {
            return c.token();
        }
        String refresh;
        try {
            refresh = cipher.decrypt(mailbox.getString("refresh_token_enc"));
        } catch (IllegalArgumentException e) {
            mailboxes.markReconnect(id, "stored token unreadable (MAILBOX_TOKEN_KEY changed?)");
            throw SendException.needsUser("can't read the stored Gmail token; reconnect " + mailbox.getString("email"));
        }
        String form = "grant_type=refresh_token&refresh_token=" + enc(refresh) + "&client_id=" + enc(config.clientId())
                + "&client_secret=" + enc(config.clientSecret());
        HttpResponse<String> r = call(HttpRequest.newBuilder(URI.create(config.tokenUrl()))
                .header("Content-Type", "application/x-www-form-urlencoded")
                .POST(HttpRequest.BodyPublishers.ofString(form)));
        if (r.statusCode() != 200) {
            if (r.body() != null && r.body().contains("invalid_grant")) {
                mailboxes.markReconnect(id, "access revoked or expired");
                throw SendException.needsUser("Gmail access for " + mailbox.getString("email")
                        + " was revoked or expired; reconnect it in Settings");
            }
            throw new SendException("Google token refresh HTTP " + r.statusCode(), r.statusCode() >= 500);
        }
        JsonNode node = json.readTree(r.body());
        String token = node.path("access_token").asString("");
        cache.put(id, new Cached(token, clock.instant().plusSeconds(node.path("expires_in").asLong(3600))));
        return token;
    }

    /** users.messages.send. Returns Gmail's {id, threadId}. */
    public JsonNode send(Document mailbox, byte[] raw, String threadId) throws SendException {
        Map<String, Object> body = new LinkedHashMap<>();
        body.put("raw", java.util.Base64.getUrlEncoder().withoutPadding().encodeToString(raw));
        if (threadId != null && !threadId.isBlank()) {
            body.put("threadId", threadId);
        }
        HttpResponse<String> r = call(HttpRequest.newBuilder(URI.create(config.apiUrl() + "/messages/send"))
                .header("Authorization", "Bearer " + accessToken(mailbox))
                .header("Content-Type", "application/json")
                .POST(HttpRequest.BodyPublishers.ofString(json.writeValueAsString(body))));
        if (r.statusCode() == 200) {
            return json.readTree(r.body());
        }
        String text = r.body() == null ? "" : r.body();
        if (r.statusCode() == 401) {
            cache.remove(mailbox.getString("id"));
            throw new SendException("Gmail rejected the access token", true);
        }
        boolean retry = r.statusCode() == 429 || r.statusCode() >= 500 || text.contains("rateLimitExceeded");
        throw new SendException("Gmail HTTP " + r.statusCode() + ": " + text.substring(0, Math.min(300, text.length())),
                retry);
    }

    /** users.threads.get with full payloads, or null if the thread is gone. */
    public JsonNode thread(Document mailbox, String threadId) throws SendException {
        HttpResponse<String> r = call(HttpRequest.newBuilder(URI.create(config.apiUrl() + "/threads/"
                        + enc(threadId) + "?format=full"))
                .header("Authorization", "Bearer " + accessToken(mailbox)).GET());
        if (r.statusCode() == 404) {
            return null;
        }
        if (r.statusCode() != 200) {
            throw new SendException("Gmail threads.get HTTP " + r.statusCode(), r.statusCode() >= 500);
        }
        return json.readTree(r.body());
    }

    private HttpResponse<String> call(HttpRequest.Builder b) throws SendException {
        try {
            return http.send(b.timeout(Duration.ofSeconds(30)).build(), HttpResponse.BodyHandlers.ofString());
        } catch (IOException e) {
            throw new SendException("Google unreachable: " + e.getMessage(), true, e);
        } catch (InterruptedException e) {
            Thread.currentThread().interrupt();
            throw new SendException("interrupted", true, e);
        }
    }

    private static String enc(String s) {
        return URLEncoder.encode(s == null ? "" : s, StandardCharsets.UTF_8);
    }
}
