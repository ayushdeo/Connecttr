# app/services/reply_classifier.py
# Reply classifier, via the shared provider-agnostic llm_client.
from app.services.llm_client import call_llm, extract_json

import logging

log = logging.getLogger("nexus")
VALID_CATEGORIES = {"meeting", "positive", "objection", "later", "referral", "unsubscribe", "not_interested"}

SYSTEM_PROMPT = "You classify inbound B2B email replies. Return strict JSON. No commentary."


class ClassifierError(RuntimeError): ...


def classify_reply(original_body: str, reply_body: str) -> dict:
    user = f"""Classify this inbound email reply based on the original outreach.

ORIGINAL EMAIL:
{original_body[:1000]}

REPLY RECEIVED:
{reply_body[:2000]}

Return ONLY this JSON:
{{
  "category": "meeting" | "positive" | "objection" | "later" | "referral" | "unsubscribe" | "not_interested",
  "confidence": 0-100,
  "summary": "brief explanation"
}}"""

    try:
        content = call_llm(SYSTEM_PROMPT, user, max_tokens=300, temperature=0.0)
        data = extract_json(content)
        if not data or data.get("category") not in VALID_CATEGORIES:
            log.warning("[reply_classifier] unparseable model output: %r", (content or "")[:200])
            return {"category": "error", "confidence": 0, "summary": "Could not parse the model's answer", "reason": "parse_failed"}
        return data
    except Exception as e:
        # B14: a failed call is "error", not "not_interested", so it can be retried
        log.error("[reply_classifier] LLM call failed: %s", e)
        return {"category": "error", "confidence": 0, "summary": f"LLM error: {e}", "reason": str(e)[:200]}
