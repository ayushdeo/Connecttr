# app/services/error_alerts.py
# Error monitoring without a third party. Every ERROR log line (unhandled request
# errors, failed background jobs, webhook failures) is grouped by where it happened,
# counted in `error_reports`, and sent to ALERT_EMAIL (through Postmark) and/or
# ALERT_WEBHOOK_URL: the first time, then at most once an hour per group.
#
# Alerts can leave the server, so they carry the log line's fixed text and the error
# type, not the values filled into it (which may hold a prospect's name or email text).
# What is left is scrubbed of addresses, links and tokens. Work happens on one background thread, so a request never waits.
import hashlib
import logging
import os
import queue
import re
import threading
import traceback
from datetime import datetime, timedelta

import requests

from app.core import config
from app.db import get_database

REPEAT_AFTER = timedelta(hours=1)
MAX_ALERTS_PER_HOUR = 20  # across all groups: a bad deploy shouldn't send hundreds

# never log at ERROR from here: that would report itself
log = logging.getLogger("connecttr.alerts")
_queue: queue.Queue = queue.Queue(maxsize=500)
_worker: threading.Thread | None = None
_start_lock = threading.Lock()

_SCRUB = [
    (re.compile(r"[a-z][a-z0-9+.-]*://\S+", re.I), "[link]"),
    (re.compile(r"[^\s@<>\"']+@[^\s@<>\"']+"), "[email]"),
    (re.compile(r"\b(?:bearer|basic)\s+\S+", re.I), "[credential]"),
    (re.compile(r"\b[A-Za-z0-9_\-+/=]{24,}(?:\.[A-Za-z0-9_\-+/=]+)*"), "[token]"),
]


def scrub(text: str) -> str:
    for pattern, label in _SCRUB:
        text = pattern.sub(label, text)
    return text[:500]


def report(kind: str, message: str, where: str) -> None:
    """Queue one error. Never blocks and never raises."""
    global _worker
    with _start_lock:
        if _worker is None or not _worker.is_alive():
            _worker = threading.Thread(target=_drain, name="error-alerts", daemon=True)
            _worker.start()
    try:
        _queue.put_nowait((kind, scrub(message), where, datetime.utcnow()))
    except queue.Full:
        pass  # the log still has it


def _drain() -> None:
    while True:
        item = _queue.get()
        try:
            store_and_alert(*item)
        except Exception as e:
            log.warning("could not report an error: %s", type(e).__name__)
        finally:
            _queue.task_done()


def store_and_alert(kind: str, message: str, where: str, at: datetime) -> bool:
    """Count the error; returns True if an alert was due."""
    col = get_database()["error_reports"]
    key = hashlib.sha256(f"{kind}|{where}".encode()).hexdigest()[:16]
    col.update_one({"_id": key}, {"$set": {"kind": kind, "where": where, "message": message, "last_seen": at},
                                  "$setOnInsert": {"first_seen": at}, "$inc": {"count": 1}}, upsert=True)
    # claim the alert atomically, so two API processes don't both send it
    if col.count_documents({"alerted_at": {"$gt": at - timedelta(hours=1)}}) >= MAX_ALERTS_PER_HOUR:
        return False
    claimed = col.find_one_and_update(
        {"_id": key, "$or": [{"alerted_at": None}, {"alerted_at": {"$lte": at - REPEAT_AFTER}}]},
        {"$set": {"alerted_at": at}})
    if not claimed:
        return False
    _notify(kind, message, where, claimed.get("count", 1), claimed.get("first_seen", at))
    return True


def _notify(kind: str, message: str, where: str, count: int, first_seen: datetime) -> None:
    text = (f"{kind} in {where}\n{message}\n\nSeen {count} time(s) since {first_seen:%Y-%m-%d %H:%M} UTC. "
            "Details are in the server log.")
    if config.ALERT_WEBHOOK_URL:
        try:
            requests.post(config.ALERT_WEBHOOK_URL, json={"text": f"Connecttr error: {text}"}, timeout=10)
        except requests.RequestException as e:
            log.warning("alert webhook failed: %s", type(e).__name__)
    token, sender = os.getenv("POSTMARK_TOKEN"), os.getenv("POSTMARK_FROM_EMAIL", "").strip()
    if config.ALERT_EMAIL and token and sender:
        try:
            r = requests.post("https://api.postmarkapp.com/email", timeout=20, json={
                "From": sender, "To": config.ALERT_EMAIL, "Subject": f"[Connecttr] {kind} in {where}"[:150],
                "TextBody": text, "MessageStream": "outbound", "TrackOpens": False, "TrackLinks": "None",
            }, headers={"X-Postmark-Server-Token": token, "Accept": "application/json"})
            if r.status_code >= 400:
                log.warning("alert email refused: HTTP %s", r.status_code)
        except requests.RequestException as e:
            log.warning("alert email failed: %s", type(e).__name__)


class AlertHandler(logging.Handler):
    """Turns ERROR log records into reports."""

    def __init__(self):
        super().__init__(level=logging.ERROR)

    def emit(self, record: logging.LogRecord) -> None:
        try:
            exc = record.exc_info[1] if record.exc_info else None
            if exc is not None:
                if getattr(exc, "_connecttr_reported", False):
                    return  # our 500 handler logs it, then uvicorn logs it again
                exc._connecttr_reported = True
                frames = traceback.extract_tb(exc.__traceback__)
                own = [f for f in frames if f"{os.sep}app{os.sep}" in f.filename and "site-packages" not in f.filename]
                at = (own or frames)[-1] if frames else None
                where = f"{os.path.basename(at.filename)}:{at.name}" if at else record.module
                report(type(exc).__name__, str(record.msg), where)
            else:
                report("Error", str(record.msg), f"{record.module}:{record.funcName}")
        except Exception:  # monitoring must never break what it watches
            pass


def install() -> None:
    """Listen on the root logger and uvicorn's (which doesn't pass records up)."""
    for name in ("", "uvicorn"):
        logger = logging.getLogger(name)
        if not any(isinstance(h, AlertHandler) for h in logger.handlers):
            logger.addHandler(AlertHandler())
