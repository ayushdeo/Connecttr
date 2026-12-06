# 12. Search providers: Scrape.do vs search APIs

Decision 3 in [10-revamp-roadmap.md](10-revamp-roadmap.md) asks where discovery gets its search results. This page compares the options so the choice can be made on numbers. Prices were checked on 2026-12-06 from vendor pages and price trackers (sources at the end); confirm on the vendor's page before paying.

## What one discovery run needs

The brief asks the AI for 5 search queries (`company_analyzer.py`), and `discover_from_brief` runs each one once. Since September 2025 Google returns 10 results per page whatever `num=` says, so a run is **5 searches, about 50 results**. Getting 100 results would take 10 searches (two pages per query).

The queries use Google operators (`site:linkedin.com`, `inurl:posts`, quoted phrases). That matters: the search index decides whether LinkedIn posts saying "we need a photographer" show up at all.

## How search works today

`_google_results` asks Scrape.do to load `google.com/search?...&render=true` in a headless browser and then parses the HTML with five CSS selectors in turn. Problems with that:

- **Fragile parsing.** Google changes its class names (`tF2Cxc`, `VwiC3b`, ...) without notice; when they change, discovery silently returns zero results.
- **Slow.** A rendered page takes several seconds; the timeout is 40s per query.
- **Blocking.** Google often blocks datacenter IPs. The fix on Scrape.do is `super=true` (residential), which costs 10–25 credits instead of 5.
- **`num=20` does nothing** since Google dropped the parameter; each query gets 10 results.

## Options

| Option | Index | Output | Price per 1,000 searches | Free allowance | Cost per run (5 searches) |
|---|---|---|---|---|---|
| **Scrape.do, as today** (render) | Google | HTML we parse | ~$0.58 (5 credits; Hobby $29 = 250k credits) | 1,000 credits/mo = 200 searches | ~$0.003, ~$0.015 if residential is needed |
| **Scrape.do Google Search API** | Google | JSON | ~$1.16 (10 credits) | same 1,000 credits = 100 searches | ~$0.006 |
| **Serper.dev** | Google | JSON | $1.00 ($50 pack), down to $0.30 at volume | 2,500 searches once, no card | **$0.005** |
| **Brave Search API** | Brave's own | JSON | $5.00 | $5 credit/mo = 1,000 searches | $0.025 |
| **Exa** | Exa's own (neural) | JSON + page text | $4–7 | about $10/mo credit (reports differ) | $0.02–0.035 |
| **Tavily** | mixed | JSON + summaries | $8 pay-as-you-go, ~$5 on plans | 1,000 credits/mo | $0.04 |
| **SerpApi** | Google | JSON | $25 at the $25/mo tier | 250/mo | $0.125 |
| Google Custom Search API | Google | JSON | n/a | closed to new customers, shuts down 2027-01-01 | not an option |
| Bing Search API | Bing | JSON | n/a | retired 2025-08-11 | not an option |

Notes:
- Scrape.do is a monthly subscription (Hobby $29/mo) and only charges for successful requests. Serper is prepaid packs whose credits expire after 6 months.
- Serper charges 2 credits for a call asking for more than 10 results.
- Brave asks for a card even for the free credit and has no spending cap by default.

## What it costs per month

| Runs per month | Scrape.do (today) | Serper | Brave | Exa | Tavily | SerpApi |
|---|---|---|---|---|---|---|
| 40 (free-tier testing) | free | free | free | free | free | free |
| 200 | $29 plan (5k of 250k credits used) | free (1,000 of the 2,500) | free | free–$7 | free | $25 plan |
| 1,000 | $29 plan | $5 ($50 pack lasts 10k searches) | ~$20 after credit | $20–35 | ~$32 after credit | $75 plan |

**Search is the cheap part of a run.** One run judges ~50 results with the LLM and looks up emails for the relevant ones; with an email-finder provider the lookups will cost far more than 5 searches. So the choice should be made on reliability and result quality, not on fractions of a cent.

