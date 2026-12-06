# 3. Backend modules

Paths are relative to `back-end/`. "Status" is what the code does today. Bug IDs (e.g. **S1**) point into [09-issues-audit.md](09-issues-audit.md).

## Entry point and core

### `app/main.py`
Builds the FastAPI app.
- Sends all logging to stdout at DEBUG and quiets noisy libraries. The `nexus` logger is the app's own.
- Loads `back-end/.env`.
- **Fails at import** if `BACKEND_PUBLIC_URL` or `FRONTEND_ORIGIN` is missing. That's good in production; locally you have to set both.
- Middleware: security headers (HSTS only when `RENDER` is set), `SessionMiddleware` (used only by Authlib for OAuth state; `https_only=True`, which breaks OAuth on `http://localhost`: **D3**), CORS limited to exactly one origin, SlowAPI limiter (default 1000/hour per IP).
- Routers: campaigns, campaign_store, email_hub, auth, orgs, pipeline, intent_analytics.
- `/`, `/health`, `/campaigns/health`. The last one is shadowed by `GET /campaigns/{cid}` and returns 401 (**B12**).

### `app/db.py`
One lazy global `MongoClient`. `MONGO_URI` is read at **import time**, so `.env` must load before `app.db` is first imported (main.py does this). DB name defaults to `kodingbolte_db`. Getters exist for leads, emails, campaigns, users, organizations, org_invites, alerts, audit_logs, sessions. Other collections are reached with `get_database()["name"]`.

### `app/core/security.py`
JWT (HS256) creation; `SECRET_KEY` falls back to `"supersecretkey_change_me_in_production"` (**S5**). Tokens are valid for 30 days, but the cookie holding them lasts 30 minutes. Passlib/bcrypt helpers are unused (there are no passwords).

### `app/core/deps.py`
- `get_current_user`: token from the `access_token` cookie or a `Bearer` header → loads the user.
- `get_current_user_with_org`: 403 if the user has no `org_id`.
- `RoleChecker([...])`: role gate (`owner`/`admin`/`member`).

### `app/core/limiter.py`
SlowAPI keyed by remote IP. Behind Render's proxy, `get_remote_address` sees the proxy unless the app is run with forwarded-IP handling, so all users can share one bucket.

### `app/core/learning_config.py`
`LEARNING_RATE` (0.01), weight clamps 0.05–0.90, `LEARN_MIN_EVENTS` (30).

### `app/core/metrics.py`
`track_performance_metric`, `log_audit_event`. Unused.

## Routers (`app/api/`)

### `auth.py` (prefix `/auth`)
| Endpoint | Does |
|---|---|
| `GET /login/google` | Redirects to Google. Prints the client ID to the logs. |
| `GET /callback/google` | Upserts the user. Existing users without an org get a new org and role `owner`. **New users need a pending invite**, otherwise the response is a raw 403 JSON page (**F2**). Issues cookies, redirects to `/email-hub`. |
| `POST /refresh` | Rotates the refresh token, issues a new access cookie. Never called by the frontend (**F1**). Sets the refresh cookie twice (harmless). |
| `GET /me` | Current user. |
| `POST /logout` | Deletes the session row and the cookies. `delete_cookie` lacks `samesite="none", secure=True`, so browsers may keep the cross-site cookies (**F3**). |

### `campaign_store.py` (prefix `/campaigns`)
CRUD for campaigns, scoped by `org_id`. IDs are 12-char hex (not ObjectIds). `created_at` is a Unix float. There's no update or delete endpoint (the UI's "Edit Brief" button does nothing). `get_campaign_by_id(cid, org_id=None)` skips the org filter if `org_id` is omitted.

### `campaigns.py` (prefix `/campaigns`)
| Endpoint | Does |
|---|---|
| `POST /analyze` | Website text (or prompt) → LLM brief. Returns `fallback_needed` when validation fails. |
| `POST /{id}/discover` | Streams NDJSON: fixed progress steps (5, 15, 70, 98), then `final` with all leads and a summary. Discovery and enrichment run in the default threadpool. The per-query progress events those generators emit are thrown away, so the bar jumps. Nothing is saved. |
| `POST /{id}/confirm` | Upserts the selected leads with `org_id`, writes an audit row. |

