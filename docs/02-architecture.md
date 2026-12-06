# 2. Architecture

## System context

```mermaid
flowchart TB
    subgraph Browser
        SPA["React 19 SPA (CRA)<br/>front-end/"]
    end
    subgraph Render
        API["FastAPI app<br/>back-end/app/main.py<br/>Gunicorn + UvicornWorker"]
        STATIC["Static site<br/>front-end/build"]
    end
    DB[(MongoDB Atlas<br/>db: kodingbolte_db)]
    G[Google OAuth]
    LLM["Google Gemini<br/>(OpenAI-compatible endpoint)"]
    SD["Scrape.do<br/>Google SERP + JS render"]
    J["Jina Reader<br/>r.jina.ai"]
    H["Hunter.io (optional)"]
    PM["Postmark<br/>send + webhooks"]

    STATIC --> SPA
    SPA -- "fetch, credentials: include<br/>cookies: access_token, refresh_token" --> API
    API --> DB
    API -- OAuth redirect/callback --> G
    API --> LLM
    API --> SD
    API --> J
    API --> H
    API -- send --> PM
    PM -- "inbound + event webhooks<br/>(unauthenticated)" --> API
```

Two deployables: a static React build and one FastAPI process. Everything synchronous runs inside request handlers. There's no worker, queue or scheduler, so nothing in the app runs on a timer (this is why the learning loop never fires).

## Backend layering

```
app/main.py            app factory: logging, env check, middleware, routers
app/api/*              HTTP routers (thin-ish; some hold business logic)
app/services/*         LLM, scraping, enrichment, email, scoring, learning
app/ml/predict.py      hand-set logistic "conversion probability"
app/models/*           Pydantic models (used for users, orgs, invites only)
app/core/*             auth deps, JWT, rate limiter, learning config, metrics
app/db.py              one global MongoClient + collection getters
app/scripts/*          indexes, migration, simulation (run by hand)
```

All handlers are sync `def` except the intent analytics ones (`async def` that call blocking PyMongo, which blocks the event loop). FastAPI runs the sync handlers in its threadpool.

## Flow 1: sign in

```mermaid
sequenceDiagram
    participant U as Browser
    participant F as SPA
    participant B as API
    participant G as Google
    participant M as MongoDB
    U->>F: /login, click "Continue with Google"
    F->>B: window.location = /auth/login/google
    B->>G: redirect (state kept in Starlette session cookie)
    G->>B: /auth/callback/google?code=…
    B->>G: exchange code → userinfo
    B->>M: find user by email
    alt existing user
        B->>M: update; create org + role=owner if missing
    else new user
        B->>M: look up pending org_invite for that email
        alt no invite
            B-->>U: 403 JSON "invite-only" (raw JSON page on the API domain)
        else invite
            B->>M: create user (role from invite), mark invite accepted
        end
    end
    B->>M: insert session (sha256 of refresh token)
    B-->>U: 302 FRONTEND_ORIGIN/email-hub + cookies<br/>access_token (30 min), refresh_token (30 d), SameSite=None; Secure
    F->>B: GET /auth/me (cookie)
    B-->>F: {user}
```

Things to note: the very first user can only get in if a user or invite row already exists in MongoDB. The frontend never calls `/auth/refresh`, so sessions die after 30 minutes. Cookies are cross-site (`SameSite=None`), so they depend on third-party cookies being allowed (see [07-deployment-and-config.md](07-deployment-and-config.md)).

## Flow 2: create a campaign and discover leads

```mermaid
sequenceDiagram
    participant F as CampaignManager.jsx
    participant B as API
    participant X as web_extractor
    participant L as LLM
    participant S as Scrape.do / Google
    participant E as contact_enricher
    participant M as MongoDB
    F->>B: POST /campaigns/analyze {website}
    B->>X: extract_main_text(url) (Jina → direct → Scrape.do)
    B->>L: analyze_company_brief(text) → JSON brief
    B-->>F: {brief, fallback_needed}
    Note over F: user edits name + search queries
    F->>B: POST /campaigns {name, website, brief}
    B->>M: insert campaign (id = 12-hex uuid)
    F->>B: POST /campaigns/{id}/discover
    B-->>F: progress 5%, 15%
    B->>S: one Google search per query (threadpool)
    B-->>F: progress 70%
    B->>E: enrich up to 50 leads (Hunter → scrape → guess)
    B-->>F: {"type":"final", leads, summary}
    Note over F: review modal: verified / guessed / no email
    F->>B: POST /campaigns/{id}/confirm {selected leads}
    B->>M: upsert leads (+org_id, status, sequence flags)
```

Discovery doesn't save anything. Leads exist only in the browser until the user confirms. If the stream breaks, the work is lost.

## Flow 3: outreach and replies

```mermaid
sequenceDiagram
    participant F as EmailHub.jsx
    participant B as API
    participant L as LLM
    participant P as Postmark
    participant M as MongoDB
    F->>B: POST /emailhub/templates {lead_id, campaign_id}
    B->>L: 3 drafts (A/B/C) biased by "winning patterns"
    B-->>F: {A,B,C}
    F->>B: POST /emailhub/send {campaign_id:"default", to_email, draft, choice:"manual"}
    B->>B: health check, 50/day cap, blacklist check
    B->>P: send, Reply-To r+{campaign}.{lead}@INBOUND_DOMAIN
    B->>M: emails.insert(outbound), lead.status=Sent, template_performance.sent++
    P->>B: POST /emailhub/webhooks/postmark/events (Open/Click/Bounce/Spam)
    B->>M: push event, update lead status, bounce stats
    P->>B: POST /emailhub/webhooks/postmark/inbound (reply)
    B->>L: classify_reply → meeting / positive / objection / …
    B->>M: emails.insert(inbound), lead.status=Responded, sequence stopped
```

The loop stops there. Nothing reads `classification.category == "meeting"`, and there's no scheduling step.

## Flow 4: scoring and learning (as designed, mostly not connected)

```mermaid
flowchart LR
    P["POST /pipeline/classify<br/>X-API-KEY"] --> I[run_intent_pipeline]
    I --> R[rule score<br/>signal substring hits × recency × persona]
    I --> C[classify_intent LLM<br/>only when 40 ≤ rule ≤ 85]
    I --> W[(model_registry<br/>W_RULE/W_LLM/W_ENG)]
    R & C & W --> S[final_score, intent_label,<br/>predicted_conversion_probability]
    EW["POST /intent/webhooks/engagement<br/>(crashes: update_q)"] -.-> TP[(template_performance)]
    EW -.-> SW[(signal_weights)]
    T[run_reinforcement_tuner<br/>never called] -.-> W
    PR[run_promotion_check<br/>never called] -.-> TP
    H[check_campaign_health<br/>called on every send] --> CP[(campaigns.status=paused)]
```

Dotted lines are code paths that exist but never run in production.
