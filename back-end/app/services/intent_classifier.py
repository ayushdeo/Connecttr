# app/services/intent_classifier.py
# Does a text snippet show buying intent that matches the campaign?
import logging

from app.services.llm import run_task, LLMOutputError
from app.services.llm.schemas import IntentVerdict
from app.services.llm_client import LLMConfigError, LLMHTTPError

log = logging.getLogger("nexus")

SYSTEM = "You are a B2B outbound signal classifier. Return one JSON object. No commentary."

FIXTURE = {"intent_score": 72, "intent_type": "direct", "reasoning": "Dry run: the post asks for this kind of service."}


def classify_intent(text: str, campaign_context: dict) -> dict:
    """Returns {intent_score: 0-100, intent_type: direct|indirect|weak|none, reasoning}.
    On failure returns intent_type "error" so callers can tell it apart from "no intent"."""
    normalized = (text or "").strip()
    if len(normalized) < 8:
        return {"intent_score": 0, "intent_type": "none", "reasoning": "Text too short"}

    user = f"""Decide whether the INPUT shows buying intent for what this campaign sells.

CAMPAIGN:
- Ideal customer: {campaign_context.get('icp_summary', 'N/A')}
- Services: {campaign_context.get('services', 'N/A')}
- Outreach angles: {campaign_context.get('outreach_angles', 'N/A')}

INPUT:
{normalized[:3000]}

Scoring: 80-100 = actively asking for this service now; 50-79 = clear related need;
20-49 = loosely related; 0-19 = unrelated, a job ad, or someone selling the same service.

Return ONLY this JSON object:
{{"intent_score": <0-100>, "intent_type": "direct" | "indirect" | "weak" | "none", "reasoning": "<one sentence>"}}"""

    try:
        return run_task("intent", SYSTEM, user, IntentVerdict, max_tokens=300, fixture=FIXTURE).model_dump()
    except (LLMOutputError, LLMConfigError, LLMHTTPError) as e:
        log.error("[intent] classification failed: %s", e)
        return {"intent_score": 0, "intent_type": "error", "reasoning": f"LLM error: {e}"}