### `email_hub.py` (prefix `/emailhub`)
| Endpoint | Does | Problems |
|---|---|---|
| `GET /leads` | Returns **every lead in the database** | No `org_id` filter: cross-tenant leak (**S1**) |
| `POST /leads/import` | Upserts leads | No `org_id` set (**S1**) |
| `POST /templates` | 3 LLM drafts for a lead | Lead and campaign fetched without org check (**S1**) |
| `POST /send` | Health check → 50/day/user cap → blacklist → Postmark → store message → lead `Sent` → `template_performance.sent++` | Lead lookup by email/id with no org filter. The UI always sends `campaign_id:"default"` (**F6**). Rate limit 20/hour/IP. |
| `GET /threads/{lead_id}` | Messages for a lead | No org check (**S1**) |
| `POST /classify-reply` | Re-classify an inbound message | No org check |
| `POST /webhooks/postmark/inbound` | Stores reply, LLM-classifies it, lead → `Responded`, stops sequence | Unauthenticated: anyone can forge replies (**S3**). Classification result is never acted on. |
| `POST /webhooks/postmark/events` | Open/Click → `Opened`, Bounce → `Bounced` + bounce stats + domain blacklist after 2, Spam → do-not-contact | Unauthenticated (**S3**). Doesn't increment engagement counts or call the scoring webhook. |

`select_template_variant` handles `choice == "Auto"`: in `EXPERIMENT_MODE=research` it uses Thompson sampling, otherwise 95% the promoted variant / 20% random / best `conversion_rate`. `conversion_rate` is never written anywhere, so "best" is arbitrary.

### `intent_analytics.py` (prefix `/intent`)
| Endpoint | Status |
|---|---|
| `GET /score/{lead_id}`, `GET /explain/{lead_id}` | **500** for normal lead IDs: `ObjectId(lead_id)` raises on 32-char hex IDs before the string fallback (**B2**) |
| `POST /webhooks/engagement` | **500 always**: `update_q` is undefined (**B1**). Also unauthenticated and not org-scoped. |
| `GET /orgs/behavioral-metrics` | **500** once any data exists: returns raw Mongo docs with `ObjectId` (**B3**) |
| `GET /orgs/optimization-metrics` | Reads `engine_config`, but weights live in `model_registry` (**B6**). Same ObjectId issue once `learning_updates` has rows. |
| `GET /campaigns/{id}/health` | Calls `check_campaign_health` without an org check |
| `GET /ml/status` | **500 always**: `os` not imported (**B1**) |
| `POST /ml/rollback` | Writes to `engine_config` (unused by scoring) |
| `GET /orgs/schedule-suggestion` | Top hours from `org_send_profiles` (always the defaults, since nothing writes there successfully) |

### `orgs.py` (prefix `/orgs`)
Members list / change role / remove; invites create / list / resend / revoke; usage. `get_audit_collection` is **not imported**, so ownership transfer, invite create, resend and revoke all raise `NameError` after doing their work (**B1**). Invite creation stores the invite, tries Postmark 3 times with 1+2+4 s sleeps inside the request, then crashes. `role` isn't validated: an admin can invite an `owner` or any made-up role (**S4**). The invite token in the emailed link is never checked; acceptance matches on email only.

### `pipeline.py` (prefix `/pipeline`)
`POST /classify` runs `run_intent_pipeline` behind `X-API-KEY`, which defaults to `"change_me_in_prod"` (**S5**).

## Services (`app/services/`)

