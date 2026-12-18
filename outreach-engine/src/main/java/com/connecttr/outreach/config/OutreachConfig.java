package com.connecttr.outreach.config;

import java.net.http.HttpClient;
import java.time.Clock;
import java.time.Duration;

import org.slf4j.Logger;
import org.slf4j.LoggerFactory;
import org.springframework.boot.ApplicationRunner;
import org.springframework.context.annotation.Bean;
import org.springframework.context.annotation.Configuration;

import com.connecttr.outreach.send.EmailSender;
import com.connecttr.outreach.send.GmailClient;
import com.connecttr.outreach.send.GmailEmailSender;
import com.connecttr.outreach.store.MailboxStore;
import com.connecttr.outreach.worker.ApiClient;
import com.connecttr.outreach.send.LogEmailSender;
import com.connecttr.outreach.send.PostmarkEmailSender;
import com.connecttr.outreach.store.OutboundStore;

import tools.jackson.databind.ObjectMapper;

@Configuration
public class OutreachConfig {

    private static final Logger log = LoggerFactory.getLogger(OutreachConfig.class);

    @Bean
    Clock clock() {
        return Clock.systemUTC();
    }

    @Bean
    HttpClient httpClient() {
        return HttpClient.newBuilder().connectTimeout(Duration.ofSeconds(10)).build();
    }

    @Bean
    GmailClient gmailClient(OutreachProperties props, MailboxStore mailboxes, HttpClient http, ObjectMapper json,
                            Clock clock) {
        GmailClient client = new GmailClient(props.gmail(), mailboxes, http, json, clock);
        if (!client.configured()) {
            log.warn("Gmail is not configured (MAILBOX_TOKEN_KEY, GOOGLE_CLIENT_ID, GOOGLE_CLIENT_SECRET): "
                    + "sequences from connected mailboxes are held, others are logged only");
        }
        return client;
    }

    @Bean
    ApiClient apiClient(OutreachProperties props, HttpClient http, ObjectMapper json) {
        ApiClient api = new ApiClient(props.api(), http, json);
        if (!api.configured()) {
            log.warn("API_SECRET is not set: Gmail replies won't be picked up");
        }
        return api;
    }

    @Bean
    EmailSender emailSender(OutreachProperties props, ObjectMapper json, HttpClient http, GmailClient gmail,
                            MailboxStore mailboxes, Clock clock) {
        EmailSender sender = switch (props.sender().toLowerCase()) {
            case "gmail" -> new GmailEmailSender(gmail, mailboxes, new LogEmailSender(), clock);
            case "postmark" -> new PostmarkEmailSender(props.postmark(), http, json);
            case "log" -> new LogEmailSender();
            default -> throw new IllegalStateException("Unknown outreach.sender '" + props.sender()
                    + "'. Use gmail, log or postmark.");
        };
        log.info("outreach engine: sender={} dailyCap={} poll={} worker={}", sender.name(), props.dailyCap(),
                props.pollInterval(), props.workerId());
        return sender;
    }

    @Bean
    ApplicationRunner createIndexes(OutboundStore store) {
        return args -> store.ensureIndexes();
    }
}