## Benefits and costs, by option

**Stay on Scrape.do (scraping Google HTML)**
- For: works today, Google's index, one vendor for search and the website fallback in `web_extractor.py`.
- Against: breaks when Google changes its HTML, slow, may need residential credits, $29/mo once past the free 200 searches.

**Scrape.do's own Google Search API**
- For: same vendor and token, JSON instead of HTML parsing, Scrape.do keeps it working.
- Against: 2x the credits of today's call, smaller free allowance (100 searches/mo).

**Serper.dev**
- For: Google's index (so the `site:linkedin.com` queries keep working), JSON, ~1–2s per call, cheapest paid price, 2,500 free searches (≈500 runs) with no card, no subscription.
- Against: a second vendor; credits expire after 6 months; it is a scraper too, so it depends on Google tolerating it (a risk every Google-based option except the closed official API carries).

**Brave**
- For: its own index and an official API, so it can't be cut off by Google; $5/mo free credit renews.
- Against: 5x Serper's price; smaller index; weaker coverage of LinkedIn posts and of Google-style operators, which is where the buying signals are.

**Exa / Tavily**
- For: built for AI agents; Exa's neural search may find "we're looking for X" posts from a description rather than keywords, and both can return page text.
- Against: 4–8x Serper's price; their own indexes, untested on LinkedIn posts; the brief would need different queries (natural language instead of operators).

**SerpApi**
- For: the most established Google SERP API.
- Against: by far the most expensive at our volume (monthly plans, no pay-as-you-go).

## Recommendation

**Status (2026-12-06):** step 1 is done. `SEARCH_PROVIDER=serper` is in `search_web()` and is used by default when `SERPER_API_KEY` is set; a failed Serper call falls back to Scrape.do if `SCRAPEDO_TOKEN` is set.

1. **Switch search to Serper**, as `SEARCH_PROVIDER=serper`. It keeps Google's index and the existing queries, removes the HTML parsing, and costs about half a cent per run with 500 free runs to start. It sits behind the existing `search_web` function.
2. **Keep Scrape.do on the free plan** for the website fallback in `web_extractor.py`, which only runs when a plain fetch fails. Keep `SEARCH_PROVIDER=scrapedo` available as a backup.
3. **Add Brave as a second provider later** if Serper ever gets blocked, or try Exa if Google keywords turn out to miss buyers. Decide with data: run the same campaign's queries through each and let the existing AI judge count how many results are real buyers per dollar.

None of these have been tested against a live campaign yet; the quality claims above come from how each index works, not from our own results.

## Sources

- Scrape.do: [request costs](https://scrape.do/documentation/request-costs/), [Google Search API](https://scrape.do/documentation/google-scraper-api/search/), [product page with plans](https://scrape.do/products/ready-api/google-search-scraper/)
- Serper: [pricing summary](https://websearchapi.space/blog/serper-pricing), [ColdIQ](https://coldiq.com/blog/serper-pricing)
- Brave: [pricing summary](https://websearchapi.space/blog/brave-search-api-pricing), [free tier changes](https://agentdeals.dev/vendor/brave-search-api)
- Exa / Tavily: [Open Benchmarks](https://openbenchmarks.com/web-search/exa-vs-tavily), [devshot](https://devshot.co/blog/tavily-vs-exa)
- SerpApi: [official pricing](https://serpapi.com/pricing)
- Google Custom Search shutdown: [Google for Developers](https://developers.google.com/custom-search/v1/overview)
- Bing Search API retirement: [Microsoft lifecycle notice](https://learn.microsoft.com/en-us/lifecycle/announcements/bing-search-api-retirement)
- Google `num=100` removal: [Search Engine Journal](https://www.searchenginejournal.com/google-modifies-search-results-parameter-affecting-seo-tools/556080/), [DataForSEO](https://dataforseo.com/update/google-organic-serp-api-critical-updates-depth)
