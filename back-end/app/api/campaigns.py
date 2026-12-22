# app/api/campaigns.py
import logging
from datetime import datetime
from typing import Optional

from fastapi import APIRouter, HTTPException, Depends, Request
from app.core.limiter import limiter
from pydantic import BaseModel, Field, HttpUrl

from app.services.web_extractor import extract_main_text
from app.services.company_analyzer import analyze_company_brief
from app.services.llm_client import LLMConfigError
from app.services.llm import LLMOutputError
from app.services import discovery_jobs, org_limits
from app.services.email_service import upsert_leads_to_hub
from app.api.campaign_store import get_campaign_by_id
from app.core.deps import get_current_user_with_org
from app.models.user_model import UserInDB
from app.db import get_audit_collection

log = logging.getLogger("nexus")
router = APIRouter(prefix="/campaigns", tags=["campaigns"])


# ---------------------------------------------------------------------------
# Lead discovery: a background job (app/services/discovery_jobs.py).
# POST /discover starts it, GET /jobs/{id} reports progress, GET /candidates
# lists what it found, POST /confirm imports the ones the user picked.
# ---------------------------------------------------------------------------

def _campaign_or_404(campaign_id: str, org_id: str) -> dict:
    camp = get_campaign_by_id(campaign_id, org_id=org_id)
    if not camp:
        raise HTTPException(404, "Campaign not found")
    return camp


@router.post("/{campaign_id}/discover", status_code=202)
@limiter.limit("10/hour")  # each run makes dozens of paid searches and AI calls
def campaign_discover(
    request: Request,
    campaign_id: str,
    current_user: UserInDB = Depends(get_current_user_with_org),
):
    camp = _campaign_or_404(campaign_id, current_user.org_id)
    if not (camp.get("brief") or {}).get("search_queries") and not (camp.get("brief") or {}).get("services"):
        raise HTTPException(400, "This campaign has no brief yet. Analyze a website first.")
    org_limits.refuse_if_closing(current_user.org_id)
    running = discovery_jobs.public_job(discovery_jobs.latest_job(campaign_id, current_user.org_id))
    if not running or running["status"] not in ("queued", "running"):  # a second click costs nothing
        org_limits.take(current_user.org_id, "discoveries")
    job = discovery_jobs.start_discovery(camp, current_user.org_id, current_user.id)
    return {"job": job}


@router.get("/{campaign_id}/jobs/latest")
def campaign_latest_job(campaign_id: str, current_user: UserInDB = Depends(get_current_user_with_org)):
    _campaign_or_404(campaign_id, current_user.org_id)
    return {"job": discovery_jobs.public_job(discovery_jobs.latest_job(campaign_id, current_user.org_id))}


@router.get("/{campaign_id}/jobs/{job_id}")
def campaign_job(campaign_id: str, job_id: str, current_user: UserInDB = Depends(get_current_user_with_org)):
    job = discovery_jobs.get_job(job_id, current_user.org_id, campaign_id)
    if not job:
        raise HTTPException(404, "Job not found")
    return {"job": discovery_jobs.public_job(job)}


@router.get("/{campaign_id}/candidates")
def campaign_candidates(campaign_id: str, job_id: Optional[str] = None,
                        current_user: UserInDB = Depends(get_current_user_with_org)):
    _campaign_or_404(campaign_id, current_user.org_id)
    job = (discovery_jobs.get_job(job_id, current_user.org_id, campaign_id) if job_id
           else discovery_jobs.latest_job(campaign_id, current_user.org_id))
    if not job:
        return {"job": None, "candidates": [], "summary": {}}
    cands = discovery_jobs.list_candidates(campaign_id, current_user.org_id, job["id"])
    summary = {
        "total": len(cands),
        "relevant": sum(1 for c in cands if c.get("relevant")),
        "verified": sum(1 for c in cands if c.get("email") and c.get("status_detail") not in ("Guessed", "Needs Email")),
        "guessed": sum(1 for c in cands if c.get("status_detail") == "Guessed"),
        "needs_email": sum(1 for c in cands if c.get("relevant") and not c.get("email")),
    }
    return {"job": discovery_jobs.public_job(job), "candidates": cands, "summary": summary}


