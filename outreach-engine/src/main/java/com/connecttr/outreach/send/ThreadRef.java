package com.connecttr.outreach.send;

import java.util.List;

/**
 * Where a follow-up belongs: the Message-ID it answers and the References chain
 * (any provider), plus the Gmail thread id when the earlier step went through Gmail.
 * {@link #NONE} for step 1.
 */
public record ThreadRef(String threadId, String inReplyTo, List<String> references) {

    public static final ThreadRef NONE = new ThreadRef(null, null, List.of());

    public ThreadRef {
        references = references == null ? List.of() : List.copyOf(references);
    }

    public boolean isReply() {
        return inReplyTo != null && !inReplyTo.isBlank();
    }
}
