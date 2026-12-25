# 11. Cheap LLM providers

Since Phase 0, the backend works with any provider that speaks the OpenAI-compatible `/chat/completions` protocol. To switch providers, change two lines in `back-end/.env`:

```
LLM_PROVIDER=gemini        # gemini | deepseek | openrouter | groq | openai | custom
LLM_API_KEY=...            # the key from that provider
LLM_MODEL=                 # optional; empty = the provider default below
```

The code is in `app/services/llm_client.py`. Every LLM call in the app goes through `call_llm()`, so nothing else has to change.

## How much LLM work Connecttr actually does

These are rough figures for one campaign with 100 discovered leads, 50 drafted emails and 10 replies. They come from the prompt sizes in [08](08-llm-and-claude.md).

| Task | Calls | Input tokens | Output tokens |
|---|---|---|---|
| Website → brief | 1 | ~4k | ~1.5k |
| Intent scoring | 100 | ~60k | ~20k |
| Email drafts (3 variants) | 50 | ~75k | ~40k |
| Reply classification | 10 | ~10k | ~3k |
| **Total** | 161 | **~150k** | **~65k** |

"Thinking" models can double or triple the output tokens. The cost column below assumes **150k input and 150k output tokens per campaign**, which is the pessimistic case.

## Options, cheapest first

Prices are per 1M tokens (input / output), checked on 2026-12-05. They change often, so confirm on the provider's pricing page before you rely on them.

| Provider (`LLM_PROVIDER`) | Default model | Price | ≈ per campaign | Free tier | Get a key |
|---|---|---|---|---|---|
| **OpenRouter** `openrouter` | `openai/gpt-oss-120b:free` | $0 on `:free` models | $0 | ~50 requests/day, about 1,000/day after a one-time $10 credit | openrouter.ai |
| **Gemini** `gemini` | `gemini-3.1-flash-lite` | free tier; paid ~$0.25 / $1.50 | $0, or ~$0.26 paid | Yes, rate-limited; **free-tier data is used to train Google's models** | aistudio.google.com/app/apikey |
| **DeepSeek** `deepseek` | `deepseek-flash` | ~$0.14 / $0.28 (cache hits ~$0.003) | ~$0.06 | No | platform.deepseek.com |
| **Groq** `groq` | `openai/gpt-oss-120b` | ~$0.15 / $0.60 | ~$0.11 | Yes: ~1,000 requests/day on gpt-oss models | console.groq.com |
| **OpenAI** `openai` | `gpt-5-nano` | $0.05 / $0.40 (marked deprecated; successor `gpt-5.4-nano` $0.20 / $1.25) | ~$0.07–0.22 | No | platform.openai.com |
| **Local** `custom` | whatever you pull (e.g. Ollama) | $0, runs on your machine | $0 | n/a | `LLM_BASE_URL=http://localhost:11434/v1` |
| Claude Haiku 5.5 (not wired yet) | `claude-haiku-5-5` | $0.10 / $0.50 | ~$0.09 | No | platform.claude.com |
| Claude Opus 5.5 (for comparison) | `claude-opus-5-5` | $4 / $20 | ~$3.60 | No | platform.claude.com |

What the table shows:
- **For this workload, every small model costs cents per campaign.** Scraping (Scrape.do) and email enrichment (Hunter) will cost more than the LLM.
- **Claude Haiku 5.5 sits in the same price band** as the other cheap models. Only Opus is expensive. A Claude.ai subscription doesn't include API credit, but the API is pay-as-you-go with no minimum. Haiku would go through the native `anthropic` SDK rather than this OpenAI-compatible client, so it's a Phase 2 option if you want it.
- Default model names are starting points. If a provider renames or retires a model, set `LLM_MODEL` instead of editing code.

## Recommendation

1. **Now, while building:** Gemini free tier (`LLM_PROVIDER=gemini`). It needs no card and is fast enough for briefs, drafts and classification. Use only test data or your own data with it, because Google trains on free-tier traffic.
2. **When real prospects' data flows through it:** switch to a paid tier, which doesn't train on your data. **DeepSeek** (`deepseek`) is the cheapest. **Groq** or **Gemini paid** are good if you'd rather keep data with a US provider. Either way, expect under $1 a month at early volumes.
3. **Before choosing for good:** build the small eval set from the Phase 2 checklist (20 sites, 50 snippets, 30 replies) and run it against two or three providers. Cheap models differ most on JSON reliability and email-writing quality, and the eval measures exactly that.

## Eval results

First run on 2026-12-07 with `python -m evals.run` (`back-end/evals/`), Gemini free tier:

| Model | Replies (30) | Lead judge (40) | Briefs (10) | Cost at paid prices |
|---|---|---|---|---|
| `gemini-3.1-flash-lite` | 25/25 answered correctly; 5 calls failed (Google overloaded / free-tier rate limit) | 95% accuracy, 100% precision, 88% recall, every buyer had a real quote | 9/10 | ~$0.02 for the whole run |

The two lead misses were real buyers scored just under the cutoff of 50 (a headshot request at 40, a wedding planner at 30), so the judge errs on the side of dropping leads rather than inventing them. The free tier is the weak point: Google returned "high demand" (503) and quota (429) errors during the run, which in the app means slower discovery jobs and the odd failed reply classification. Enabling billing on the Google project removes the free-tier limits; `gemini-2.5-flash` also works with the same key as a fallback model.

## Things cheap models get wrong, and what the code does about it

| Problem | Handling |
|---|---|
| Reasoning models use up `max_tokens` thinking, then return nothing | `LLM_MIN_OUTPUT_TOKENS` (default 2048) sets a floor under every request. An empty answer raises an error that names the setting. |
| Some models wrap the answer in `<think>` blocks or code fences | `extract_json` strips both |
| OpenAI's reasoning models reject `temperature` and `max_tokens` | The `openai` preset omits temperature and sends `max_completion_tokens` |
| Wrong model name or unsupported parameter | HTTP 400/404 raises `LLMConfigError` straight away instead of retrying three times |
| JSON that doesn't match the expected shape | Not handled yet. Phase 2 adds schema validation (Pydantic) per task |

## Sources
- [Gemini API pricing](https://ai.google.dev/gemini-api/docs/pricing) and [Gemini 3.1 Flash-Lite](https://ai.google.dev/gemini-api/docs/models/gemini-3.1-flash-lite)
- [DeepSeek models and pricing](https://api-docs.deepseek.com/quick_start/pricing/), [DeepSeek-V4.1-Flash release](https://api-docs.deepseek.com/news/news260910/)
- [OpenAI GPT-5 nano](https://developers.openai.com/api/docs/models/gpt-5-nano), [GPT-5.4 mini and nano](https://openai.com/index/introducing-gpt-5-4-mini-and-nano/)
- [OpenRouter: free LLM APIs compared](https://openrouter.ai/blog/tutorials/free-llm-apis-compared/), [Groq vs OpenRouter pricing](https://www.costbench.com/compare/groq-vs-openrouter/)
