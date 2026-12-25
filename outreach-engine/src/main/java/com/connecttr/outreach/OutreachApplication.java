package com.connecttr.outreach;

import org.springframework.boot.SpringApplication;
import org.springframework.boot.autoconfigure.SpringBootApplication;
import org.springframework.boot.context.properties.ConfigurationPropertiesScan;
import org.springframework.scheduling.annotation.EnableScheduling;

/**
 * Connecttr outreach engine.
 *
 * <p>The Python API drafts sequence emails and a person approves them; approved
 * messages land in the {@code outbound_messages} collection. This service sends
 * them when they are due, one mailbox's daily cap at a time, and stops a lead's
 * sequence as soon as the lead replies, bounces or unsubscribes.
 */
@SpringBootApplication
@EnableScheduling
@ConfigurationPropertiesScan
public class OutreachApplication {

    public static void main(String[] args) {
        SpringApplication.run(OutreachApplication.class, args);
    }
}
