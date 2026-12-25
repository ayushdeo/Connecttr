"""Shared test setup: dev settings, an in-memory MongoDB, two orgs, no network."""
import os
import sys
from pathlib import Path

# Settings must exist before app modules import them.
os.environ.update({
    "CONNECTTR_SKIP_DOTENV": "1",  # ignore back-end/.env: no real keys or settings in tests
    "ENV": "dev",
    "BACKEND_PUBLIC_URL": "http://localhost:8000",
    "FRONTEND_ORIGIN": "http://localhost:3000",
    "MONGO_URI": "mongodb://in-memory",
    "SECRET_KEY": "test-secret-key-that-is-long-enough-123",
    "API_SECRET": "test-api-secret",
    "LLM_PROVIDER": "gemini",
    "LLM_API_KEY": "test-key",
})
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

import mongomock  # noqa: E402
import pytest  # noqa: E402
from bson import ObjectId  # noqa: E402

import app.db as dbmod  # noqa: E402

dbmod.MongoClient = mongomock.MongoClient


def _bulk_write(self, requests, ordered=True, **kwargs):
    # mongomock's bulk_write breaks with current pymongo's UpdateOne; apply one by one
    for op in requests:
        self.update_one(op._filter, op._doc, upsert=bool(op._upsert))


mongomock.Collection.bulk_write = _bulk_write


@pytest.fixture()
def db():
    dbmod._client = None  # fresh in-memory database per test
    return dbmod.get_database()


@pytest.fixture()
def client(db):
    from fastapi.testclient import TestClient
    from app.main import app
    return TestClient(app, raise_server_exceptions=False)


@pytest.fixture()
def two_orgs(db):
    """Org A and org B, each with an owner; org B holds one lead and one campaign."""
    from app.core.security import create_access_token
    from app.services import sessions

    org_a, org_b = str(ObjectId()), str(ObjectId())
    ua = db.users.insert_one({"email": "a@example.com", "provider_user_id": "g-a", "role": "owner", "org_id": org_a, "is_active": True}).inserted_id
    ub = db.users.insert_one({"email": "b@example.com", "provider_user_id": "g-b", "role": "owner", "org_id": org_b, "is_active": True}).inserted_id
    db.organizations.insert_many([
        {"_id": ObjectId(org_a), "name": "A", "owner_id": str(ua)},
        {"_id": ObjectId(org_b), "name": "B", "owner_id": str(ub)},
    ])
    def token(uid):
        return create_access_token(str(uid), sessions.start(str(uid), "pytest", "127.0.0.1")[0])

    lead_id = "deadbeef" * 4
    db.leads.insert_one({"id": lead_id, "org_id": org_b, "campaign_id": "cB", "name": "Org B lead", "email": "x@corp.test", "status": "New"})
    db.campaigns.insert_one({"id": "cB", "org_id": org_b, "name": "B campaign"})
    return {
        "org_a": org_a,
        "org_b": org_b,
        "lead_b": lead_id,
        "auth_a": {"Authorization": f"Bearer {token(ua)}"},
        "token": token,
        "auth_b": {"Authorization": f"Bearer {token(ub)}"},
    }


@pytest.fixture()
def gmail_sent(db, two_orgs, monkeypatch):
    """Org A has me@studio.example.com connected. Nothing leaves: what would be sent is
    recorded here, and message n comes back as id "g-n"."""
    from app.services import gmail
    sent = []

    def send(mailbox, **kw):
        sent.append({"from": mailbox["email"], **kw})
        n = len(sent)
        return {"id": f"g-{n}", "thread_id": kw.get("thread_id") or "t-1", "message_id": f"<out{n}@studio.example.com>"}
    monkeypatch.setattr(gmail, "send", send)
    db.mailboxes.insert_one({"id": "mbA", "org_id": two_orgs["org_a"], "provider": "gmail", "status": "active",
                             "email": "me@studio.example.com", "name": "Me"})
    return sent
