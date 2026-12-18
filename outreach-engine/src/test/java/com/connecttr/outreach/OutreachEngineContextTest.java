package com.connecttr.outreach;

import static org.assertj.core.api.Assertions.assertThat;

import org.junit.jupiter.api.Test;
import org.springframework.beans.factory.annotation.Autowired;
import org.springframework.boot.test.context.SpringBootTest;
import org.springframework.boot.testcontainers.service.connection.ServiceConnection;
import org.testcontainers.junit.jupiter.Container;
import org.testcontainers.junit.jupiter.Testcontainers;
import org.testcontainers.mongodb.MongoDBContainer;

import com.connecttr.outreach.send.EmailSender;
import com.connecttr.outreach.worker.ReplyPoller;

/** The whole application starts with the default settings (Gmail sender, no Google config yet). */
@SpringBootTest(properties = {"outreach.poll-interval=1h", "outreach.reply-poll-interval=1h"})
@Testcontainers(disabledWithoutDocker = true)
class OutreachEngineContextTest {

    @Container
    @ServiceConnection
    static final MongoDBContainer MONGO = new MongoDBContainer("mongo:7");

    @Autowired
    EmailSender sender;

    @Autowired
    ReplyPoller replies;

    @Test
    void startsWithTheGmailSenderAndAnIdleReplyPoller() {
        assertThat(sender.name()).isEqualTo("gmail");
        assertThat(replies.runOnce()).isZero();
    }
}
