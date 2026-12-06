# 6. Scraping and lead discovery

This is the part that decides whether Connecttr is useful. It's also the most fragile part, and the part with the most legal exposure.

## Pipeline since Phase 2

Discovery is a background job (`services/discovery_jobs.py`), not a streaming request:

1. `search_web()` runs each brief query (`SEARCH_PROVIDER`: Google results from Serper.dev when `SERPER_API_KEY` is set, falling back to scraping Google through Scrape.do; see [12-search-providers.md](12-search-providers.md)). Results are de-duplicated by URL and saved to `lead_candidates` straight away.
2. `lead_judge.judge_candidates()` sends them to the model in batches of 10. It decides `relevant`, intent score, person/role/company/domain and a supporting quote; quotes that aren't in the result text are dropped.
3. Only relevant results with a score of at least 50 (top 40) go to email enrichment (step E below).
4. The user reviews the saved candidates and imports the ones they pick into `leads`.

Steps W → X and the enrichment chain below are unchanged; the substring score (S) is now only a fallback when the judge gives no verdict.

## Pipeline before Phase 2

```mermaid
flowchart TD
    W[Client website URL] --> J{Jina Reader<br/>r.jina.ai/URL}
    J -- ">300 chars" --> T[markdown text]
    J -- fail --> D{direct requests.get}
    D -- "not a JS shell<br/>and ≥600 chars" --> T
    D -- "JS shell / thin" --> SD[Scrape.do render=true] --> T
    T --> B[LLM brief:<br/>5 Google queries]
    B --> Q[for each query]
    Q --> G["Scrape.do → google.com/search?q=…&num=20<br/>parse div.tF2Cxc / div.g / … cards"]
    G --> X["exclude: own domain, job URLs/text,<br/>excluded domains/terms"]
    X --> S["score: +0.35 social host,<br/>+0.15 per signal/service substring hit (max 0.65)"]
    S --> P["parse LinkedIn title:<br/>'Name • Role at Company | LinkedIn'"]
    P --> E[enrich up to 50]
    E --> H[Hunter.io email-finder]
    E --> PF[scrape portfolio URL + contact pages]
    E --> SRC[scrape source URL unless social]
    E --> GU["guess first.last@company"]
```

## What each step really does

**Website extraction** (`web_extractor.py`) is reasonable. Jina Reader gives clean markdown for most sites, including JS-heavy ones. Two problems: on total failure it returns the string `"Extraction Error: …"` as the page text, and `/analyze` passes that to the LLM as if it were the website. And `analyze` never looks at the extraction metadata, so a blocked page just produces a low-quality brief.

**Search** (`lead_discovery._google_results`): every query is one Scrape.do request with JS rendering (each one is a paid credit and takes up to 40 s). The HTML is parsed with Google's internal CSS class names, which change without notice. When they change, discovery quietly returns zero leads (there's a warning in the logs, nothing in the UI). Scraping Google results breaks Google's terms of service. The queries the LLM writes are mostly `site:linkedin.com …` searches, so most hits are LinkedIn posts and profiles.

**Scoring** is substring matching of whole signal phrases ("Companies announcing digital transformation…") against a 2-line snippet. Long LLM-written signals almost never match word for word, so most leads score either 35 (LinkedIn) or 0.

**Name/role/company parsing** handles the common LinkedIn title shapes and works (confirmed: `"Jane Smith - Head of Marketing - Acme Corp | LinkedIn"` → name, role, company). For non-LinkedIn hits, the "name" is the page title ("36 Best Photo Studios for Rent in New York, NY" is a real example in the old data).

**Enrichment** (`contact_enricher.py`):
- `lead["company"]` holds a company *name* ("Acme Corp") or a bare domain (non-social hits). The enricher treats it as a domain for Hunter and for guessing. With names it fails (`"." not in domain`), so for LinkedIn leads, Hunter and guessing almost never run (**B8**).
- Social URLs are skipped for scraping, and LinkedIn leads rarely have a portfolio URL in the snippet. So most LinkedIn leads end as "Needs Email".
- `_has_mx_record` does an A-record lookup, not an MX lookup.
- Guessed addresses go out as real recipients. Guessing at scale drives bounce rates up, which gets sending domains blocked.

**Volume and speed**: 5 queries × ≤12 results, deduplicated, ~30–60 candidates; up to 50 enriched serially with 12 s timeouts on each page fetch. One "Find Leads" can take several minutes in one HTTP request. On a free Render instance that risks proxy timeouts, and if the connection drops everything is lost because nothing is persisted.

## Legal and deliverability

These matter more than any code bug. Get advice before sending at volume.

- **Scraping**: Google's and LinkedIn's terms forbid automated scraping. Going through a proxy doesn't change that. Prefer sources with an API and terms that allow this use.
- **Personal data**: leads are named people with emails and post text. In the EU/UK (GDPR) and California (CCPA/CPRA) that needs a lawful basis, a privacy notice, opt-out handling and a retention limit. The public repo currently contains ~180 scraped addresses in `back-end/data/` (**S6**).
- **Cold email law**: the US CAN-SPAM Act requires a working unsubscribe and a physical postal address in commercial email. Sent emails have neither. The inbound classifier detects "unsubscribe" but nothing sets `do_not_contact` from it.
- **Email provider**: Postmark is built for transactional mail and its policies restrict unsolicited/cold email. Check their current terms. Cold outreach usually goes from the user's own mailbox (Google Workspace or Microsoft 365 via OAuth) or a provider that allows it, on a separate warmed-up domain, with daily limits per mailbox.

## Recommended replacement

| Concern | Today | Proposed |
|---|---|---|
| Finding intent signals | Scrape Google HTML via Scrape.do | **Claude's server-side web search tool** (`web_search_20260209`) inside the brief/discovery call: Claude runs the searches, reads results and returns structured leads with source URLs. No HTML parsing, no proxy. Or a licensed SERP API (Brave Search API, Serper, Google Programmable Search). Keep Scrape.do only as an optional fallback. |
| Judging relevance | Substring score | Let Claude score each candidate against the brief, with a short reason and a cited snippet (structured output). That's what the dead `classify_intent` was for. |
| Company domain | Guessed from snippet text | Ask Claude to resolve company → domain with web search, or use an enrichment API |
| Email finding | Scrape + guess | Licensed enrichment API (Hunter, Apollo, People Data Labs, etc.) with verification. Mark guessed addresses and **never send to them without verifying first** |
| Long-running work | One streaming HTTP request | Background job (a `jobs` collection + worker, or FastAPI background task to start) that saves leads as it goes. The UI polls or streams job progress and can reconnect. |
| Sources | Mostly LinkedIn via Google | Sources that fit the client's buyers and allow access: Reddit API, company news, job boards via their APIs (hiring = buying signal), public directories |
