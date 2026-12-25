# 10. Revamp roadmap: 0 → 100

Goal: a business enters its website and ends with booked meetings. It should run safely for more than one customer, and you should be able to demo it without anything faked on screen.

Order: **make it safe → make what exists work → swap in Claude and replace scraping → finish outreach → build the meeting step → make the numbers real → harden for production.** Each phase ends with something you can demo.

```mermaid
flowchart LR
    P0[P0 Clean slate<br/>& local dev] --> P1[P1 Fix security<br/>& broken paths]
    P1 --> P2[P2 AI layer +<br/>new discovery]
    P2 --> P3[P3 Outreach<br/>done right]
    P3 --> P4[P4 Reply →<br/>meeting]
    P4 --> P5[P5 Real analytics<br/>& learning]
    P5 --> P6[P6 Production<br/>hardening]
```

---

## Phase 0: Clean slate and local dev

- [x] Delete `back-end/data/`, root-level CSV/JSON artefacts, `Scraper_main.py`, `Intent.py`, `temp_placeholder.txt`, logs, `../test_*.py`, dead frontend files (`LandinIntro`, `DemoLeadsPage`, `screens/index.js`). Untrack `.claude/settings.local.json`; `.gitignore` now blocks `*.csv`, `*.log`, `.env*` and `back-end/data/`.
- [x] Purged `back-end/data` and the CSVs from git history on all branches and force-pushed (S6; it was test data, so this was cleanup, not a data incident).
- [ ] Rotate every key that has ever lived in `.env` / Render (Scrape.do was already rotated). **Yours to do** in each provider's dashboard.
- [x] `back-end/.env.example` listing every variable; `apiKey.env.example` deleted; one loader (`app/core/config.py`, plain Python rather than pydantic-settings) that loads `.env` once and owns ENV, URLs, secrets, signup and cookie settings. Other modules move onto it as they're touched.
- [x] Provider-agnostic LLM client (`LLM_PROVIDER` / `LLM_API_KEY` / `LLM_MODEL`), see [11](11-llm-providers.md).
- [x] `ENV=dev|prod` (default prod): in dev, `https_only`/`secure` off and `SameSite=Lax` (D3). Prod refuses to start with default or short secrets (S5). Logout clears cookies with matching flags (F3). DEBUG prints removed from auth, log level from `LOG_LEVEL`.
- [x] `docker-compose.yml` (MongoDB) + `scripts/dev.ps1`; `REACT_APP_API_BASE` defaults to localhost under `npm start`.
- [x] **Bootstrap access** (F2): `BOOTSTRAP_ADMIN_EMAILS` lets listed emails sign in and get their own org; `SIGNUP_MODE=invite|open` switches self-serve signup. Rejected users land on `/login?error=invite_only` with a readable message.
- [x] Pin `requirements.txt` + `.python-version`; `requirements-dev.txt` with `pytest`, `ruff`, `mongomock`; `tests/test_api_smoke.py`, `test_config.py`, `test_auth_signup.py` (known bugs recorded as strict `xfail`); GitHub Actions CI (backend tests + frontend build). Also fixed B12 (`/campaigns/health` shadowed).

**Done when:** a fresh clone runs locally with one command, you can log in with Google, and tests run in CI.

## Phase 1: Fix security and broken paths

- [x] Tenant isolation everywhere (S1, S2): `app/core/tenancy.py` (`find_lead`, `get_lead_or_404`, `find_campaign`) used by every lead/email/campaign lookup; another org's record looks exactly like a missing one (404). New `emails` rows carry `org_id`. `tests/test_tenant_isolation.py` tries org B's IDs as org A on every ID-taking endpoint.
- [x] Webhook auth (S3): Postmark webhooks require basic auth (`POSTMARK_WEBHOOK_USER` / `POSTMARK_WEBHOOK_PASSWORD`, constant-time compare; prod refuses to start with `POSTMARK_TOKEN` set and no password). `/intent/webhooks/engagement` requires `X-API-KEY` and an `org_id`. Inbound replies must match both lead and campaign.
- [x] Role validation (S4): roles are `owner`/`admin`/`member` only; owners invite admins or members, admins invite members; `owner` only moves by transfer. Old invites with odd roles become `member` on accept. Prod startup check for secrets (S5) landed in Phase 0.
- [x] Fixed B1–B4, B6–B12, B14–B16 (see the status table in [09](09-issues-audit.md)). Run `python -m app.scripts.create_indexes` once against production to swap the global `leads.url` and `model_registry.model_id` indexes for per-org ones.
- [x] Frontend: `utils/apiFetch.js` refreshes the session on 401 (one shared refresh for concurrent requests) plus a 25-minute keep-alive (F1); `Shell` follows the URL and plays the splash once per browser session (F4); line-buffered NDJSON parser that reports server errors and early disconnects (F5). F2 and F3 landed in Phase 0.
- [x] Analytics computed from the org's own leads: found / contacted / opened / replied / bounced, per-campaign rows, leads added per day; empty states instead of mock charts (F8).

