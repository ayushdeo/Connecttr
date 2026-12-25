# Connecttr documentation

This folder documents Connecttr as the code stands on 2026-12-05 (commit `4680296`). Everything here comes from reading every source file and running the backend against an in-memory database. Where the README or older docs say something the code doesn't do, these pages follow the code.

## Read in this order

| # | Page | What it answers |
|---|---|---|
| 1 | [Product and current state](01-product-and-state.md) | What Connecttr is meant to do, what it does today, and how far apart those are |
| 2 | [Architecture](02-architecture.md) | System diagram, request flows, how the pieces talk |
| 3 | [Backend modules](03-backend-modules.md) | Every Python file: what it does, who calls it, what's broken |
| 4 | [Frontend](04-frontend.md) | Every screen and component, routing, auth flow |
| 5 | [Data model](05-data-model.md) | MongoDB collections, fields, lifecycles, and where they disagree |
| 6 | [Scraping and lead discovery](06-scraping-and-discovery.md) | How leads are found and enriched, why it's fragile, what to replace it with |
| 7 | [Deployment and configuration](07-deployment-and-config.md) | Every environment variable, local dev, Render, cookies, external accounts |
| 8 | [LLM layer and the move to Claude](08-llm-and-claude.md) | Every LLM call, and the plan to run them on the Claude API |
| 9 | [Issues audit](09-issues-audit.md) | Every bug and risk found, ranked, with file:line and how it was confirmed |
| 10 | [Revamp roadmap](10-revamp-roadmap.md) | The 0 → 100 plan, phase by phase |
| 11 | [Cheap LLM providers](11-llm-providers.md) | Which provider to plug in, what it costs per campaign, how to switch |
| 12 | [Search providers](12-search-providers.md) | Serper vs Scrape.do: cost and quality |
| 13 | [AWS deployment](13-aws-deployment.md) | Lightsail now, Fargate later: setup steps and costs |
| 14 | [Launch readiness](14-launch-readiness.md) | Data map, outreach law by country, security and accessibility gaps, decisions needed |
| 15 | [Security audit](15-security-audit.md) | What was found and fixed in December 2026, and what is still open |

## Older material

`archive/` holds the previous overview (written when the LLM was Perplexity) and the Phase 1 plan and tracker. They're kept for history. Don't treat them as current: the LLM provider, several file references and the "25 of 25 complete" status are out of date.

`assets/architecture.svg` and `assets/banner.svg` (used by the top-level README) still say "Perplexity". The diagrams in [02-architecture.md](02-architecture.md) are Mermaid, so they render on GitHub and are easy to keep current. Regenerate the SVG once the revamp settles.

## How this audit was done

- Read every file under `back-end/app`, the legacy scripts, the tests and every file under `front-end/src`.
- Installed the backend into `back-end/.venv` (gitignored) and ran `pytest`: 4 passed. Those tests only check constants and a mock, so passing says little.
- Ran a smoke script against `mongomock` with two fake organizations. It confirmed the cross-tenant data leak and five endpoints that crash with HTTP 500 (details in [09-issues-audit.md](09-issues-audit.md)).
- Ran `npm ci` and `react-scripts build` on the frontend: it builds, with 5 lint warnings.
- Made no network calls to Google, Scrape.do, Jina, Gemini or Postmark. Scraping behaviour is documented from the code, not from live runs.
