# app/services/reply_classifier.py
# Classify an inbound reply against the original outreach email.
import logging

from app.services.llm import run_task
from app.services.llm.schemas import ReplyClass

log = logging.getLogger("nexus")

SYSTEM_PROMPT = "You classify inbound B2B email replies. Return one JSON object. No commentary."

FIXTURE = {"category": "meeting", "confidence": 85, "summary": "Dry run: the prospect agrees to a call."}


class ClassifierError(RuntimeError): ...


def classify_reply(original_body: str, reply_body: str) -> dict:
    user = f"""Classify this reply to a cold outreach email.

ORIGINAL EMAIL:
{(original_body or "")[:1000]}

REPLY RECEIVED:
{(reply_body or "")[:2000]}

Categories:
- meeting: agrees to a call/meeting or proposes a time
- positive: interested but no meeting yet
- question: asks a question before deciding (price, details)
- objection: pushes back (budget, timing, already have a provider) but not a flat no
- later: asks to reconnect at a later date
- referral: points to someone else
- unsubscribe: asks to stop emailing or be removed
- not_interested: a clear no

Return ONLY this JSON object:
{{"category": "<one category>", "confidence": <0-100>, "summary": "<one sentence>"}}"""

    try:
        return run_task("reply", SYSTEM_PROMPT, user, ReplyClass, max_tokens=300, fixture=FIXTURE).model_dump()
    except Exception as e:  # network errors too: never crash the reply webhook
        # B14: a failed call is "error", not "not_interested", so it can be retried
        log.error("[reply_classifier] failed: %s", e)
        return {"category": "error", "confidence": 0, "summary": "The AI service didn't answer, so this reply isn't sorted yet.", "reason": type(e).__name__}