**Done when:** every endpoint is covered by an isolation test, no endpoint 500s in the smoke suite, and a session survives a day.

## Phase 2: AI layer and new discovery

Claude was dropped as the default for cost reasons (see [11](11-llm-providers.md)), so this phase targets any cheap OpenAI-compatible model.

- [x] Structured LLM tasks (`app/services/llm/`): one Pydantic schema per task, JSON mode, one repair retry with the validation error, then `LLMOutputError` (no silent `{}`). `LLM_DRY_RUN=1` returns fixtures. `LLM_MODEL_<TASK>` picks a model per task, and token usage is counted per model. Eval set in `back-end/evals/` (10 sites, 40 snippets across two ICPs, 30 replies; smaller than planned): `python -m evals.run` reports accuracy, unusable answers, latency, tokens and cost.
- [~] **Discovery v2**: search is behind `search_web()` (`SEARCH_PROVIDER`), and an AI judge (`services/lead_judge.py`) reads results in batches of 10 and returns person, role, company, domain, intent score, reason and a quote. Quotes not found in the result text are dropped. Search uses Serper.dev (Google results as JSON) when `SERPER_API_KEY` is set, with Scrape.do as the fallback; decision 3 settled on 2026-12-06 after the comparison in [12-search-providers.md](12-search-providers.md).
- [x] Background jobs (`services/discovery_jobs.py`): `POST /campaigns/{id}/discover` starts a job in a thread and returns at once. Progress lives in `jobs`, results in `lead_candidates` (saved after each stage). The UI polls, can run it in the background, reconnects after a refresh, and the review modal reads saved candidates (`GET /candidates`, `POST /confirm` with `candidate_ids`). A job silent for 10 minutes reports failed (e.g. after a deploy).
- [x] Intent scoring folded into discovery: the judge's verdict replaces the substring score; only judged-relevant leads (score ≥ 50) get email lookups. Rejected results stay visible under "Filtered out".
- [ ] Enrichment v2: company domain now comes from the judge or the URL, MX is checked and guessed emails are flagged (Phase 1). A licensed finder + verifier waits on decision 4.

**Done when:** "Find Leads" on a real site returns ≥ 20 relevant, evidence-backed leads, survives a page refresh, and the scraping proxy is optional.
Status: surviving a refresh works (tested in the browser on a local backend). The proxy is optional: Serper is the default search when its key is set. The ≥ 20 leads check needs an LLM key and a live search run.

## Phase 3: Outreach done right

