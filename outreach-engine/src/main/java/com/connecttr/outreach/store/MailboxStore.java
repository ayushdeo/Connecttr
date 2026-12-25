package com.connecttr.outreach.store;

import static org.springframework.data.mongodb.core.query.Criteria.where;

import java.util.Date;
import java.util.Optional;

import org.bson.Document;
import org.springframework.data.mongodb.core.MongoTemplate;
import org.springframework.data.mongodb.core.query.Query;
import org.springframework.data.mongodb.core.query.Update;
import org.springframework.stereotype.Component;

/** Gmail mailboxes users connected in the app ({@code mailboxes}, written by the Python API). */
@Component
public class MailboxStore {

    public static final String MAILBOXES = "mailboxes";

    private final MongoTemplate mongo;

    public MailboxStore(MongoTemplate mongo) {
        this.mongo = mongo;
    }

    public Optional<Document> find(String orgId, String email) {
        if (email == null) {
            return Optional.empty();
        }
        return Optional.ofNullable(mongo.findOne(new Query(where("org_id").is(orgId)
                .and("email").is(email.trim().toLowerCase()).and("provider").is("gmail")), Document.class, MAILBOXES));
    }

    /** Google refused the refresh token: the user must reconnect in Settings. */
    public void markReconnect(String mailboxId, String reason) {
        mongo.updateFirst(new Query(where("id").is(mailboxId)), new Update().set("status", "reconnect")
                .set("last_error", reason).set("updated_at", new Date()), MAILBOXES);
    }
}
