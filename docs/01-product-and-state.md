# 1. Product and current state

## The idea

Connecttr is an intent engine for B2B outbound. A business gives it its website. It figures out who buys from that business, finds people on the open web who are showing signs they need it right now, gets their contact details, writes personalised emails, sends them, reads the replies, and ends with a booked meeting. Tagline in the app: *From Intent to Inbox.*

The intended loop has six stages:

```mermaid
flowchart LR
    A[1. Understand the client<br/>website → brief / ICP] --> B[2. Find intent signals<br/>posts, profiles, pages]
    B --> C[3. Enrich contacts<br/>name, role, company, email]
    C --> D[4. Score intent<br/>rules + LLM + engagement]
    D --> E[5. Outreach<br/>AI drafts, send, track]
    E --> F[6. Reply → meeting<br/>classify, follow up, book]
    F -. learning .-> D
```

## What exists today, stage by stage

| Stage | Status | Reality |
|---|---|---|
| 1. Brief from website | **Works, if the LLM key works** | Jina → direct fetch → Scrape.do waterfall pulls the page. One LLM call turns it into a JSON brief (services, ICP, signals, 5 Google queries, exclusions, angles, quality score). Validation rejects thin briefs. A free-text fallback exists. |
| 2. Find signals | **Works but fragile** | Runs each brief query as a Google search through Scrape.do and parses Google's HTML with hard-coded CSS classes. Results are filtered and given a keyword score. It depends on a paid scraping proxy, on Google's markup not changing, and on Google's tolerance for scraping. |
| 3. Enrich | **Partly works** | Hunter.io lookup (only if `HUNTER_API_KEY` is set), scraping portfolio and source pages for emails, then guessing `first.last@domain`. A bug passes the company *name* where a *domain* is expected, so Hunter and guessing rarely fire. LinkedIn results (most of them) almost never get an email. |
| 4. Score intent | **Built, never run** | `intent_service.run_intent_pipeline` (rule + LLM + engagement composite, conversion probability) exists but is reachable only through `/pipeline/classify` with an API key. No UI calls it. Running it scans every org's leads and can overwrite lead names with "Unknown". The score shown in the UI is the discovery keyword score. |
| 5. Outreach | **Works for manual one-off emails** | Email Hub generates three AI drafts (A/B/C) for a lead and sends one through Postmark. Sends are always filed under campaign `"default"`, so per-campaign tracking and the A/B logic never get real data. Sender addresses are hard-coded. No unsubscribe link or postal address. |
| 6. Reply → meeting | **Half built, no meeting step** | Postmark inbound webhook stores replies, stops the sequence and asks the LLM to classify the reply (`meeting`, `positive`, `objection`, …). Nothing acts on the classification. There's no calendar link, no scheduling, no follow-up sequence. **"Schedule a meeting" does not exist anywhere in the code.** |
| Learning loop | **Code exists, not connected** | Weight tuner, Thompson sampling, template promotion, campaign health, send-time suggestions. Nothing calls the tuner or the promotion check. The engagement webhook that would feed them crashes on every call. The analytics dashboard shows hard-coded numbers. |
| Multi-tenant SaaS | **Unsafe** | Orgs, roles and invites exist, but several endpoints don't filter by `org_id`, so one org can read another's leads. New users can't sign up without an invite that someone has to insert into MongoDB by hand. |

## Honest summary

About 40% of the pipeline works end to end: website → brief → Google discovery → partial enrichment → review → import → manual AI-drafted email → reply capture. Scoring, learning and analytics are scaffolding. They look finished in the UI and the README, but they're either not wired up or crash. Meeting booking, the end goal, hasn't been started.

The good news: the shape is right, the UI flows for stages 1–5 exist, and the hardest part (making the LLM calls work) goes away once Claude is in place. Most of the bugs are small: missing imports, missing `org_id` filters, one undefined variable.

## What the README claims that isn't true today

| Claim | Reality |
|---|---|
| "LLM: Perplexity Sonar" | Every call now goes to Google Gemini (`llm_client.py`). Perplexity is gone; only the file names remain. |
| "Every query is scoped by `org_id`" | `/emailhub/leads`, `/emailhub/templates`, `/emailhub/send`, `/emailhub/threads`, `/emailhub/classify-reply`, `run_intent_pipeline` and `check_campaign_health` are not scoped. |
| "Weights auto-tune per org" | `run_reinforcement_tuner` is never called, `LEARNING_MODE` defaults to off, and the tuner crashes when the error is small. |
| "Open/click/reply webhooks recompute scores in real time" | The Postmark events webhook updates status only. The score-recompute webhook (`/intent/webhooks/engagement`) crashes with `NameError` every time. |
| "Thompson Sampling learns per campaign" | Only in `EXPERIMENT_MODE=research`, and the UI sends `choice: "manual"`, never `"Auto"`, so variant selection never runs. |
| "Destructive actions are written to audit_logs" | The member/invite endpoints crash on the audit write (`get_audit_collection` isn't imported in `orgs.py`). |
| "Streaming over SSE" | It's newline-delimited JSON over a `text/event-stream` response, not SSE framing. Fine, but the frontend parser can drop the final message (see the audit). |
