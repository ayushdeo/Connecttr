# 7. Deployment and configuration

## Current deployment (from code and docs; no `render.yaml` in the repo)
- **Backend**: Render web service at `https://connecttr.onrender.com`, Gunicorn with Uvicorn workers. The start command isn't in the repo. Presumably something like `gunicorn app.main:app -k uvicorn.workers.UvicornWorker` run from `back-end/`.
- **Frontend**: Render static site (or similar) built from `front-end/` with `REACT_APP_API_BASE` set. `_redirects` gives SPA fallback.
- **Database**: MongoDB Atlas.
- There's no `render.yaml`, Dockerfile, Procfile, CI workflow or pinned Python version. Deployment config lives only in the Render dashboard, so it can't be reviewed or reproduced.

## Environment variables

`back-end/.env.example` lists every variable with comments. `app/core/config.py` loads `back-end/.env` once, before anything else imports, and holds the settings that decide security behaviour. Other modules still read `os.getenv` directly; moving them into `config.py` happens as each module is touched.

| Variable | Required | Used in | Notes |
|---|---|---|---|
| `ENV` | prod: no (default) | config | `dev` = localhost defaults, `Secure`-less `SameSite=Lax` cookies, default secrets allowed. Unset = `prod` |
| `LOG_LEVEL` | no | main | default `INFO` in prod, `DEBUG` in dev |
| `BACKEND_PUBLIC_URL` | prod | config, auth | OAuth callback = `{this}/auth/callback/google`. Dev default `http://localhost:8000` |
| `FRONTEND_ORIGIN` | prod | config (CORS), auth redirect, invite links | One origin, no trailing slash. Dev default `http://localhost:3000` |
| `MONGO_URI` | yes | db | `mongodb://localhost:27017` with `docker compose up -d mongo` |
| `MONGO_DB_NAME` | no | db | default `kodingbolte_db` (the existing production DB); `.env.example` uses `connecttr_dev` |
| `SECRET_KEY` | prod | JWT + session cookie | **Prod refuses to start** if unset, the old default, or under 32 characters |
| `API_SECRET` | prod | pipeline | **Prod refuses to start** if unset or the old default |
| `GOOGLE_CLIENT_ID`, `GOOGLE_CLIENT_SECRET` | yes | auth | Google Cloud OAuth client; add `{BACKEND_PUBLIC_URL}/auth/callback/google` as an authorised redirect |
| `SIGNUP_MODE` | no | auth | `invite` (default): invited emails only. `open`: anyone gets their own org |
| `BOOTSTRAP_ADMIN_EMAILS` | first run | auth | Comma-separated; these emails sign in without an invite and get their own org as owner |
| `LLM_PROVIDER` | yes | llm_client | `gemini`, `deepseek`, `openrouter`, `groq`, `openai`, `custom`. See [11](11-llm-providers.md) |
| `LLM_API_KEY` | yes (except custom) | llm_client | Key for the chosen provider |
| `LLM_MODEL` | no | llm_client | Overrides the provider default |
| `LLM_BASE_URL` | custom only | llm_client | Any OpenAI-compatible `/v1` URL, e.g. Ollama |
| `LLM_MIN_OUTPUT_TOKENS` | no | llm_client | default 2048; floor so reasoning models don't run out of tokens before answering |
| `LLM_JSON_MODE` | no | llm_client | default `1`: ask for JSON output via `response_format`. Falls back automatically if the provider rejects it; set `0` to skip the attempt |
| `LLM_MODEL_<TASK>` | no | llm_client | Per-task model: `BRIEF`, `DISCOVER`, `DRAFT`, `REPLY`, `INTENT`. Lets you use a stronger model only where it pays off |
| `LLM_DRY_RUN` | no | llm/structured | `1` = no model calls; each task returns a fixture. Free local dev and tests |
| `GOOGLE_AI_API_KEY`, `GOOGLE_AI_MODEL` | legacy | llm_client | Still honoured: if `LLM_PROVIDER` is unset they select Gemini |
| `REQUEST_TIMEOUT_SECONDS` | no | llm_client | default 60 |
| `SEARCH_PROVIDER` | no | lead_discovery | `serper`, `scrapedo` or `fixture` (canned results for demos/tests). Empty: `serper` if `SERPER_API_KEY` is set, else `scrapedo`. Comparison in [12-search-providers.md](12-search-providers.md) |
| `SERPER_API_KEY` | yes for discovery with `serper` | lead_discovery | serper.dev; 2,500 free searches. If a Serper call fails and `SCRAPEDO_TOKEN` is set, that query falls back to Scrape.do |
| `SCRAPEDO_TOKEN` | yes for discovery with `scrapedo`; recommended anyway | web_extractor, lead_discovery | Website fallback when a plain fetch fails, and Serper's fallback |
| `HUNTER_API_KEY` | no | contact_enricher | |
| `POSTMARK_TOKEN`, `POSTMARK_BROADCAST`, `INBOUND_DOMAIN` | yes for sending | postmark_client | Read at import; restart after changing |
| `POSTMARK_FROM_EMAIL` | no | orgs (invites) | default `support@connecttr.com` |
| `POSTMARK_WEBHOOK_USER`, `POSTMARK_WEBHOOK_PASSWORD` | prod with Postmark | webhooks | Basic-auth credentials Postmark must send. Put them in the webhook URLs: `https://postmark:<password>@<api>/emailhub/webhooks/postmark/inbound` (and `/events`). Prod refuses to start if `POSTMARK_TOKEN` is set and the password is missing or under 16 characters |
| `EXPERIMENT_MODE` | no | email_hub | `production` / `research` |
| `LEARNING_MODE`, `LEARNING_RATE`, `LEARN_MIN_EVENTS` | no | learning | |
| `EMAILHUB_URL` | no | intent_service | default `http://localhost:8000` |
| `RENDER` | set by Render | main | turns on HSTS |
| `REACT_APP_API_BASE` | no | front-end config.js | Unset: `http://localhost:8000` under `npm start`, the Render URL in production builds |

