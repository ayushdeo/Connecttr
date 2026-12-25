# 9. Issues audit

Every problem found, grouped and ranked. **Confirmed** = reproduced on 2026-12-05 with a smoke script (FastAPI TestClient + mongomock, two fake orgs, no network). **Read** = found by reading the code; the path is clear but it wasn't executed.

Severity: 🔴 fix before anyone else uses it · 🟠 breaks a feature · 🟡 quality / tech debt.

## Fix status (updated 2026-12-06, Phase 2)

| Status | IDs |
|---|---|
| **Fixed**, with a regression test where it can be tested | S1, S2, S3, S4, S5, S6, B1, B2, B3, B4, B6, B7, B9, B10, B11, B12, B14, B15, B16, F1, F2, F3, F4, F5, F8, D3, D4, D6 |
| **Fixed, no automated test** | B8 (company domain resolution + real MX lookup), S8 (no DEBUG prints, `LOG_LEVEL`, webhook events store routing fields only, not raw payloads) |
| **Open, planned** | S7 and F6, F7 (Phase 3: outreach), B5 and B13 (Phase 5: analytics and learning), D1, D2, D5 (Phase 6), D7 (search source: waits on decision 3 in [10](10-revamp-roadmap.md)), F9, F10, F11 (small cleanups, any time) |

The tables below keep the original findings as they were found.

## Security and privacy (S)

| ID | Sev | Issue | Where | How known |
|---|---|---|---|---|
| S1 | 🔴 | **Cross-tenant data leak.** `GET /emailhub/leads` returns every org's leads. `/templates`, `/send`, `/threads/{id}`, `/classify-reply` and `/leads/import` don't check `org_id`. | `api/email_hub.py:47-70, 76-97, 152-178, 239-246, 259` | Confirmed: org A's request returned org B's lead |
| S2 | 🔴 | `run_intent_pipeline` loads **all** leads of all orgs (`find({})`) and looks up the campaign without an org filter. `check_campaign_health` and `/intent/campaigns/{id}/health` aren't org-scoped either. | `services/intent_service.py:93-98`, `services/campaign_health.py:20`, `api/intent_analytics.py:203` | Read |
| S3 | 🔴 | **Unauthenticated webhooks.** Anyone can POST fake replies (marks leads Responded, burns LLM calls), fake bounces/spam (blacklists domains, sets do-not-contact) or engagement events. Postmark supports basic auth in the webhook URL; use it plus a shared secret. | `api/email_hub.py:297, 397`, `api/intent_analytics.py:61` | Read |
| S4 | 🔴 | Roles aren't validated. An admin can invite someone as `owner` or with any string role (stored `superadmin` in the test). Role change accepts any string. | `api/orgs.py:42-86, 118-126` | Confirmed (invite stored with role `superadmin`) |
| S5 | 🔴 | Insecure defaults: `SECRET_KEY="supersecretkey_change_me_in_production"`, `API_SECRET="change_me_in_prod"`. If unset in production, anyone can mint JWTs. | `core/security.py:8`, `api/pipeline.py:9` | Read |
| S6 | ✅ | ~~Public repo contained lead data~~ in `back-end/data/*.json|csv` and `back-end/*.csv`. **Resolved 2026-12-05:** deleted and purged from all branch histories. The owner confirmed it was test data from their own runs, not real prospects. | `back-end/data/`, `back-end/*.csv` | Resolved |
| S7 | 🟠 | No unsubscribe link, no postal address, and the "unsubscribe" reply category isn't acted on. Guessed addresses are sent to. Cold-email compliance (CAN-SPAM, GDPR/PECR) and Postmark's acceptable-use policy. | `services/postmark_client.py`, `api/email_hub.py:344-382` | Read |
| S8 | 🟡 | Production logging at DEBUG, OAuth client ID printed, raw webhook payloads (full reply emails) stored in `events`. | `main.py:10`, `api/auth.py:48-49`, `api/email_hub.py:358` | Read |

## Backend bugs (B)

