package com.connecttr.outreach.worker;

import static org.assertj.core.api.Assertions.assertThat;

import java.time.Duration;

import org.bson.Document;
import org.junit.jupiter.api.Test;

class StopRulesTest {

    @Test
    void activeLeadMayBeEmailed() {
        assertThat(StopRules.reasonToStop(new Document("status", "New"))).isNull();
        assertThat(StopRules.reasonToStop(new Document("status", "Sent").append("sequence_active", true))).isNull();
    }

    @Test
    void doNotContactStops() {
        assertThat(StopRules.reasonToStop(new Document("do_not_contact", true))).isEqualTo("do_not_contact");
    }

    @Test
    void stoppedSequenceKeepsItsReason() {
        Document lead = new Document("sequence_active", false).append("sequence_reason_stopped", "replied");
        assertThat(StopRules.reasonToStop(lead)).isEqualTo("replied");
        assertThat(StopRules.reasonToStop(new Document("sequence_active", false))).isEqualTo("sequence stopped");
    }

    @Test
    void engagedLeadStops() {
        assertThat(StopRules.reasonToStop(new Document("status", "Meeting booked"))).contains("Meeting booked");
    }

    @Test
    void backoffGrowsAndCaps() {
        assertThat(OutreachWorker.backoff(1)).isEqualTo(Duration.ofMinutes(2));
        assertThat(OutreachWorker.backoff(2)).isEqualTo(Duration.ofMinutes(4));
        assertThat(OutreachWorker.backoff(3)).isEqualTo(Duration.ofMinutes(8));
        assertThat(OutreachWorker.backoff(20)).isEqualTo(Duration.ofMinutes(60));
    }
}