> **Before the next Render deploy:** set `ENV=prod` (or leave it unset), make sure `SECRET_KEY` is at least 32 characters and `API_SECRET` is set, and if Postmark is configured set `POSTMARK_WEBHOOK_PASSWORD` and add the credentials to both webhook URLs in Postmark. Otherwise the backend refuses to start (or Postmark's webhooks get 401s). Then run `python -m app.scripts.create_indexes` once. Replace `GOOGLE_AI_API_KEY` with `LLM_PROVIDER` + `LLM_API_KEY` when convenient; the old name still works.

## External accounts needed

Google Cloud (OAuth client), MongoDB (Atlas in prod, Docker locally), one LLM provider ([11](11-llm-providers.md)), Scrape.do (optional after the revamp), Hunter.io (optional), Postmark (or a replacement) with a verified sending domain and an inbound domain whose MX points at Postmark, Render.

## Running locally

Needs Python 3.13, Node 22 and Docker (for MongoDB; or point `MONGO_URI` at Atlas and pass `-NoMongo`).

```powershell
Copy-Item back-end\.env.example back-end\.env   # then fill in Google OAuth, LLM key, BOOTSTRAP_ADMIN_EMAILS
powershell -ExecutionPolicy Bypass -File scripts\dev.ps1
```

The script starts MongoDB, creates `back-end/.venv` and `front-end/node_modules` if missing, and opens the backend (`:8000`) and frontend (`:3000`) in two windows. Sign in with an email listed in `BOOTSTRAP_ADMIN_EMAILS`; it gets its own organization.

Tests (no network, in-memory MongoDB):

```powershell
cd back-end
.venv\Scripts\python -m pytest -q
```

Tests marked `xfail` record known bugs from [09](09-issues-audit.md). When a fix lands, the test passes, strict xfail fails the run, and you remove the mark.

## Production auth across two domains

The frontend and API are on different sites (static host vs `connecttr.onrender.com`). Auth relies on cookies set by the API and sent with `fetch(..., credentials: "include")`, i.e. **third-party cookies** with `SameSite=None`. Safari blocks these by default, and other browsers increasingly restrict them. That shows up as "login succeeds, then immediately logged out". Fixes, best first:
1. Serve both under one site: `app.connecttr.com` (frontend) and `api.connecttr.com` (API) are same-site, so `SameSite=Lax` cookies work. Or proxy `/api/*` from the static host to the backend.
2. Or have FastAPI serve the built SPA itself (one origin).

## Render free-tier notes
Free web services sleep when idle, and the first request afterwards takes a while. Long discovery streams in one request are risky behind the proxy. The roadmap moves discovery to background jobs. Keep `--workers` small. The app holds no in-process state except the rate-limiter memory, which isn't shared between workers.

## Target deployment (roadmap Phase 6)
- Done in Phase 0: `docker-compose.yml` (MongoDB), `scripts/dev.ps1`, pinned `requirements.txt` + `.python-version`, GitHub Actions (`.github/workflows/ci.yml`: backend pytest + ruff syntax check, frontend build).
- Still to do: `render.yaml` blueprint (backend web service, static site, env var groups, health check `/health`), frontend tests in CI, custom domain with `app.` / `api.` subdomains.
