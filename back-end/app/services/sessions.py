# app/services/sessions.py
# Signed-in sessions. One document per browser: the hash of its current refresh token,
# and the hashes of the ones it already used.
#
# A refresh token works once. If a used one comes back later, someone has a copy of it,
# and we can't tell which holder is the real one, so the session ends (RFC 9700 4.14.2).
import hashlib
import secrets
from datetime import datetime, timedelta

from bson import ObjectId

from app.core import config
from app.db import get_audit_collection, get_sessions_collection

# Two tabs can refresh at the same moment, or the answer can get lost on the way
REUSE_GRACE = timedelta(seconds=60)
KEEP_USED = 50


def _hash(token: str) -> str:
    return hashlib.sha256(token.encode()).hexdigest()


def _idle_expiry(now: datetime) -> datetime:
    return now + timedelta(seconds=config.REFRESH_COOKIE_MAX_AGE)


def audit(org_id: str | None, user_id: str | None, action: str, **metadata) -> None:
    get_audit_collection().insert_one({"org_id": org_id, "user_id": user_id, "action": action, "resource": "auth",
                                       "metadata": metadata, "timestamp": datetime.utcnow()})


def start(user_id: str, user_agent: str | None, ip: str | None) -> tuple[str, str]:
    """Returns (session id, refresh token)."""
    token, now = secrets.token_urlsafe(64), datetime.utcnow()
    sid = get_sessions_collection().insert_one({
        "user_id": user_id, "refresh_token_hash": _hash(token), "used_hashes": [],
        "created_at": now, "last_refresh": now, "expires_at": _idle_expiry(now),
        "user_agent": (user_agent or "")[:300], "ip": ip}).inserted_id
    return str(sid), token


def _ended(s: dict, now: datetime) -> bool:
    if s.get("expires_at") and s["expires_at"] < now:
        return True
    created = s.get("created_at")
    return bool(created and created + timedelta(days=config.SESSION_MAX_DAYS) < now)


def is_live(session_id: str, user_id: str) -> bool:
    if not ObjectId.is_valid(session_id):
        return False
    s = get_sessions_collection().find_one({"_id": ObjectId(session_id), "user_id": user_id})
    return bool(s) and not _ended(s, datetime.utcnow())


def rotate(token: str) -> tuple[dict, str | None] | None:
    """Trade a refresh token for the next one. Returns (session, new token), or
    (session, None) when another tab just did it, or None if it's no good."""
    col, now, h = get_sessions_collection(), datetime.utcnow(), _hash(token)
    s = col.find_one({"refresh_token_hash": h})
    if s:
        if _ended(s, now):
            col.delete_one({"_id": s["_id"]})
            return None
        new = secrets.token_urlsafe(64)
        won = col.update_one(  # the old hash in the filter: only one of two racing requests wins
            {"_id": s["_id"], "refresh_token_hash": h},
            {"$set": {"refresh_token_hash": _hash(new), "last_refresh": now, "expires_at": _idle_expiry(now)},
             "$push": {"used_hashes": {"$each": [h], "$slice": -KEEP_USED}}}).modified_count
        return s, new if won else None
    s = col.find_one({"used_hashes": h})
    if not s or _ended(s, now):
        return None
    if s["used_hashes"][-1] == h and now - s["last_refresh"] < REUSE_GRACE:
        return s, None
    col.delete_one({"_id": s["_id"]})
    from app.db import get_users_collection
    user = get_users_collection().find_one({"_id": ObjectId(s["user_id"])}) if ObjectId.is_valid(s["user_id"]) else None
    audit((user or {}).get("org_id"), s["user_id"], "session_ended_token_reuse")
    return None


def end_by_token(token: str) -> None:
    h = _hash(token)
    get_sessions_collection().delete_one({"$or": [{"refresh_token_hash": h}, {"used_hashes": h}]})


def end(session_id: str, user_id: str) -> bool:
    return ObjectId.is_valid(session_id) and get_sessions_collection().delete_one(
        {"_id": ObjectId(session_id), "user_id": user_id}).deleted_count > 0


def end_all(user_id: str, keep: str | None = None) -> int:
    q: dict = {"user_id": user_id}
    if keep and ObjectId.is_valid(keep):
        q["_id"] = {"$ne": ObjectId(keep)}
    return get_sessions_collection().delete_many(q).deleted_count


def listing(user_id: str, current: str) -> list[dict]:
    now = datetime.utcnow()
    rows = [s for s in get_sessions_collection().find({"user_id": user_id}) if not _ended(s, now)]
    rows.sort(key=lambda s: s.get("last_refresh") or s.get("created_at") or now, reverse=True)
    iso = lambda d: d.isoformat() + "Z" if d else None  # noqa: E731
    return [{"id": str(s["_id"]), "current": str(s["_id"]) == current, "user_agent": s.get("user_agent") or "",
             "ip": s.get("ip"), "created_at": iso(s.get("created_at")),
             "last_used_at": iso(s.get("last_refresh") or s.get("created_at"))} for s in rows]
