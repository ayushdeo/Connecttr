# Outreach engine (Java / Spring Boot)

Sends Connecttr's approved sequence emails. The Python API drafts the emails and a
person approves them (`/sequences/*`); this service does the sending, so a slow AI
call or an API deploy never holds up or duplicates an email.

```
Python API                         MongoDB: outbound_messages              outreach-engine (this)
/sequences/enroll   -> draft  ─┐
/sequences/approve  -> approved├─> claim due (atomic) -> sending -> send -> sent
/sequences/cancel   -> cancelled                              │          └─> next step due in N days
replies and bounces set lead flags   ───────────────────────> stop rules cancel the rest
```

## What it does on each poll (every 30 s)

1. **Parks crashed sends.** A message left in `sending` past its 5-minute lease goes to
   `needs_review`. The provider may already have sent it, so it is never resent on its own.
2. **Claims due messages one at a time** with a single `findAndModify` (`approved` and
   `send_after <= now` → `sending`). Any number of engine instances can run; each
   message is owned by exactly one. A unique index on (org, campaign, lead, step)
   stops a step from being queued twice.
3. **Applies stop rules** right before sending: `do_not_contact`, a stopped sequence
   (reply, bounce, spam complaint), or a lead already replied/booked. The message and
   every later step are cancelled.
4. **Enforces the per-mailbox daily cap** (`mailbox_usage`, one counter per org + sender +
   UTC day, taken with a conditional `$inc`). Over the cap, the message moves to the
   next day with a little jitter, and that wait doesn't count as a failed attempt.
5. **Sends** from the Gmail mailbox the user connected. A message whose address isn't connected
   waits, with the reason shown on it. `OUTREACH_SENDER=log` only logs, for dry runs.
6. **On success**, records the email in the lead's thread (`emails`), moves the lead to
   `Sent`, and makes the next step due `delay_days` later. **On failure**, retryable errors
   (timeouts, 429, 5xx) back off 2 → 4 → 8 minutes up to 3 attempts, and permanent ones
   (bad address, inactive recipient) fail at once. The mailbox slot is returned either way.

## Run it

```powershell
# needs JDK 21; MongoDB from `docker compose up -d mongo`
$env:OUTREACH_SENDER = "log"; mvn spring-boot:run   # dry run: logs instead of sending
mvn verify                                # unit tests + MongoDB integration tests (Docker)
```

| Setting (env var) | Default | |
|---|---|---|
| `MONGO_URI`, `MONGO_DB_NAME` | localhost, `kodingbolte_db` | same database as the API |
| `OUTREACH_SENDER` | `gmail` | `log` for a dry run |
| `OUTREACH_DAILY_CAP` | 30 | per sending address per UTC day |
| `OUTREACH_POLL_INTERVAL`, `OUTREACH_BATCH_SIZE` | 30s, 20 | |
| `OUTREACH_MAX_ATTEMPTS`, `OUTREACH_LEASE` | 3, 5m | |
| `MAILBOX_TOKEN_KEY`, `GOOGLE_CLIENT_ID`, `GOOGLE_CLIENT_SECRET` | | same values as the API; without them messages wait |

Health: `GET :8081/actuator/health`. On AWS it runs as its own ECS Fargate service with
no inbound traffic ([docs/13](../docs/13-aws-deployment.md)).
