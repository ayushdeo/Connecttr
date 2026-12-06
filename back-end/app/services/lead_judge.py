# app/services/lead_judge.py
# The model reads search results in batches and decides, for each one: is this
# a real potential buyer for the campaign, who is it, how strong is the intent,
# and which words in the result show it. Replaces the substring rule score.
import logging
import re

from app.services.llm import run_task, LLMOutputError
from app.services.llm.schemas import CandidateVerdicts
from app.services.llm_client import LLMConfigError, LLMHTTPError

log = logging.getLogger("nexus")

SYSTEM = (
    "You qualify B2B sales leads from web search results. Be strict: most results are not buyers. "
    "Return one JSON object. No commentary."
)

BATCH_SIZE = 10


def _norm(text: str) -> str:
    return re.sub(r"\s+", " ", (text or "")).strip().lower()


def _candidate_text(c: dict) -> str:
    return f"{c.get('title') or c.get('name') or ''} {c.get('snippet') or ''} {c.get('url') or ''}"


def _fixture(batch: list[dict]) -> dict:
    """Dry-run verdicts: every other candidate is relevant, evidence is the
    first words of its snippet, so the whole pipeline runs without a model."""
    verdicts = []
    for i, c in enumerate(batch):
        words = (c.get("snippet") or c.get("title") or "").split()
        verdicts.append({
            "index": i, "relevant": i % 2 == 0, "intent_score": 80 if i % 2 == 0 else 15,
            "person_name": c.get("name") or "", "role": c.get("role") or "", "company": c.get("company") or "",
            "company_domain": "", "evidence": " ".join(words[:8]), "reason": "Dry run verdict",
        })
    return {"verdicts": verdicts}


def _prompt(brief: dict, batch: list[dict]) -> str:
    lines = []
    for i, c in enumerate(batch):
        lines.append(f"[{i}] TITLE: {(c.get('title') or c.get('name') or '')[:200]}\n"
                     f"    URL: {c.get('url') or ''}\n"
                     f"    SNIPPET: {(c.get('snippet') or '')[:500]}")
    results = "\n".join(lines)
    return f"""We sell: {brief.get('services') or 'N/A'}
Ideal customer: {brief.get('icp_summary') or 'N/A'}
Buying signals to look for: {brief.get('lead_signals') or 'N/A'}

SEARCH RESULTS:
{results}

For EVERY result, decide:
- relevant: true only if a specific person or company appears to NEED what we sell (asking for it,
  planning something that requires it, or clearly lacking it). Job ads, articles, directories,
  competitors offering the same service, and generic pages are NOT relevant.
- intent_score 0-100: 80+ = actively looking now; 50-79 = clear need; below 50 = weak.
- person_name, role, company, company_domain: only if stated in the result, else "".
- evidence: copy the exact words from the TITLE or SNIPPET that show the need (max 25 words), else "".
- reason: one short sentence.

Return ONLY this JSON object, with one entry per result index:
{{"verdicts": [{{"index": 0, "relevant": true, "intent_score": 85, "person_name": "", "role": "", "company": "",
"company_domain": "", "evidence": "", "reason": ""}}]}}"""


def judge_candidates(brief: dict, candidates: list[dict]) -> list[dict | None]:
    """Returns one verdict dict per candidate (same order), or None where the
    model gave no usable verdict for it (the caller keeps the heuristic score)."""
    out: list[dict | None] = [None] * len(candidates)
    for start in range(0, len(candidates), BATCH_SIZE):
        batch = candidates[start:start + BATCH_SIZE]
        try:
            result = run_task("discover", SYSTEM, _prompt(brief, batch), CandidateVerdicts,
                              max_tokens=3000, fixture=_fixture(batch))
        except (LLMOutputError, LLMConfigError, LLMHTTPError) as e:
            log.error("[judge] batch %d failed: %s", start // BATCH_SIZE, e)
            if isinstance(e, LLMConfigError):
                raise  # wrong key/model: every batch would fail the same way
            continue
        for v in result.verdicts:
            if not 0 <= v.index < len(batch):
                continue
            verdict = v.model_dump()
            # Keep evidence only if it really appears in the result (no invented quotes)
            if verdict["evidence"] and _norm(verdict["evidence"]) not in _norm(_candidate_text(batch[v.index])):
                verdict["evidence"] = ""
            out[start + v.index] = verdict
    return out
