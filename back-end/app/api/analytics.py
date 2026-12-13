# app/api/analytics.py
# Phase 5: every number here is counted from rows in `events` (and `leads` for
# "found"). Rates are per lead, not per email: a lead who opens three times
# counts once. A reply is credited to the last email the lead got before it,
# which is how "reply rate by step / variant / send hour" is worked out.
from collections import defaultdict
from datetime import datetime, timedelta

from fastapi import APIRouter, Depends, Query

from app.core.deps import get_current_user_with_org
from app.db import get_database
from app.models.user_model import UserInDB

router = APIRouter(prefix="/analytics", tags=["analytics"])

FUNNEL = ["found", "contacted", "opened", "replied", "meetings", "won"]
EVENT_FOR = {"contacted": "sent", "delivered": "delivered", "opened": "opened", "clicked": "clicked",
             "replied": "replied", "bounced": "bounced", "unsubscribed": "unsubscribed",
             "meetings": "meeting_booked", "won": "won", "lost": "lost"}


def _rate(n: int, d: int) -> float | None:
    return round(100 * n / d, 1) if d else None


def _bucket_role(role: str | None) -> str:
    r = (role or "").lower()
    for key, label in (("founder", "Founder"), ("ceo", "CEO"), ("chief", "C-level"), ("vp", "VP"),
                       ("vice president", "VP"), ("head", "Head of"), ("director", "Director"),
                       ("manager", "Manager"), ("owner", "Owner"), ("freelance", "Freelancer")):
        if key in r:
            return label
    return "Other" if r else "Unknown"


def summarize(org_id: str, campaign_id: str | None = None, days: int = 90, now: datetime | None = None) -> dict:
    db = get_database()
    now = now or datetime.utcnow()
    since = now - timedelta(days=days)
    lq: dict = {"org_id": org_id}
    eq: dict = {"org_id": org_id, "at": {"$gte": since}}
    if campaign_id:
        lq["campaign_id"] = campaign_id
        eq["campaign_id"] = campaign_id

    leads = list(db["leads"].find(lq, {"id": 1, "campaign_id": 1, "role": 1, "created_at": 1}))
    lead_role = {d.get("id"): d.get("role") for d in leads}
    events = sorted(db["events"].find(eq), key=lambda e: e["at"])

    # distinct leads per event type, overall and per campaign
    seen: dict[str, set] = defaultdict(set)
    per_camp: dict[str, dict[str, set]] = defaultdict(lambda: defaultdict(set))
    sends_by_lead: dict[str, list[dict]] = defaultdict(list)
    replied_after: list[tuple[dict, dict]] = []  # (reply event, send it is credited to)
    for e in events:
        lid = e.get("lead_id")
        if not lid:
            continue
        seen[e["type"]].add(lid)
        per_camp[e.get("campaign_id") or "default"][e["type"]].add(lid)
        if e["type"] == "sent":
            sends_by_lead[lid].append(e)
        elif e["type"] == "replied" and sends_by_lead.get(lid):
            replied_after.append((e, sends_by_lead[lid][-1]))

    totals = {"found": len(leads)}
    for name, etype in EVENT_FOR.items():
        totals[name] = len(seen[etype])

    funnel = [{"stage": s, "count": totals[s]} for s in FUNNEL]
    rates = {
        "open_rate": _rate(totals["opened"], totals["contacted"]),
        "reply_rate": _rate(totals["replied"], totals["contacted"]),
        "meeting_rate": _rate(totals["meetings"], totals["contacted"]),
        "bounce_rate": _rate(totals["bounced"], totals["contacted"]),
        "reply_to_meeting": _rate(totals["meetings"], totals["replied"]),
    }

    # reply rate by step / variant / persona / send hour: leads who got X, and how many replied to X
    def breakdown(key) -> list[dict]:
        sent, replied = defaultdict(set), defaultdict(set)
        for lid, sends in sends_by_lead.items():
            for s in sends:
                k = key(s, lid)
                if k is not None:
                    sent[k].add(lid)
        for reply, send in replied_after:
            k = key(send, reply["lead_id"])
            if k is not None:
                replied[k].add(reply["lead_id"])
        return [{"key": k, "sent": len(sent[k]), "replied": len(replied[k]), "reply_rate": _rate(len(replied[k]), len(sent[k]))}
                for k in sorted(sent, key=lambda x: (str(type(x)), x))]

    by_step = breakdown(lambda s, lid: s.get("step"))
    by_variant = breakdown(lambda s, lid: s.get("variant"))
    by_persona = sorted(breakdown(lambda s, lid: _bucket_role(lead_role.get(lid))), key=lambda r: -r["sent"])
    hours = {r["key"]: r for r in breakdown(lambda s, lid: s["at"].hour)}
    by_hour = [hours.get(h, {"key": h, "sent": 0, "replied": 0, "reply_rate": None}) for h in range(24)]

    camp_names = {c.get("id"): c.get("name") for c in db["campaigns"].find({"org_id": org_id}, {"id": 1, "name": 1})}
    found_by_camp: dict[str, int] = defaultdict(int)
    for d in leads:
        found_by_camp[d.get("campaign_id") or "default"] += 1
    campaigns = []
    for cid in set(found_by_camp) | set(per_camp):
        c = per_camp.get(cid, {})
        contacted, replied, meetings = len(c.get("sent", ())), len(c.get("replied", ())), len(c.get("meeting_booked", ()))
        campaigns.append({"id": cid, "name": camp_names.get(cid) or ("Manual emails" if cid == "default" else cid),
                          "found": found_by_camp.get(cid, 0), "contacted": contacted,
                          "opened": len(c.get("opened", ())), "replied": replied, "meetings": meetings,
                          "won": len(c.get("won", ())),
                          "reply_rate": _rate(replied, contacted), "meeting_rate": _rate(meetings, contacted)})
    campaigns.sort(key=lambda r: (-r["contacted"], -r["found"]))

    # leads added per day (last 28 days) and events per day for the trend chart
    day0 = (now - timedelta(days=27)).date()
    daily = {(day0 + timedelta(days=i)).isoformat(): {"added": 0, "sent": 0, "replied": 0} for i in range(28)}
    for d in leads:
        t = d.get("created_at")
        day = datetime.utcfromtimestamp(t).date().isoformat() if isinstance(t, (int, float)) else None
        if day in daily:
            daily[day]["added"] += 1
    for e in events:
        day = e["at"].date().isoformat()
        if day in daily and e["type"] in ("sent", "replied"):
            daily[day][e["type"]] += 1

    upcoming = db["meetings"].count_documents({"org_id": org_id, "status": "booked", "start_time": {"$gte": now},
                                               **({"campaign_id": campaign_id} if campaign_id else {})})
    return {
        "window_days": days, "totals": totals, "rates": rates, "funnel": funnel, "campaigns": campaigns,
        "by_step": by_step, "by_variant": by_variant, "by_persona": by_persona[:8], "by_hour": by_hour,
        "daily": [{"day": k, **v} for k, v in daily.items()], "upcoming_meetings": upcoming,
        "event_count": len(events),
    }


@router.get("/summary")
def summary(campaign_id: str | None = None, days: int = Query(default=90, ge=1, le=365),
            current_user: UserInDB = Depends(get_current_user_with_org)):
    return summarize(current_user.org_id, campaign_id, days)