| File | Role | Notes |
|---|---|---|
| `llm_client.py` | `call_llm(system, user, max_tokens, temperature)` → text via Gemini's OpenAI-compatible endpoint; `extract_json` pulls the first `{…}` with regex. 3 retries on HTTP errors. | The only file that talks to the LLM. The swap point for Claude. Default model `gemini-2.0-flash` (the tracker says to use 2.5). |
| `company_analyzer.py` | Website text → brief JSON + validation (`quality ≥ 0.4`, ≥ 2 queries, ICP ≥ 30 chars) | Good prompt. Truncates to 8 000 chars. |
| `web_extractor.py` | URL → markdown: Jina Reader → direct `requests` + markdownify → Scrape.do with `render=true` | Returns `"Extraction Error: …"` *as the text* on failure, which then gets sent to the LLM as website content. |
| `lead_discovery.py` | Brief queries → Google via Scrape.do → parse result cards → exclude jobs/own domain/excluded terms → keyword score → parse LinkedIn titles for name/role/company | See [06-scraping-and-discovery.md](06-scraping-and-discovery.md) |
| `contact_enricher.py` | Hunter.io → scrape portfolio URL → scrape source URL → guess `first.last@domain` | Treats `lead["company"]` (a *name*) as a domain (**B8**). The "MX check" is an A-record lookup. |
| `email_service.py` | Daily send cap, `upsert_leads_to_hub`, bounce processing, domain blacklist | Upsert with no `org_id` matches across orgs |
| `perplexity_client.py` | `classify_intent` (LLM, 0–100 + type) | Name is historical; calls Gemini |
| `perplexity_writer.py` | `generate_email_templates` (3 variants, tone and CTA by role) | Swallows every error and returns empty drafts, so the UI shows blank drafts with no message |
| `reply_classifier.py` | `classify_reply` → 7 categories | Errors become `not_interested`, which is the wrong default for a failure |
| `intent_service.py` | `run_intent_pipeline`, `calculate_composite_score` | Scans all orgs (**S2**). Reads `title`, which discovered leads don't have. Overwrites names with "Unknown" (**B7**). |
| `postmark_client.py` | Send via Postmark with Reply-To routing and open/click tracking | Loads `apiKey.env` at import. Reads env at import, so the server must restart after changes. |
| `campaign_health.py` | Bounce rate > 8% over ≥ 20 sent leads → pause campaign + alert | No time window despite the "48h" comment. Not org-scoped. |
| `experiments.py` | `thompson_select`, `run_promotion_check` | Promotion is never called |
| `learning_service.py` | `run_reinforcement_tuner` | Never called. `delta` undefined when the error is ≤ 5% (**B4**). |
| `model_registry.py` | Per-org weights in `model_registry` | `create_indexes.py` makes `model_id` unique, but documents don't have `model_id`, so a second org's insert can fail (null duplicate) (**B9**) |
| `scheduler_service.py` | Best send hours from engagement history | Fed by the broken engagement webhook |

## `app/ml/predict.py`
`predict_conversion_probability`: hand-weighted logistic over rule score, LLM score, persona, and hour of day. Not trained. "Hour of send" is the hour the pipeline ran, not when the email will go out.

## `app/models/`
Pydantic v1-style `Config` (deprecation warnings on v2). `UserBase.role` defaults to `"user"`, which RBAC doesn't recognise.

## Scripts and leftovers

| Path | What it is | Keep? |
|---|---|---|
| `app/scripts/create_indexes.py` | Creates indexes, incl. unique `leads.url` | Fix (`model_registry` index, `url` uniqueness should be per org) |
| `app/scripts/migrate_saas.py` | One-off migration to orgs | Archive |
| `app/scripts/run_phase3_simulation.py` | Writes fake leads into the **real** DB unless `--dry-run`; the CSV it writes has hard-coded "75.5, B" results | Delete or point at a test DB |
| `Scraper_main.py` | Original v0 scraper; **does network calls and DB writes at import time** | Delete |
| `Intent.py` | Original v0 intent script (Perplexity) | Delete |
| `migration_dry_run.py`, `audit_dry_run_simulation.py`, `*.json`, `*.csv`, `test_failure.log`, `temp_placeholder.txt` | Generated artefacts and scratch | Delete |
| `data/*.json, *.csv` | Old file-based store **with ~180 scraped real email addresses**, in a public repo (**S6**) | Delete and purge from history |
| `../test_extractor.py`, `../test_postmark_integration.py`, `../test_output.txt` | Ad-hoc scripts; the Postmark one imports functions that no longer exist | Delete or turn into tests |
| `tests/` | 4 tests: constants, a mock registry, the variant toggle | Replace with real tests |
| `requirements.txt` | Unpinned (except markdownify) | Pin versions |
