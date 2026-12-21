# app/services/maintenance.py
# Background housekeeping, run inside the API process in production:
#   once a day   delete data past its retention period and closed organizations
#   every 5 min  check that the outreach engine and the nightly backup are alive
# A lock in `service_status` keeps two API processes from doing the daily run twice.
# By hand: python -m app.scripts.run_maintenance
import logging
import threading
import time
from datetime import datetime, timedelta

from bson import ObjectId
from pymongo.errors import DuplicateKeyError

from app.core import config
from app.db import get_database
from app.services import org_deletion

log = logging.getLogger("nexus")

TICK_SECONDS = 300
DAILY = timedelta(hours=24)
ENGINE_STALE = timedelta(minutes=20)
BACKUP_STALE = timedelta(hours=30)
MIN_PROSPECT_DAYS = 30  # unsubscribe links must work for at least 30 days (CAN-SPAM)
BY_LEAD = ["emails", "outbound_messages", "events", "meetings"]


def _ts(value) -> float:
    """Dates are stored as epoch seconds in some places and datetimes in others."""
    if isinstance(value, datetime):
        return (value - datetime(1970, 1, 1)).total_seconds()
    return float(value) if isinstance(value, (int, float)) and not isinstance(value, bool) else 0.0


def prospect_days(org_id: str | None) -> int:
    doc = get_database()["outreach_settings"].find_one({"org_id": org_id}) or {}
    days = doc.get("prospect_retention_days")
    days = config.RETENTION_DAYS["prospects"] if days is None else int(days)
    return max(days, MIN_PROSPECT_DAYS) if days > 0 else 0


def _last_activity(db, lead: dict) -> float:
    """Newest sign of life: the lead itself, its emails, queued messages, meetings."""
    created = lead.get("created_at")
    if not created and isinstance(lead["_id"], ObjectId):
        created = lead["_id"].generation_time.replace(tzinfo=None)
    times = [_ts(created)] + [_ts(lead.get(k)) for k in ("updated_at", "last_contacted_at", "last_reply_at")]
    q = {"org_id": lead.get("org_id"), "lead_id": lead.get("id") or str(lead["_id"])}
    for col, fields in (("emails", ["created_at"]), ("outbound_messages", ["updated_at", "send_after"]),
                        ("meetings", ["start_time", "created_at"])):
        for row in db[col].find(q, {f: 1 for f in fields}):
            times += [_ts(row.get(f)) for f in fields]
    return max(times)


def expire_prospects(now: datetime) -> int:
    """Delete prospects with no activity for the org's retention period, with their
    emails, events and meetings. Won deals stay. The do-not-contact list stays too,
    so an opt-out still holds if the same person is found again."""
    db, deleted = get_database(), 0
    for org in list(db["organizations"].find({}, {"_id": 1})):
        org_id = str(org["_id"])
        days = prospect_days(org_id)
        if not days:
            continue
        cutoff, count = _ts(now - timedelta(days=days)), 0
        for lead in db["leads"].find({"org_id": org_id, "status": {"$ne": "Won"}}):
            last = _last_activity(db, lead)
            if not last or last >= cutoff:  # no date at all: leave it for a person to decide
                continue
            lid = lead.get("id") or str(lead["_id"])
            for col in BY_LEAD:
                db[col].delete_many({"org_id": org_id, "lead_id": lid})
            db["leads"].delete_one({"_id": lead["_id"]})
            count += 1
        if count:
            db["audit_logs"].insert_one({"org_id": org_id, "user_id": None, "action": "prospects_expired",
                                         "resource": "leads", "metadata": {"count": count, "days": days},
                                         "timestamp": now})
        deleted += count
    return deleted