- [x] Sending channel: the user's own Gmail / Google Workspace mailbox via OAuth (decision 1). Refresh tokens encrypted (AES-256-GCM, `MAILBOX_TOKEN_KEY`); Email Hub and the outreach engine send through the Gmail API, follow-ups stay in one thread, the engine polls those threads for replies and bounces every 5 minutes. Per-mailbox daily cap. Microsoft 365 is not done yet; Postmark stays for verified-domain sends from Email Hub.
- [x] Every outbound email: footer with company name, postal address and a signed unsubscribe link (`/u/{token}`, HMAC, no DB row), plus RFC 8058 one-click `List-Unsubscribe` headers. Approving or cold-sending is refused until the org has a postal address. Unsubscribe links, "unsubscribe" replies and spam complaints call `suppress()`: every lead with that address in the org becomes do-not-contact, unsent messages are cancelled, and the address goes on a suppression list that enrollment checks (`services/suppression.py`). Answers to someone who replied carry no footer.
- [x] Campaign-linked sends (F6) and sender identities per org (F7, Settings → Outreach; sends from any other address are refused). Threading: every email we send carries our own `Message-ID`; follow-ups and answers set `In-Reply-To`/`References` to the previous email in the conversation (an earlier step or the prospect's reply). Gmail sends also stay in the Gmail thread. Postmark keeping a custom `Message-ID` is to be confirmed on the first live send.
- [x] **Sequences**: step 1 + up to 2 follow-ups at set intervals, auto-stopped by reply/bounce/unsubscribe; a scheduler sends due steps. The scheduler is the Java outreach engine ([outreach-engine/](../outreach-engine/README.md)): atomic claims, per-mailbox daily caps, retries, stop rules, dry-run sender by default.
- [x] Human approval queue: the **Outreach** screen. "Add leads" lists the campaign's leads with why any can't be contacted, and AI writes 1–3 step sequences (`POST /sequences/generate`, follow-ups as "Re:" with a new angle each time); the queue groups drafts by lead, with inline edit, approve and cancel. Leads who replied, booked, bounced or were won/lost can't get a cold sequence.

**Done when:** a campaign can send a 3-step sequence to approved leads from a real mailbox, replies show up in the thread, and stop rules work.

## Phase 4: Reply → meeting (the missing finish line)

- [x] On each inbound reply the model classifies it (8 categories incl. `question`); the webhook stops the lead's follow-ups at once and drafts the answer in the background (`services/reply_handling.py`). The Email Hub has a "Needs reply" filter and opens the thread with the draft in the composer; nothing sends until the user clicks Send.
- [~] `meeting` / `positive` / `question` drafts include the org's booking link (Settings → Outreach). Cal.com bookings arrive by signed webhook (`/meetings/webhooks/calcom/{id}`, `X-Cal-Signature-256`), create a `meetings` row and move the lead to "Meeting booked"; cancellations are recorded. Meetings set up another way are recorded by hand. Not done: Calendly, and proposing slots from Google/Microsoft free/busy.
- [x] `later` → `follow_up_at` on the lead (shown on the board); `referral` → the referred person becomes a new lead in the same campaign; `objection` → a handling draft; `unsubscribe` → do-not-contact org-wide.
- [x] Pipeline board (**Pipeline** screen): New → Contacted → Replied → Meeting booked → Won/Lost, drag and drop or a stage menu, upcoming meetings on top.

**Done when:** a test prospect can reply "sure, let's talk", get a booking link in the approved reply, book, and the meeting appears in Connecttr.

## Phase 5: Real analytics and learning

- [x] Event pipeline: `events` rows for sent (Python and the Java engine), delivered, opened, clicked, replied, bounced, spam, unsubscribed, meeting booked/cancelled, won, lost, with org, campaign, lead, step, variant and time. Webhook retries are deduplicated by key.
- [x] Analytics (`GET /analytics/summary`, rewritten **Analytics** screen): funnel found → contacted → opened → replied → meeting → won, per-campaign table, reply rate by step, draft variant and role, sends and reply rate by hour, sends per day. Counts are per lead; a reply is credited to the last email before it.
- [~] Learning: "Auto" picks the A/B/C draft variant by Thompson sampling over reply rates from `events` (uniform until replies arrive). Not done: reinforcing discovery signals from leads that reached meetings, and deleting the unused logic in `predict.py` / `learning_service.py`.

**Done when:** every number on the analytics page comes from the database, and the variant chooser changes behaviour based on outcomes.

## Phase 6: Production hardening

- [~] One origin with `SameSite=Lax` cookies (D2): done for the Lightsail deploy (`COOKIE_SAMESITE=lax`); the Fargate stack still uses `None` until it gets a custom domain.
- [~] Deployment: start on one Lightsail box (Caddy + API + engine, ~$12/month; Terraform in `infra/lightsail`, manual **Deploy to Lightsail** workflow) and move to ECS Fargate (`infra/aws`) when it outgrows it. Both in [13-aws-deployment.md](13-aws-deployment.md); neither applied yet. GitHub Actions runs Python, Java, frontend and Terraform checks. Error alerts and nightly encrypted backups built 2026-12-21; both need their settings filled in on the server.
- [~] Launch readiness ([14-launch-readiness.md](14-launch-readiness.md)): per-prospect export and erasure, contact-form TTL, honest public site, draft legal pages, outreach-rules acceptance, tracking opt-in, CSRF origin check, CSP, rate limits on AI endpoints. Org deletion, retention periods, source notice line, per-org limits with auto-pause and separate keys added 2026-12-21. Still to do: legal review, DPA.
- [~] Usage limits per org and day (sends, lead searches, AI jobs) done 2026-12-21. Still to do: token costs per org; billing if you're charging.
- [ ] Vite migration for the frontend; split `CampaignManager.jsx` and `EmailHub.jsx`.

---

## Decisions only you can make

1. **Sending channel**: user's own mailbox via OAuth (recommended for cold outreach), a cold-email-friendly provider, or Postmark for opt-in mail only.
2. **Signup**: open self-serve vs invite-only beta.
3. **Lead sources**: decided 2026-12-06: Serper.dev for search, Scrape.do kept as fallback ([12-search-providers.md](12-search-providers.md)).
4. **Email finding**: which paid enrichment/verification provider, if any (affects per-lead cost).
5. **Model budget**: decided 2026-12-12: stay on Gemini's free tier (`gemini-3.1-flash-lite`) for now; first eval results in [11](11-llm-providers.md). Revisit before real prospect data goes through it (free-tier data trains Google's models) or if rate limits slow discovery.
6. **Who it's for first**: the old data shows two very different ICPs (photography studios and AI consultancies). Picking one target customer makes prompt tuning and evals much easier.
