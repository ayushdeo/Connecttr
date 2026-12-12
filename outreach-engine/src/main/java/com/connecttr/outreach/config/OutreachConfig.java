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
    EmailSender emailSender(OutreachProperties props, ObjectMapper json) {
        EmailSender sender = switch (props.sender().toLowerCase()) {
            case "postmark" -> new PostmarkEmailSender(props.postmark(),
                    HttpClient.newBuilder().connectTimeout(Duration.ofSeconds(10)).build(), json);
            case "log" -> new LogEmailSender();
            default -> throw new IllegalStateException("Unknown outreach.sender '" + props.sender()
                    + "'. Use log or postmark.");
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
