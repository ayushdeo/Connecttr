"""Google callback: invited users, bootstrap admins, and everyone else."""
import pytest

from app.api import auth


@pytest.fixture()
def google_user(monkeypatch):
    def set_user(email):
        async def fake_token(request):
            return {"userinfo": {"email": email, "sub": "g-" + email, "name": "Test User",
                                 "email_verified": True}}
        monkeypatch.setattr(auth.oauth.google, "authorize_access_token", fake_token)
    return set_user


def test_uninvited_user_is_redirected_not_shown_json(client, db, google_user, monkeypatch):
    monkeypatch.setattr(auth.config, "SIGNUP_MODE", "invite")
    monkeypatch.setattr(auth.config, "BOOTSTRAP_ADMIN_EMAILS", [])
    google_user("stranger@x.test")
    r = client.get("/auth/callback/google", follow_redirects=False)
    assert r.status_code in (302, 307)
    assert r.headers["location"].endswith("/login?error=invite_only")
    assert db.users.count_documents({}) == 0


def test_bootstrap_admin_gets_own_org(client, db, google_user, monkeypatch):
    monkeypatch.setattr(auth.config, "SIGNUP_MODE", "invite")
    monkeypatch.setattr(auth.config, "BOOTSTRAP_ADMIN_EMAILS", ["founder@x.test"])
    google_user("founder@x.test")
    r = client.get("/auth/callback/google", follow_redirects=False)
    assert r.status_code in (302, 307)
    user = db.users.find_one({"email": "founder@x.test"})
    assert user["role"] == "owner"
    org = db.organizations.find_one()
    assert str(org["_id"]) == user["org_id"] and org["owner_id"] == str(user["_id"])
    cookies = r.headers.get_list("set-cookie")
    assert any(c.startswith("access_token=") and "samesite=lax" in c.lower() for c in cookies)


def test_refresh_rotates_session_and_issues_new_access_cookie(client, db, two_orgs):
    import hashlib
    from datetime import datetime, timedelta
    user = db.users.find_one({"email": "a@example.com"})
    db.sessions.insert_one({"user_id": str(user["_id"]), "refresh_token_hash": hashlib.sha256(b"old-refresh").hexdigest(),
                            "expires_at": datetime.utcnow() + timedelta(days=1)})
    client.cookies.set("refresh_token", "old-refresh")
    r = client.post("/auth/refresh")
    assert r.status_code == 200, r.text
    cookies = r.headers.get_list("set-cookie")
    assert sum(c.startswith("refresh_token=") for c in cookies) == 1
    assert any(c.startswith("access_token=") for c in cookies)
    # the old refresh token no longer works once the grace period for parallel tabs is over
    db.sessions.update_one({"user_id": str(user["_id"]), "used_hashes": {"$exists": True, "$ne": []}},
                           {"$set": {"last_refresh": datetime.utcnow() - timedelta(minutes=5)}})
    client.cookies.clear()
    client.cookies.set("refresh_token", "old-refresh")
    assert client.post("/auth/refresh").status_code == 401
