package com.connecttr.outreach.worker;

import java.time.Clock;
import java.time.Duration;
import java.time.Instant;
import java.time.LocalDate;
import java.time.ZoneOffset;
import java.util.Optional;

import org.bson.Document;
import org.slf4j.Logger;
import org.slf4j.LoggerFactory;
import org.springframework.scheduling.annotation.Scheduled;
import org.springframework.stereotype.Component;

import com.connecttr.outreach.config.OutreachProperties;
import com.connecttr.outreach.model.OutboundMessage;
import com.connecttr.outreach.send.EmailSender;
import com.connecttr.outreach.send.SendException;
import com.connecttr.outreach.send.SendResult;
import com.connecttr.outreach.send.ThreadRef;
import com.connecttr.outreach.store.MailboxQuota;
import com.connecttr.outreach.store.OrgGate;
import com.connecttr.outreach.store.OutboundStore;

/**
 * The send loop. Each poll: park messages whose worker died mid-send, then
 * claim and send due messages one by one, up to {@code batchSize}.
 *
 * <p>Order of checks for each message: the lead still wants email (stop rules),
 * the address is usable, the organization isn't paused and is under its daily
 * limit, the mailbox has room today, then send. Anything that can't go now is put back with a later {@code send_after}.
 */
@Component
public class OutreachWorker {

    private static final Logger log = LoggerFactory.getLogger(OutreachWorker.class);
    static final Duration NEEDS_USER_WAIT = Duration.ofHours(6);
    static final Duration PAUSED_WAIT = Duration.ofMinutes(30);

    private final OutboundStore store;
    private final MailboxQuota quota;
    private final OrgGate orgs;
    private final EmailSender sender;
    private final OutreachProperties props;
    private final Clock clock;

    public OutreachWorker(OutboundStore store, MailboxQuota quota, OrgGate orgs, EmailSender sender,
                          OutreachProperties props, Clock clock) {
        this.store = store;
        this.quota = quota;
        this.orgs = orgs;
        this.sender = sender;
        this.props = props;
        this.clock = clock;
    }

    @Scheduled(fixedDelayString = "${outreach.poll-interval:30s}", initialDelayString = "5s")
    public void poll() {
        String error = null;
        try {
            runOnce();
        } catch (RuntimeException e) {
            log.error("outreach poll failed", e); // keep the scheduler alive; next poll retries
            error = e.getClass().getSimpleName(); // the message may hold an address; the log has it
        }
        try {
            orgs.heartbeat(clock.instant(), error);
        } catch (RuntimeException e) {
            log.warn("could not write the heartbeat: {}", e.toString());
        }
    }

    /** One pass of the loop. Returns how many messages were handled. */
    public int runOnce() {
        long parked = store.parkExpiredLeases(clock.instant());
        if (parked > 0) {
            log.warn("{} message(s) were mid-send when a worker stopped; marked needs_review", parked);
        }
        int handled = 0;
        while (handled < props.batchSize()) {
            Optional<OutboundMessage> next = store.claimNextDue(clock.instant(), props.workerId(), props.lease());
            if (next.isEmpty()) {
                break;
            }
            process(next.get());
            handled++;
        }
        return handled;
    }

    void process(OutboundMessage m) {
        Instant now = clock.instant();

        Optional<Document> lead = store.findLead(m.orgId(), m.leadId());
        if (lead.isEmpty()) {
            store.markFailed(m, "lead not found");
            return;
        }
        String stopReason = StopRules.reasonToStop(lead.get());
        if (stopReason != null) {
            long cancelled = store.cancelSequence(m, stopReason, now);
            log.info("stopped sequence for lead {} ({}): {} message(s) cancelled", m.leadId(), stopReason, cancelled);
            return;
        }
        String to = firstNonBlank(m.toEmail(), lead.get().getString("email"));
        if (to == null || !to.contains("@")) {
            store.markFailed(m, "lead has no email address");
            return;
        }

        String hold = orgs.holdReason(m.orgId());
        if (hold != null) {
            store.reschedule(m, now.plus(PAUSED_WAIT), hold, false);
            return;
        }

        LocalDate today = LocalDate.ofInstant(now, ZoneOffset.UTC);
        Instant tomorrow = today.plusDays(1).atStartOfDay().toInstant(ZoneOffset.UTC).plus(jitter(m));
        int orgCap = orgs.dailyCap(m.orgId(), props.orgDailyCap());
        if (!orgs.tryAcquire(m.orgId(), today, orgCap)) {
            store.reschedule(m, tomorrow, "organization's daily limit of " + orgCap + " reached", false);
            return;
        }
        if (!quota.tryAcquire(m.orgId(), m.fromEmail(), today, props.dailyCap())) {
            orgs.release(m.orgId(), today);
            store.reschedule(m, tomorrow, "daily cap of " + props.dailyCap() + " reached for " + m.fromEmail(), false);
            return;
        }

        try {
            ThreadRef thread = store.threadRefFor(m);
            SendResult result = sender.send(m, to, thread);
            Instant sentAt = clock.instant();
            store.markSent(m, result, thread, sentAt);
            store.recordSentEmail(m, lead.get(), to, result, thread, sentAt);
            store.scheduleNextStep(m, sentAt);
            log.info("sent step {} to lead {} via {}", m.step(), m.leadId(), result.provider());
        } catch (SendException e) {
            quota.release(m.orgId(), m.fromEmail(), today);
            orgs.release(m.orgId(), today);
            if (e.needsUser()) {
                // mailbox access expired: hold the message until the user reconnects, don't burn attempts
                store.reschedule(m, now.plus(NEEDS_USER_WAIT), e.getMessage(), false);
                log.warn("holding {}: {}", m.id(), e.getMessage());
            } else if (e.retryable() && m.attempts() < props.maxAttempts()) {
                Instant retryAt = now.plus(backoff(m.attempts()));
                store.reschedule(m, retryAt, e.getMessage(), true);
                log.warn("send of {} failed (attempt {}), retrying at {}: {}", m.id(), m.attempts(), retryAt,
                        e.getMessage());
            } else {
                store.markFailed(m, e.getMessage());
                log.error("send of {} failed for good: {}", m.id(), e.getMessage());
            }
        }
    }

    /** 2, 4, 8 ... minutes, capped at an hour. */
    static Duration backoff(int attempt) {
        long minutes = Math.min(60, 1L << Math.max(1, Math.min(attempt, 6)));
        return Duration.ofMinutes(minutes);
    }

    /** Spreads capped mailboxes' sends over the first hour of the next day instead of one burst at midnight. */
    private static Duration jitter(OutboundMessage m) {
        return Duration.ofSeconds(Math.floorMod(m.id().hashCode(), 3600));
    }

    private static String firstNonBlank(String a, String b) {
        if (a != null && !a.isBlank()) return a.trim();
        if (b != null && !b.isBlank()) return b.trim();
        return null;
    }
}
