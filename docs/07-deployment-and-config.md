# 7. Deployment and configuration

## Current deployment (from code and docs; no `render.yaml` in the repo)
- **Backend**: Render web service at `https://connecttr.onrender.com`, Gunicorn with Uvicorn workers. The start command isn't in the repo. Presumably something like `gunicorn app.main:app -k uvicorn.workers.UvicornWorker` run from `back-end/`.
- **Frontend**: Render static site (or similar) built from `front-end/` with `REACT_APP_API_BASE` set. `_redirects` gives SPA fallback.
- **Database**: MongoDB Atlas.
- There's no `render.yaml`, Dockerfile, Procfile, CI workflow or pinned Python version. Deployment config lives only in the Render dashboard, so it can't be reviewed or reproduced.

## Environment variables (complete list from the code)

| Variable | Required | Used in | Notes |
|---|---|---|---|
| `BACKEND_PUBLIC_URL` | **yes** (app won't start) | main, auth | OAuth callback = `{this}/auth/callback/google` |
| `FRONTEND_ORIGIN` | **yes** (app won't start) | main (CORS), auth redirect, invite links | Exactly one origin, no trailing slash |
| `MONGO_URI` | yes | db | |
| `MONGO_DB_NAME` | no | db | default `kodingbolte_db` |
| `SECRET_KEY` | **must set** | JWT + session cookie | Insecure default if unset |
| `GOOGLE_CLIENT_ID`, `GOOGLE_CLIENT_SECRET` | yes | auth | Google Cloud OAuth client; add the callback URL as an authorised redirect |
| `GOOGLE_AI_API_KEY` | yes (today) | llm_client | Gemini; replaced by `ANTHROPIC_API_KEY` after migration |
| `GOOGLE_AI_MODEL` | no | llm_client | default `gemini-2.0-flash` |
| `REQUEST_TIMEOUT_SECONDS` | no | llm_client | default 30 |
| `SCRAPEDO_TOKEN` | yes for discovery | web_extractor, lead_discovery | |
| `HUNTER_API_KEY` | no | contact_enricher | |
| `POSTMARK_TOKEN`, `POSTMARK_BROADCAST`, `INBOUND_DOMAIN` | yes for sending | postmark_client | Read at import; restart after changing |
| `POSTMARK_FROM_EMAIL` | no | orgs (invites) | default `support@connecttr.com` |
| `API_SECRET` | **must set** | pipeline | default `change_me_in_prod` |
| `EXPERIMENT_MODE` | no | email_hub | `production` / `research` |
| `LEARNING_MODE`, `LEARNING_RATE`, `LEARN_MIN_EVENTS` | no | learning | |
| `RENDER` | set by Render | main | turns on HSTS |
| `EMAILHUB_URL`, `PERPLEXITY_API_KEY` | dead | old scripts, `apiKey.env.example` | Remove |
| `REACT_APP_API_BASE` | yes (frontend build) | config.js | Falls back to the production URL, so a local frontend talks to prod by default |

`apiKey.env.example` lists only three of these, and two are dead. The roadmap replaces it with a full `back-end/.env.example`.

## External accounts needed

Google Cloud (OAuth client), MongoDB Atlas, an LLM provider (→ Anthropic), Scrape.do (optional after the revamp), Hunter.io (optional), Postmark (or a replacement) with a verified sending domain and an inbound domain whose MX points at Postmark, Render.

## Running locally today (and why it's painful)

```powershell
cd back-end
python -m venv .venv
.venv\Scripts\pip install -r requirements.txt
# create back-end\.env with at least:
#   BACKEND_PUBLIC_URL=http://localhost:8000
#   FRONTEND_ORIGIN=http://localhost:3000
#   MONGO_URI=...  SECRET_KEY=...  GOOGLE_CLIENT_ID=...  GOOGLE_CLIENT_SECRET=...  GOOGLE_AI_API_KEY=...
.venv\Scripts\uvicorn app.main:app --reload --port 8000
```

```powershell
cd front-end
npm ci
$env:REACT_APP_API_BASE="http://localhost:8000"; npm start
```

What breaks locally:
1. **Google login over plain http depends on the browser.** `SessionMiddleware(https_only=True)` marks the OAuth-state cookie `Secure`, and the auth cookies are `secure=True; samesite=none`. Chrome treats `localhost` as secure and keeps them. Browsers that don't will drop the state cookie, and the callback fails with a state mismatch (**D3**). Make these flags depend on an `ENV=dev|prod` setting.
2. **You can't get in as a new user.** You need to insert a user (with `org_id`) or a pending invite for your email into MongoDB first (**F2**).
3. There's no seed data, no Docker Compose for MongoDB, and no mock mode for the LLM or the scraper.

## Production auth across two domains

The frontend and API are on different sites (static host vs `connecttr.onrender.com`). Auth relies on cookies set by the API and sent with `fetch(..., credentials: "include")`, i.e. **third-party cookies** with `SameSite=None`. Safari blocks these by default, and other browsers increasingly restrict them. That shows up as "login succeeds, then immediately logged out". Fixes, best first:
1. Serve both under one site: `app.connecttr.com` (frontend) and `api.connecttr.com` (API) are same-site, so `SameSite=Lax` cookies work. Or proxy `/api/*` from the static host to the backend.
2. Or have FastAPI serve the built SPA itself (one origin).

## Render free-tier notes
Free web services sleep when idle, and the first request afterwards takes a while. Long discovery streams in one request are risky behind the proxy. The roadmap moves discovery to background jobs. Keep `--workers` small. The app holds no in-process state except the rate-limiter memory, which isn't shared between workers.

## Target deployment (roadmap Phase 0/5)
- `render.yaml` blueprint: one web service (backend, pinned Python), one static site, env var groups, health check `/health`.
- `docker-compose.yml` for local: MongoDB + backend + frontend.
- GitHub Actions: backend `pytest` + `ruff`, frontend build + tests on every PR.
- Custom domain with `app.` / `api.` subdomains.
