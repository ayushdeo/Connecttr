# 5. Data model

MongoDB, one database (`MONGO_DB_NAME`, default `kodingbolte_db`). There are no schemas or migrations. Fields are whatever the code writes. IDs are mixed: users, orgs and invites use `ObjectId`; campaigns use a 12-hex `id`; leads and emails use a 32-hex `id` *and* Mongo's `_id`. Code that looks something up often tries one and then the other.

```mermaid
erDiagram
    organizations ||--o{ users : "org_id"
    organizations ||--o{ org_invites : "org_id"
    organizations ||--o{ campaigns : "org_id"
    campaigns ||--o{ leads : "campaign_id"
    leads ||--o{ emails : "lead_id"
    users ||--o{ sessions : "user_id"
    organizations ||--o{ template_performance : "org_id + campaign_id + variant"
    organizations ||--o| model_registry : "org_id"
```

## Core collections

| Collection | Key fields | Written by |
|---|---|---|
| `users` | `_id`, `email`, `name`, `picture`, `provider_user_id`, `org_id` (str), `role` (owner/admin/member), `is_active`, `last_login` | auth callback, orgs |
| `organizations` | `_id`, `name`, `owner_id`, `plan`; `limits{sends, discoveries, ai}` (overrides), `sending_paused{at, reason, by}`, `sending_resumed_at`, `delete_after`, `deletion_started_at` | auth callback, migration |
| `org_invites` | `org_id`, `email`, `role`, `token`, `expires_at`, `status` (pending/accepted/revoked) | orgs |
| `sessions` | `user_id`, `refresh_token_hash`, `expires_at` (30 days after last use; enforced, removed by daily maintenance), `user_agent`, `ip` | auth |
| `campaigns` | `id`, `org_id`, `owner_id`, `name`, `website`, `brief{services, icp_summary, lead_signals, search_queries, exclude_terms, exclude_domains, outreach_angles, quality}`, `created_at` (float), `status`/`pause_reason` (only when health pauses it) | campaign_store, campaign_health |
| `leads` | `id`, `org_id`, `campaign_id`, `name`, `company`, `role`, `email`, `email_candidates`, `score` (discovery 0–100), `status`, `match_reasons`, `source_url`, `url`, `snippet`, `portfolio_url`, `sequence_active`, `do_not_contact`, `sequence_reason_stopped`, `sent_variant`; and if the intent pipeline ran: `rule_score`, `llm_score`, `final_score`, `intent_label`, `kind`, `ai_reasoning`, `predicted_conversion_probability` | confirm, send, webhooks, intent pipeline |
| `emails` | `id`, `lead_id`, `campaign_id`, `direction` (outbound/inbound), `provider_msg_id`, `subject`, `text`, `sent_variant`, `classification{category, confidence, summary}`, `events[{type, payload, t}]`, `created_at` | send, webhooks |

`emails` has **no `org_id`**, so threads can only be scoped through the lead.

## Supporting collections

A collection that holds an organization's data must be listed in `app/services/org_deletion.py`
(a test checks this). `org_usage` (`org|kind|day` counters), `service_status` (last sign of life of
the engine, the backup and the daily maintenance) and `error_reports` (grouped errors) were added
2026-12-21.

`audit_logs`, `alerts`, `usage_stats` (`_id = emails:{org}:{user}:{date}`), `bounce_stats`, `blacklisted_domains`, `template_performance` (`sent`, `opens`, `clicks`, `positive_replies`, `is_promoted`; `conversion_rate` is read but never written), `org_send_profiles`, `signal_weights`, `model_registry`, `engine_config` (read and written by the analytics endpoints but never by scoring), `learning_updates`, `performance_metrics`, `campaign_audit_logs`.

## Lead status values actually used

```mermaid
stateDiagram-v2
    [*] --> New: discovered with email (verified)
    [*] --> Guessed: synthesized email
    [*] --> NeedsEmail: no email found
    NeedsEmail --> Guessed: user types email in review modal
    New --> Sent
    Guessed --> Sent
    Sent --> Opened: Open/Click event
    Sent --> Bounced: Bounce event
    Opened --> Responded: inbound reply
    Sent --> Responded
    Sent --> SpamComplaint
```

`Scored`, `Clicked` and `Archived` (mentioned in the old docs and in some queries) are never set. `Clicked` is checked in `campaign_health` and `learning_service`, so those counts are always missing clicks.

## Problems in the model
- Different ID schemes per collection, and lookups that guess between `id` and `_id`.
- The unique index on `leads.url` is global. Two orgs that discover the same LinkedIn post collide, and the second import fails or overwrites. It should be unique on `(org_id, campaign_id, url)`.
- `emails` and `template_performance` aren't consistently org-scoped.
- No TTL on `sessions`, `org_invites` or `usage_stats`.
- No soft delete or retention. Scraped personal data (names, emails, snippets) is kept forever, which matters for GDPR/CCPA ([06](06-scraping-and-discovery.md#legal-and-deliverability)).
