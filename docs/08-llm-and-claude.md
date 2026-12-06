# 8. LLM layer and the move to Claude

> **Update (Phase 2):** the structured-output design below is built, provider-agnostic, in `app/services/llm/` (`schemas.py`, `structured.run_task`). It uses JSON mode plus Pydantic validation and one repair retry rather than Claude's native structured outputs. Tasks: `brief`, `discover` (lead judge), `draft`, `reply`, `intent`. Measure a model with `python -m evals.run` before switching to it.
>
> **Update (Phase 0):** `llm_client.call_llm` is now provider-agnostic (Gemini, DeepSeek, OpenRouter, Groq, OpenAI or any OpenAI-compatible URL), chosen with `LLM_PROVIDER`. Costs and setup: [11-llm-providers.md](11-llm-providers.md). The Claude design below is still an option for Phase 2 (Haiku 5.5 is in the same price band as the cheap models), and the structured-output, schema-per-task idea applies whichever provider you choose.

## Every LLM call today

All of them go through `app/services/llm_client.call_llm(system, user, max_tokens, temperature)`, which posts to Gemini's OpenAI-compatible endpoint and returns text. Callers then regex out the first `{…}` with `extract_json`.

| Caller | Purpose | Max tokens | Output | When it runs |
|---|---|---|---|---|
| `company_analyzer.analyze_company_brief` | Website text → campaign brief | 1500 | JSON (8 keys) | `/campaigns/analyze` |
| `perplexity_client.classify_intent` | Snippet → intent score 0–100 + type + reason | 200 | JSON | Intent pipeline (never runs in the UI) |
| `perplexity_writer.generate_email_templates` | Lead + brief → 3 email variants | 800 | JSON | `/emailhub/templates` |
| `reply_classifier.classify_reply` | Original + reply → category | 300 | JSON | Inbound webhook, `/classify-reply` |

That's four prompts, all single-shot, all expecting JSON. Swapping the provider means changing **one file** and the four prompt call sites. Everything else stays.

## Target design on the Claude API

Use the official `anthropic` Python SDK (no OpenAI-compatible shim). Replace `call_llm` + `extract_json` with **structured outputs**: give a schema per task and get validated JSON back, so the regex extraction and the empty-dict fallbacks go away.

```
app/services/llm/
  client.py        # one Anthropic() client, model + effort per task from settings
  schemas.py       # Pydantic models: Brief, IntentVerdict, EmailDrafts, ReplyClass, DiscoveredLead
  tasks.py         # analyze_brief(), score_intent(), draft_emails(), classify_reply(), discover_leads()
```

```python
# sketch, not final code
import anthropic
from app.services.llm.schemas import Brief

client = anthropic.Anthropic()  # ANTHROPIC_API_KEY on Render; `ant auth login` locally

def analyze_brief(website_text: str, website: str | None) -> Brief:
    resp = client.messages.parse(
        model=settings.LLM_MODEL,            # default "claude-opus-5-5"
        max_tokens=16000,
        output_config={"effort": "medium"},
        system=BRIEF_SYSTEM_PROMPT,          # stable → cacheable
        messages=[{"role": "user", "content": f"Website: {website}\n\n{website_text}"}],
        output_format=Brief,
    )
    return resp.parsed_output
```

The exact `parse()` signature will be checked against the SDK docs when this is built. The point is: schema in, typed object out.

### Model and cost choices (your call)

| Model | ID | Input / output per 1M tokens |
|---|---|---|
| Claude Opus 5.5 (default) | `claude-opus-5-5` | $4 / $20 |
| Claude Sonnet 5.5 | `claude-sonnet-5-5` | $2 / $10 |
| Claude Haiku 5.5 | `claude-haiku-5-5` | $0.10 / $0.50 |

Plan: start with **Opus 5.5 everywhere**, with the model name configurable per task (`LLM_MODEL_BRIEF`, `LLM_MODEL_INTENT`, …). Once there's an eval set (a few dozen real websites, snippets and replies with expected answers), try Haiku 5.5 or lower effort on the high-volume calls (intent scoring, reply classification) and keep it only where quality holds. Rough sense of scale: a brief call is ~3–4k input tokens, intent and reply calls well under 1k, so per-lead LLM cost is small next to scraping and enrichment.

### API details that differ from the Gemini code
- **No `temperature`.** Current models reject sampling parameters, and the newest API version rejects them on every model. Drop the argument.
- **Thinking is adaptive and always on** for Opus 5.5. Control depth with `output_config.effort` (`low` for classification, `medium` for briefs and drafts).
- **No assistant prefill.** Use structured outputs for JSON.
- **Refusals**: check `stop_reason == "refusal"` before reading content. Opt into server-side fallbacks (`fallbacks: "default"` with the beta header) on Opus 5.5 calls.
- **Prompt caching**: keep each system prompt byte-stable and put the per-request data (website text, lead) in the user message. Static prompts may be shorter than the minimum cacheable size; check `usage.cache_read_input_tokens` before counting on savings.
- **Errors**: catch `anthropic.RateLimitError`, `APIStatusError`, `APIConnectionError` separately. The SDK already retries twice, so drop the tenacity wrapper.
- **Credentials**: on your machine, `ant auth login` (browser sign-in to a Claude Console account, no key to copy) and the SDK picks it up. Or set `ANTHROPIC_API_KEY`. On Render, set `ANTHROPIC_API_KEY` in the dashboard. A Claude.ai subscription doesn't include API credit; the API is billed through the Console.

## New capabilities this unlocks

| Capability | Use in Connecttr |
|---|---|
| **Web search tool** (`web_search_20260209`, server-side) | Replace Google scraping for discovery: Claude searches for intent signals for the brief and returns leads with source URLs and quoted evidence. Supports `allowed_domains`/`blocked_domains` and `max_uses` to cap cost. Billed per search on top of tokens. Check current pricing. |
| **Web fetch tool** (`web_fetch_20260209`) | Read a candidate's page or a company site to confirm fit and find the domain. Only fetches URLs already in the conversation. |
| **Message Batches** (50% cheaper, asynchronous) | Nightly re-scoring of all leads, bulk draft generation for a campaign |
| **Structured outputs** | Every task above. No more silent `{}` fallbacks. |

## Migration checklist
1. Add `anthropic` to `requirements.txt` (pinned). Remove the Gemini code and `GOOGLE_AI_*` variables.
2. Build `llm/` with schemas and tasks. Port the four prompts and tighten them (e.g. the reply classifier should return `error` on failure, not `not_interested`).
3. Rename `perplexity_client.py` / `perplexity_writer.py` to what they do.
4. Add `LLM_DRY_RUN=1`, which returns fixture outputs, so tests and local dev cost nothing.
5. Unit tests with the client mocked. A small paid eval script, run by hand, before switching models.
6. Then the web-search discovery spike ([10-revamp-roadmap.md](10-revamp-roadmap.md), Phase 2).
