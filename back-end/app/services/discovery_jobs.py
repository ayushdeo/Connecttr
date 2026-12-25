# app/services/discovery_jobs.py
# Lead discovery as a background job (D4). The HTTP request only starts the job;
# the work runs in a thread and writes progress to `jobs` and results to
# `lead_candidates` as it goes, so a closed tab or dropped connection loses
# nothing. The UI polls the job and then reviews the saved candidates.
#
# Pipeline: search (lead_discovery) -> save candidates -> AI judge in batches
# (lead_judge) -> find emails for relevant ones (contact_enricher) -> done.
#
# Runs in-process: a deploy or crash kills running jobs. Jobs that stop
# updating are reported as failed (see STALE_AFTER) and can be started again.
import logging
import threading
import time
import uuid
from datetime import datetime, timedelta

from app.db import get_database
from app.services.contact_enricher import enrich_leads_with_email
from app.services.lead_discovery import discover_from_brief
from app.services.lead_judge import judge_candidates
from app.services.llm_client import LLMConfigError

log = logging.getLogger("nexus")

STALE_AFTER = timedelta(minutes=10)
MIN_RELEVANT_SCORE = 50
MAX_TO_ENRICH = 40


def jobs_col():
    return get_database()["jobs"]


def candidates_col():
    return get_database()["lead_candidates"]


def _now():
    return datetime.utcnow()


def public_job(job: dict | None) -> dict | None:
    """JSON-safe job, with stale running jobs reported as failed."""
    if not job:
        return None
    job = {k: v for k, v in job.items() if k != "_id"}
    if job.get("status") in ("queued", "running") and job.get("updated_at") and _now() - job["updated_at"] > STALE_AFTER:
        job["status"] = "failed"
        job["error"] = "The job stopped responding (the server may have restarted). Start it again."
    for k in ("created_at", "updated_at", "finished_at"):
        if isinstance(job.get(k), datetime):
            job[k] = job[k].isoformat() + "Z"
    return job


def get_job(job_id: str, org_id: str, campaign_id: str | None = None) -> dict | None:
    q = {"id": job_id, "org_id": org_id}
    if campaign_id:
        q["campaign_id"] = campaign_id
    return jobs_col().find_one(q)


def latest_job(campaign_id: str, org_id: str) -> dict | None:
    return jobs_col().find_one({"campaign_id": campaign_id, "org_id": org_id, "type": "discover"},
                               sort=[("created_at", -1)])


def _update(job_id: str, **fields) -> None:
    fields["updated_at"] = _now()
    jobs_col().update_one({"id": job_id}, {"$set": fields})


def start_discovery(campaign: dict, org_id: str, user_id: str, run_inline: bool = False) -> dict:
    """Create a job and run it in a background thread. If one is already running
    for this campaign, return that one instead of starting a second."""
    current = public_job(latest_job(campaign["id"], org_id))
    if current and current["status"] in ("queued", "running"):
        return current

    job = {
        "id": uuid.uuid4().hex,
        "type": "discover",
        "org_id": org_id,
        "campaign_id": campaign["id"],
        "user_id": user_id,
        "status": "queued",
        "progress": 0,
        "step": "Queued",
        "counts": {"found": 0, "judged": 0, "relevant": 0, "with_email": 0},
        "error": None,
        "created_at": _now(),
        "updated_at": _now(),
    }
    jobs_col().insert_one(dict(job))
    if run_inline:
        run_discovery_job(job["id"], campaign, org_id)
    else:
        threading.Thread(target=run_discovery_job, args=(job["id"], campaign, org_id),
                         name=f"discover-{job['id'][:8]}", daemon=True).start()
    return public_job(jobs_col().find_one({"id": job["id"]}))


def _save_candidates(job_id: str, org_id: str, campaign_id: str, leads: list[dict]) -> None:
    col = candidates_col()
    for lead in leads:
        doc = {**lead, "org_id": org_id, "campaign_id": campaign_id, "job_id": job_id,
               "status": "candidate", "updated_at": time.time()}
        # The enricher reports New / Guessed / Needs Email in `status`; keep it aside
        if lead.get("status") and lead.get("status") != "candidate":
            doc["status_detail"] = lead["status"]
        col.update_one({"org_id": org_id, "job_id": job_id, "id": lead["id"]},
                       {"$set": doc, "$setOnInsert": {"created_at": time.time()}}, upsert=True)


