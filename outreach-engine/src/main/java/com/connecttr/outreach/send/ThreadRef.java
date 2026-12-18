package com.connecttr.outreach.send;

import java.util.List;

/**
 * Where a follow-up belongs: the Gmail thread of the earlier steps and the
 * Message-ID it answers. {@link #NONE} for step 1.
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
