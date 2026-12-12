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
 * @param sender        "log" (dry run, default) or "postmark"
 * @param workerId      name written on claimed messages; defaults to the host name
 * @param postmark      Postmark settings, used when sender = postmark
 */
@ConfigurationProperties(prefix = "outreach")
public record OutreachProperties(
        Duration pollInterval,
        int batchSize,
        Duration lease,
        int maxAttempts,
        int dailyCap,
        String sender,
        String workerId,
        Postmark postmark) {

    public OutreachProperties {
        if (pollInterval == null) pollInterval = Duration.ofSeconds(30);
        if (batchSize <= 0) batchSize = 20;
        if (lease == null) lease = Duration.ofMinutes(5);
        if (maxAttempts <= 0) maxAttempts = 3;
        if (dailyCap <= 0) dailyCap = 30;
        if (sender == null || sender.isBlank()) sender = "log";
        if (workerId == null || workerId.isBlank()) workerId = defaultWorkerId();
        if (postmark == null) postmark = new Postmark(null, null, null, null);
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
