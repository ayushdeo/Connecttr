package com.connecttr.outreach.send;

/**
 * A send that did not go through. {@code retryable} says whether trying again
 * later can help (timeouts, rate limits, provider outages) or not (bad address,
 * rejected sender, invalid request).
 */
public class SendException extends Exception {

    private final boolean retryable;

    public SendException(String message, boolean retryable) {
        super(message);
        this.retryable = retryable;
    }

    public SendException(String message, boolean retryable, Throwable cause) {
        super(message, cause);
        this.retryable = retryable;
    }

    public boolean retryable() {
        return retryable;
    }
}