class ConfirmIn(BaseModel):
    candidate_ids: list[str] = []
    job_id: Optional[str] = None
    # Addresses the user typed in the review for candidates without one
    emails: dict[str, str] = {}


@router.post("/{campaign_id}/confirm")
def campaign_confirm(
    campaign_id: str,
    body: ConfirmIn,
    current_user: UserInDB = Depends(get_current_user_with_org),
):
    _campaign_or_404(campaign_id, current_user.org_id)
    if not body.candidate_ids:
        raise HTTPException(400, "No leads selected")

    q = {"org_id": current_user.org_id, "campaign_id": campaign_id,
         "id": {"$in": body.candidate_ids}, "status": "candidate"}
    if body.job_id:
        q["job_id"] = body.job_id
    col = discovery_jobs.candidates_col()
    chosen = list(col.find(q))
    if not chosen:
        raise HTTPException(404, "None of those candidates were found")

    for c in chosen:
        typed = (body.emails.get(c["id"]) or "").strip()
        if typed and "@" in typed:
            c.update(email=typed, email_source="manual", email_verified=False, status_detail="Guessed")
    upsert_leads_to_hub([discovery_jobs.candidate_to_lead(c) for c in chosen], org_id=current_user.org_id)
    col.update_many({"_id": {"$in": [c["_id"] for c in chosen]}}, {"$set": {"status": "imported"}})

    get_audit_collection().insert_one({
        "org_id": current_user.org_id,
        "user_id": current_user.id,
        "action": "discover_leads",
        "resource": f"campaign/{campaign_id}",
        "metadata": {"count": len(chosen), "job_id": body.job_id},
        "timestamp": datetime.utcnow(),
    })

    return {"imported": len(chosen)}


# ---------------------------------------------------------------------------
# Analyze — extract campaign brief from website or free-text prompt
# ---------------------------------------------------------------------------

class AnalyzeIn(BaseModel):
    website: Optional[HttpUrl] = None
    prompt: Optional[str] = Field(default=None, max_length=10_000)


class AnalyzeOut(BaseModel):
    mode: str
    brief: dict
    fallback_needed: bool
    fallback_reason: str


@router.post("/analyze", response_model=AnalyzeOut)
@limiter.limit("20/hour")
def analyze(
    request: Request,
    input: AnalyzeIn,
    current_user: UserInDB = Depends(get_current_user_with_org),
):
    org_limits.take(current_user.org_id, "ai")
    text_source = ""
    mode = "prompt"

    if input.website:
        try:
            text_source, _ = extract_main_text(str(input.website))
            mode = "website"
            if not text_source.strip() and not input.prompt:
                raise HTTPException(status_code=400, detail="Couldn't read that website. Add a short description instead.")
        except HTTPException:
            raise
        except Exception as e:
            log.warning("[analyze] website fetch failed: %s", type(e).__name__)
            if not input.prompt:
                raise HTTPException(status_code=400, detail="Couldn't read that website. Add a short description instead.")

    if not text_source and not input.prompt:
        raise HTTPException(status_code=400, detail="Provide a website URL or a text description")

    basis = text_source or input.prompt or ""
    try:
        brief = analyze_company_brief(basis, website=str(input.website) if input.website else None)
    except LLMConfigError as e:
        log.error("[analyze] AI provider configuration: %s", e)
        raise HTTPException(status_code=502, detail="The AI service isn't set up correctly. Please tell your administrator.")
    except LLMOutputError as e:
        log.warning("[analyze] unusable AI answer: %s", e)
        raise HTTPException(status_code=502, detail="The AI model's answer couldn't be used. Please try again.")
    except Exception as e:  # LLMHTTPError included
        log.error("[analyze] failed: %s", e)
        raise HTTPException(status_code=502, detail="The AI service didn't answer. Please try again in a minute.")

    validation_passed = brief.pop("_validation_passed", True)
    validation_reason = brief.pop("_validation_reason", "")

    fallback = not validation_passed and not input.prompt
    return {
        "mode": mode,
        "brief": brief,
        "fallback_needed": fallback,
        "fallback_reason": validation_reason if fallback else "",
    }