def run_discovery_job(job_id: str, campaign: dict, org_id: str) -> None:
    campaign_id = campaign["id"]
    brief = dict(campaign.get("brief") or {})
    if campaign.get("website"):
        brief["client_website"] = campaign["website"]

    try:
        _update(job_id, status="running", progress=2, step="Searching the web for buying signals...")

        # 1. Search (0-50%)
        leads: list[dict] = []
        for chunk in discover_from_brief(campaign_id, brief, per_query=12):
            if chunk.get("type") == "progress":
                _update(job_id, progress=int(chunk.get("progress", 0) * 0.5), step=chunk.get("step", ""))
            elif chunk.get("type") == "result":
                leads = chunk.get("leads", [])
        # De-duplicate across queries by URL
        seen, unique = set(), []
        for lead in leads:
            if lead["url"] not in seen:
                seen.add(lead["url"])
                unique.append(lead)
        leads = unique
        _save_candidates(job_id, org_id, campaign_id, leads)
        _update(job_id, progress=50, step=f"Found {len(leads)} results. Asking the AI which are real buyers...",
                **{"counts.found": len(leads)})

        if not leads:
            _update(job_id, status="done", progress=100, step="No results matched the search queries.",
                    finished_at=_now())
            return

        # 2. AI judgement (50-80%)
        verdicts = judge_candidates(brief, leads)
        relevant = []
        for lead, v in zip(leads, verdicts):
            if v is None:
                lead["judged"] = False  # keep heuristic score
                continue
            lead.update({
                "judged": True,
                "relevant": v["relevant"],
                "intent_score": v["intent_score"],
                "score": v["intent_score"],
                "evidence": v["evidence"],
                "ai_reasoning": v["reason"],
                "name": v["person_name"] or lead.get("name"),
                "role": v["role"] or lead.get("role"),
                "company": v["company"] or lead.get("company"),
            })
            if v["company_domain"]:
                lead["company_domain"] = v["company_domain"]
            if v["relevant"] and v["intent_score"] >= MIN_RELEVANT_SCORE:
                relevant.append(lead)
        judged = sum(1 for v in verdicts if v is not None)
        _save_candidates(job_id, org_id, campaign_id, leads)
        _update(job_id, progress=80, step=f"{len(relevant)} of {judged} look like buyers. Finding contact info...",
                **{"counts.judged": judged, "counts.relevant": len(relevant)})

        # 3. Email enrichment for relevant leads only (80-98%)
        to_enrich = sorted(relevant, key=lambda l: l.get("intent_score", 0), reverse=True)[:MAX_TO_ENRICH]
        for chunk in enrich_leads_with_email(to_enrich, max_to_enrich=MAX_TO_ENRICH):
            if chunk.get("type") == "progress":
                _update(job_id, progress=80 + int(chunk.get("progress", 0) * 0.18), step=chunk.get("step", ""))
        _save_candidates(job_id, org_id, campaign_id, to_enrich)
        with_email = sum(1 for l in to_enrich if l.get("email"))

        _update(job_id, status="done", progress=100, finished_at=_now(),
                step=f"Done: {len(relevant)} likely buyers, {with_email} with an email address.",
                **{"counts.with_email": with_email})
    except LLMConfigError as e:
        log.error("[job %s] LLM configuration error: %s", job_id, e)
        _update(job_id, status="failed", error="The AI service isn't set up correctly. Please tell your administrator.", finished_at=_now())
    except Exception:
        log.exception("[job %s] discovery failed", job_id)
        _update(job_id, status="failed", error="The search stopped because of a problem on our side. Please try again in a few minutes.", finished_at=_now())


def list_candidates(campaign_id: str, org_id: str, job_id: str) -> list[dict]:
    rows = candidates_col().find({"org_id": org_id, "campaign_id": campaign_id, "job_id": job_id,
                                  "status": "candidate"})
    out = []
    for r in rows:
        r.pop("_id", None)
        out.append(r)
    # Judged relevant first, then by score
    out.sort(key=lambda c: (bool(c.get("relevant")), c.get("intent_score", c.get("score", 0))), reverse=True)
    return out


CANDIDATE_TO_LEAD_FIELDS = ("id", "campaign_id", "name", "company", "company_domain", "role", "email",
                            "email_candidates", "email_verified", "email_source", "email_source_url", "score", "intent_score", "evidence",
                            "ai_reasoning", "match_reasons", "source_url", "url", "title", "snippet",
                            "portfolio_url")


def candidate_to_lead(c: dict) -> dict:
    lead = {k: c[k] for k in CANDIDATE_TO_LEAD_FIELDS if k in c}
    # Leads without an email can't be contacted yet; guessed addresses stay flagged
    if c.get("status_detail") == "Guessed" or c.get("email_verified") is False:
        lead["status"] = "Guessed"
    elif not c.get("email"):
        lead["status"] = "Needs Email"
    else:
        lead["status"] = "New"
    return lead
