# app/core/tenancy.py
# Helpers that keep every read and write inside the caller's organization.
#
# Rule: anything a user asks for by ID goes through find_lead / find_campaign
# with their org_id. A record from another org looks exactly like a missing one
# (404), so IDs can't be probed across tenants.
from datetime import datetime
from typing import Any, Optional

from bson import ObjectId
from fastapi import HTTPException

from app.db import get_campaigns_collection, get_leads_collection


def _id_variants(raw_id: str) -> list[dict]:
    """Leads and campaigns use a string `id` (32-hex uuid). Old rows may only
    have a Mongo `_id`. Try the string first; only try ObjectId when valid (B2)."""
    queries = [{"id": raw_id}]
    if ObjectId.is_valid(raw_id):
        queries.append({"_id": ObjectId(raw_id)})
    return queries


def find_lead(lead_id: str, org_id: str) -> Optional[dict]:
    col = get_leads_collection()
    for q in _id_variants(lead_id):
        lead = col.find_one({**q, "org_id": org_id})
        if lead:
            return lead
    return None


def get_lead_or_404(lead_id: str, org_id: str) -> dict:
    lead = find_lead(lead_id, org_id)
    if not lead:
        raise HTTPException(status_code=404, detail="Lead not found")
    return lead


def find_campaign(campaign_id: str, org_id: str) -> Optional[dict]:
    col = get_campaigns_collection()
    for q in _id_variants(campaign_id):
        camp = col.find_one({**q, "org_id": org_id})
        if camp:
            return camp
    return None


def doc_filter(doc: dict) -> dict:
    """The exact filter for updating a document already fetched."""
    return {"_id": doc["_id"]}


def public_id(doc: dict) -> str:
    return str(doc.get("id") or doc.get("_id") or "")


def to_jsonable(value: Any) -> Any:
    """Convert Mongo documents to JSON-safe values: ObjectId -> str, datetime
    -> ISO string, `_id` -> `id` when the doc has no `id` (B3)."""
    if isinstance(value, dict):
        out = {}
        for k, v in value.items():
            if k == "_id":
                if "id" not in value:
                    out["id"] = str(v)
                continue
            out[k] = to_jsonable(v)
        return out
    if isinstance(value, (list, tuple)):
        return [to_jsonable(v) for v in value]
    if isinstance(value, ObjectId):
        return str(value)
    if isinstance(value, datetime):
        return value.isoformat()
    return value
