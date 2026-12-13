# app/services/events.py
# One `events` row per thing that happens to a lead: sent, delivered, opened,
# clicked, replied, bounced, spam, unsubscribed, meeting_booked, won, lost.
# Analytics read from here, so every number on the dashboard has a row behind it.
# The Java outreach engine writes `sent` rows with the same fields.
import logging
import uuid
from datetime import datetime

from app.db import get_database

log = logging.getLogger("nexus")

TYPES = {"sent", "delivered", "opened", "clicked", "replied", "bounced", "spam",
         "unsubscribed", "meeting_booked", "meeting_cancelled", "won", "lost"}


def events_col():
    return get_database()["events"]


def record_event(org_id: str | None, type_: str, *, lead_id: str | None = None, campaign_id: str | None = None,
                 step: int | None = None, variant: str | None = None, at: datetime | None = None,
                 dedupe_key: str | None = None, **meta) -> None:
    """Write one event. Never raises: analytics must not break a webhook or a send.
    `dedupe_key` makes retried webhooks idempotent (one row per key)."""
    if not org_id or type_ not in TYPES:
        return
    doc = {
        "id": uuid.uuid4().hex,
        "org_id": org_id,
        "type": type_,
        "lead_id": lead_id,
        "campaign_id": campaign_id,
        "step": step,
        "variant": variant,
        "at": at or datetime.utcnow(),
        "meta": {k: v for k, v in meta.items() if v is not None},
    }
    try:
        if dedupe_key:
            events_col().update_one({"org_id": org_id, "dedupe_key": dedupe_key},
                                    {"$setOnInsert": {**doc, "dedupe_key": dedupe_key}}, upsert=True)
        else:
            events_col().insert_one(doc)
    except Exception as e:  # pragma: no cover - logged, never raised
        log.error("[events] could not record %s: %s", type_, e)
