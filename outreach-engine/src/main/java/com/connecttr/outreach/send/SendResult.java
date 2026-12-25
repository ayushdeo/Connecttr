package com.connecttr.outreach.send;

/**
 * What a provider gave back for one sent email.
 *
 * @param provider     "gmail", "postmark" or "log"
 * @param providerId   the provider's message id
 * @param threadId     Gmail thread id (null for other providers)
 * @param rfcMessageId the Message-ID header we set (Gmail and Postmark), so the next step can reply to it
 */
public record SendResult(String provider, String providerId, String threadId, String rfcMessageId) {

    public static SendResult of(String provider, String providerId) {
        return new SendResult(provider, providerId, null, null);
    }
}
