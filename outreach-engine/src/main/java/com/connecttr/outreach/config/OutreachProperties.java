package com.connecttr.outreach.config;

import java.time.Duration;

import org.springframework.boot.context.properties.ConfigurationProperties;

/**
 * Settings under {@code outreach.*} (environment variables OUTREACH_*).
 *
 * @param pollInterval  how often the worker looks for due messages
 * @param batchSize     most messages one poll sends
 * @param lease         how long a claimed message stays reserved for this worker
 * @param maxAttempts   send attempts before a message is marked failed
 * @param dailyCap      sends per mailbox (org + from address) per UTC day
 * @param orgDailyCap   sends per organization per UTC day, across mailboxes (ORG_DAILY_SENDS,
 *                      the same variable the Python API reads); 0 stops sequences
 * @param sender        "gmail" (default: send from connected Gmail mailboxes, dry-run log
 *                      for any other address), "log" (dry run only) or "postmark"
 * @param workerId      name written on claimed messages; defaults to the host name
 * @param postmark      Postmark settings, used when sender = postmark
 * @param gmail         Google OAuth client and the key that decrypts stored refresh tokens
 * @param api           the Python API, which receives replies the poller finds
 * @param replyPollInterval how often Gmail threads are checked for replies
 */
@ConfigurationProperties(prefix = "outreach")
public record OutreachProperties(
        Duration pollInterval,
        int batchSize,
        Duration lease,
        int maxAttempts,
        int dailyCap,
        int orgDailyCap,
        String sender,
        String workerId,
        Postmark postmark,
        Gmail gmail,
        Api api,
        Duration replyPollInterval) {

    public OutreachProperties {
        if (pollInterval == null) pollInterval = Duration.ofSeconds(30);
        if (batchSize <= 0) batchSize = 20;
        if (lease == null) lease = Duration.ofMinutes(5);
        if (maxAttempts <= 0) maxAttempts = 3;
        if (dailyCap <= 0) dailyCap = 30;
        if (sender == null || sender.isBlank()) sender = "gmail";
        if (workerId == null || workerId.isBlank()) workerId = defaultWorkerId();
        if (postmark == null) postmark = new Postmark(null, null, null, null);
        if (gmail == null) gmail = new Gmail(null, null, null, null, null);
        if (api == null) api = new Api(null, null);
        if (replyPollInterval == null) replyPollInterval = Duration.ofMinutes(5);
    }

    /**
     * @param tokenKey     MAILBOX_TOKEN_KEY, same value as the Python API (base64 of 32 bytes)
     * @param clientId     GOOGLE_CLIENT_ID
     * @param clientSecret GOOGLE_CLIENT_SECRET
     * @param tokenUrl     override for tests
     * @param apiUrl       override for tests; Gmail API base for the signed-in user
     */
    public record Gmail(String tokenKey, String clientId, String clientSecret, String tokenUrl, String apiUrl) {
        public Gmail {
            if (tokenUrl == null || tokenUrl.isBlank()) tokenUrl = "https://oauth2.googleapis.com/token";
            if (apiUrl == null || apiUrl.isBlank()) apiUrl = "https://gmail.googleapis.com/gmail/v1/users/me";
        }

        public boolean configured() {
            return tokenKey != null && !tokenKey.isBlank() && clientId != null && !clientId.isBlank()
                    && clientSecret != null && !clientSecret.isBlank();
        }
    }

    /** @param url Python API base (http://api:8000 in Docker), @param secret its API_SECRET */
    public record Api(String url, String secret) {
        public Api {
            if (url == null || url.isBlank()) url = "http://localhost:8000";
        }
    }

    /**
     * @param token         Postmark server token
     * @param messageStream Postmark message stream (e.g. "outbound" or "broadcast")
     * @param inboundDomain replies go to r+campaign.lead@inboundDomain, as in the Python sender
     * @param apiUrl        override for tests; defaults to Postmark's API
     */
    public record Postmark(String token, String messageStream, String inboundDomain, String apiUrl) {
        public Postmark {
            if (apiUrl == null || apiUrl.isBlank()) apiUrl = "https://api.postmarkapp.com/email";
        }
    }

    private static String defaultWorkerId() {
        String host = System.getenv("HOSTNAME");
        return host != null && !host.isBlank() ? host : "outreach-" + ProcessHandle.current().pid();
    }
}