def expire_records(now: datetime) -> dict:
    """Everything with a plain age limit."""
    db, r = get_database(), config.RETENTION_DAYS

    def older(col: str, field: str, days: int, epoch: bool = False) -> int:
        if days <= 0:
            return 0
        cutoff = now - timedelta(days=days)
        return db[col].delete_many({field: {"$lt": _ts(cutoff) if epoch else cutoff}}).deleted_count

    out = {
        "candidates": older("lead_candidates", "created_at", r["candidates"], epoch=True),
        "jobs": older("jobs", "created_at", r["candidates"]),
        "events": older("events", "at", r["events"]),
        "audit_logs": older("audit_logs", "timestamp", r["audit"]),
        "campaign_audit_logs": older("campaign_audit_logs", "timestamp", r["audit"], epoch=True),
        "alerts": older("alerts", "timestamp", r["audit"]),
        "learning_updates": older("learning_updates", "timestamp", r["audit"]),
        "performance_metrics": older("performance_metrics", "timestamp", r["audit"], epoch=True),
        "mailbox_usage": older("mailbox_usage", "created_at", r["audit"]),
        "org_usage": older("org_usage", "created_at", r["audit"]),
        "org_invites": older("org_invites", "expires_at", 90),
        "sessions": db["sessions"].delete_many({"expires_at": {"$lt": now}}).deleted_count,
        "error_reports": older("error_reports", "last_seen", 90),
        "contact_requests": older("contact_requests", "created_at", 365),
        # people removed from their organization and not invited back
        "removed_users": db["users"].delete_many({"org_id": None, "is_active": False, "removed_at": {
            "$lt": now - timedelta(days=30)}}).deleted_count,
    }
    if r["audit"] > 0:
        out["usage_stats"] = db["usage_stats"].delete_many(
            {"date": {"$lt": f"{now - timedelta(days=r['audit']):%Y-%m-%d}"}}).deleted_count
    return {k: v for k, v in out.items() if v}


def run_daily(now: datetime | None = None) -> dict:
    now = now or datetime.utcnow()
    result = {"organizations": org_deletion.purge_due(now), "prospects": expire_prospects(now), **expire_records(now)}
    log.info("[maintenance] daily run done: %s", result)
    return result


def _claim_daily(now: datetime) -> bool:
    col = get_database()["service_status"]
    if col.update_one({"_id": "maintenance", "at": {"$lte": now - DAILY}}, {"$set": {"at": now}}).modified_count:
        return True
    try:
        col.insert_one({"_id": "maintenance", "at": now})
        return True
    except DuplicateKeyError:
        return False


def health_problems(now: datetime | None = None) -> list[str]:
    """What has stopped working silently. The engine and the backup script write
    their last sign of life to `service_status`; nothing is expected of a service
    that never reported, so a setup without backups doesn't alert."""
    now, col, problems = now or datetime.utcnow(), get_database()["service_status"], []
    engine = col.find_one({"_id": "engine"})
    if engine and engine.get("at") and now - engine["at"] > ENGINE_STALE:
        problems.append("The outreach engine has stopped: approved emails are not being sent")
    elif engine and engine.get("error"):
        problems.append(f"The outreach engine reports an error: {engine['error']}")
    backup = col.find_one({"_id": "backup"})
    if backup and backup.get("error"):
        problems.append(f"The last database backup failed: {backup['error']}")
    elif backup and now - (backup.get("at") or datetime.min) > BACKUP_STALE:
        problems.append("No database backup has finished in the last 30 hours")
    return problems


def tick() -> None:
    from app.services import error_alerts
    now = datetime.utcnow()
    for problem in health_problems(now):
        # a fixed kind per service, so changing details don't defeat the alert throttle
        error_alerts.report("ServiceProblem", problem, where="backup" if "backup" in problem else "engine")
    if _claim_daily(now):
        try:
            run_daily(now)
        except Exception:
            # try again in an hour rather than tomorrow
            get_database()["service_status"].update_one({"_id": "maintenance"},
                                                        {"$set": {"at": now - DAILY + timedelta(hours=1)}})
            raise


def _loop() -> None:
    while True:
        try:
            tick()
        except Exception:
            log.exception("[maintenance] run failed")
        time.sleep(TICK_SECONDS)


def start() -> None:
    if config.MAINTENANCE_ENABLED:
        threading.Thread(target=_loop, name="maintenance", daemon=True).start()