| ID | Sev | Issue | Where | How known |
|---|---|---|---|---|
| B1 | 🟠 | **NameError crashes**: `os` not imported → `GET /intent/ml/status` always 500. `update_q` undefined → `POST /intent/webhooks/engagement` always 500. `get_audit_collection` not imported in `orgs.py` → invite create/resend/revoke and ownership transfer 500 after doing their work. | `api/intent_analytics.py:148, 211`; `api/orgs.py:76, 175, 259, 288` | Confirmed (all three) |
| B2 | 🟠 | `ObjectId(lead_id)` raises `InvalidId` for the app's own 32-hex lead IDs before the fallback runs → `/intent/score/*` and `/intent/explain/*` 500 | `api/intent_analytics.py:18, 44, 73` | Confirmed |
| B3 | 🟠 | Raw Mongo documents (with `ObjectId`) returned → `/intent/orgs/behavioral-metrics` 500 once data exists; same pattern in `optimization-metrics` | `api/intent_analytics.py:161-178, 191-201` | Confirmed |
| B4 | 🟠 | `run_reinforcement_tuner`: `delta` only assigned when the error > 5%, used unconditionally → `UnboundLocalError` | `services/learning_service.py:75, 99` | Confirmed |
| B5 | 🟠 | Learning loop never runs: nothing calls `run_reinforcement_tuner` or `run_promotion_check`. `LEARNING_MODE` defaults to off. Postmark events don't feed engagement counts. | — | Read (grep: no callers) |
| B6 | 🟡 | Weights stored in `model_registry` but analytics and rollback read/write `engine_config` | `api/intent_analytics.py:193, 228`; `services/model_registry.py` | Read |
| B7 | 🟠 | Intent pipeline reads `title` (discovered leads have `name`), uses `created_at` that discovered leads don't have, and its "push to hub" upsert overwrites the lead's `name` with `"Unknown"` and drops `org_id` scoping | `services/intent_service.py:119, 135, 196-204` | Read |
| B8 | 🟠 | Enricher treats `lead["company"]` (a company name) as a domain → Hunter and guessing almost never run for LinkedIn leads. "MX check" is an A-record lookup. | `services/contact_enricher.py:117-145, 202-238` | Read |
| B9 | 🟡 | `create_indexes.py` makes `model_registry.model_id` unique, but documents have no `model_id` → second org's weights insert fails | `scripts/create_indexes.py:79` | Read |
| B10 | 🟡 | Extraction failure returns `"Extraction Error: …"` as page text, which then goes to the LLM as the website | `services/web_extractor.py:154`, `api/campaigns.py:165-171` | Read |
| B11 | 🟠 | Unique index on `leads.url` is global → two orgs (or two campaigns) can't hold the same lead | `scripts/create_indexes.py:23` | Read |
| B12 | 🟡 | `GET /campaigns/health` is shadowed by `GET /campaigns/{cid}` → 401 | `main.py:117`, `api/campaign_store.py:64` | Confirmed |
| B13 | 🟡 | `template_performance.conversion_rate` is sorted on but never written; status `Clicked` is checked but never set | `api/email_hub.py:131`, `services/campaign_health.py:22` | Read |
| B14 | 🟡 | LLM wrappers swallow errors: drafts come back empty with no message; failed reply classification becomes `not_interested` | `services/perplexity_writer.py:91`, `services/reply_classifier.py:33` | Read |
| B15 | 🟡 | Invite email retry sleeps 1+2+4 s inside the request handler | `api/orgs.py:155-170` | Confirmed (7 s request) |
| B16 | 🟡 | Async handlers in `intent_analytics.py` call blocking PyMongo, which stalls the event loop | `api/intent_analytics.py` | Read |

## Frontend (F)

| ID | Sev | Issue | Where |
|---|---|---|---|
| F1 | 🔴 | Access cookie lasts 30 min and the frontend never calls `/auth/refresh` → users are logged out every 30 minutes | `context/AuthContext.jsx`; `api/auth.py:206` |
| F2 | 🔴 | Invite-only with no bootstrap: the first user can't get in without a hand-made DB row. Rejected users see a raw JSON 403 on the API domain instead of `/login?error=invite_only`. | `api/auth.py:128-138` |
| F3 | 🟠 | Logout's `delete_cookie` omits `samesite="none", secure=True`, so browsers may keep the cookies | `api/auth.py:292-293` |
| F4 | 🟠 | `Shell` ignores the URL (always dashboard), and replays a 6-second splash on every mount; `/settings/organization` is unreachable by URL | `layout/Shell.jsx` |
| F5 | 🟠 | Discovery stream parser parses each network chunk separately; a `final` message split across chunks is silently dropped and the review modal never appears | `screens/CampaignManager.jsx:562-588` |
| F6 | 🟠 | Email Hub always sends `campaign_id: "default"` and `choice: "manual"` → no per-campaign stats, A/B never runs, sequence/do-not-contact checks skipped (the "default" branch doesn't check them) | `screens/EmailHub.jsx:307-317`; `api/email_hub.py:153-170` |
| F7 | 🟡 | Hard-coded sender list (`ayush@`, `info@`, a named third person `@connecttr.com`) | `screens/EmailHub.jsx:20-24` |
| F8 | 🟠 | Analytics cards and charts are hard-coded fake numbers | `screens/AnalyticsDashboard.jsx:60-160` |
| F9 | 🟡 | Event badges read `ev.RecordType`; stored events use `type` → never render | `screens/EmailHub.jsx:131-140` |
| F10 | 🟡 | "Edit Brief" button has no handler; no campaign edit/delete anywhere | `screens/CampaignManager.jsx:~800` |
| F11 | 🟡 | Dead files (`screens/index.js`, `LandinIntro.jsx`, `DemoLeadsPage.jsx`, `DemoSidebar.jsx`, build logs); CRA is unmaintained | `front-end/src` |

## Deployment and ops (D)

| ID | Sev | Issue |
|---|---|---|
| D1 | 🟠 | No `render.yaml`/Dockerfile/CI, unpinned `requirements.txt`, no pinned Python. Deploys aren't reproducible. |
| D2 | 🔴 | Auth depends on third-party cookies across two sites (`SameSite=None`). Breaks in Safari and under stricter cookie settings. |
| D3 | 🟡 | `SessionMiddleware(https_only=True)` and `secure` cookies regardless of environment → local login over http depends on the browser |
| D4 | 🟠 | Discovery + enrichment run minutes long inside one HTTP request with no persistence; a dropped connection loses the results |
| D5 | 🟡 | Rate limiter keys on remote IP; behind Render's proxy that's probably the proxy, unless forwarded headers are trusted |
| D6 | 🟡 | `Scraper_main.py` does network calls and DB writes **at import**; `run_phase3_simulation.py` writes fake leads to the real DB without `--dry-run` |
| D7 | 🟡 | Google SERP HTML parsing via Scrape.do: brittle, paid per call, against Google's terms ([06](06-scraping-and-discovery.md)) |

## Test coverage
4 tests, all trivial. No API tests, no tenant-isolation tests, no frontend tests beyond the CRA default (which would fail). Every 🔴/🟠 above should get a regression test when it's fixed. The smoke script used for this audit is the seed for `tests/test_api_smoke.py`.
