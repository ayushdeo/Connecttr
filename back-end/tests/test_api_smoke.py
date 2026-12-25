"""API smoke tests. To record a known, unfixed bug, mark its test with
@pytest.mark.xfail(strict=True, reason="<issue id>"); strict xfail fails the run
once the fix lands, so the mark gets removed."""


def test_health(client):
    assert client.get("/health").json() == {"ok": True}


def test_campaigns_health_not_shadowed(client):
    # B12: used to be swallowed by GET /campaigns/{cid} and return 401
    r = client.get("/campaigns/health")
    assert r.status_code == 200 and r.json()["scope"] == "campaigns"


def test_me_requires_auth(client):
    assert client.get("/auth/me").status_code == 401


def test_me_with_token(client, two_orgs):
    r = client.get("/auth/me", headers=two_orgs["auth_a"])
    assert r.status_code == 200
    assert r.json()["user"]["org_id"] == two_orgs["org_a"]


def test_logout_clears_cookies(client):
    r = client.post("/auth/logout")
    assert r.status_code == 200
    cookies = r.headers.get_list("set-cookie")
    assert any(c.startswith("access_token=") for c in cookies)
    assert any(c.startswith("refresh_token=") for c in cookies)


def test_pipeline_rejects_wrong_key(client):
    r = client.post("/pipeline/classify", json={"campaign_id": "x"}, headers={"X-API-KEY": "change_me_in_prod"})
    assert r.status_code == 401


def test_org_a_cannot_list_org_b_leads(client, two_orgs):
    r = client.get("/emailhub/leads", headers=two_orgs["auth_a"])
    assert r.status_code == 200
    assert two_orgs["lead_b"] not in r.text


def test_org_a_cannot_read_org_b_thread(client, two_orgs):
    r = client.get(f"/emailhub/threads/{two_orgs['lead_b']}", headers=two_orgs["auth_a"])
    assert r.status_code in (403, 404)


def test_ml_status(client):
    assert client.get("/intent/ml/status").status_code == 200


def test_score_with_app_lead_id(client, two_orgs):
    r = client.get(f"/intent/score/{two_orgs['lead_b']}", headers=two_orgs["auth_b"])
    assert r.status_code != 500


def test_invite_rejects_unknown_role(client, two_orgs):
    r = client.post("/orgs/invites", json={"email": "new@x.test", "role": "superadmin"}, headers=two_orgs["auth_a"])
    assert r.status_code in (400, 422)


def test_learning_tuner_small_error_does_not_crash(db):
    # B4: delta was unbound when the error was within the threshold
    from app.services.learning_service import run_reinforcement_tuner
    for i in range(40):
        db.leads.insert_one({"id": f"L{i}", "org_id": "o1", "status": "Sent", "final_score": 2.5})
    assert run_reinforcement_tuner("o1")["delta"] == 0.0


def test_reply_classifier_reports_errors(monkeypatch):
    # B14: a failed LLM call is "error", not "not_interested"
    from app.services import reply_classifier

    def boom(*a, **k):
        raise RuntimeError("down")
    from app.services.llm import structured
    monkeypatch.setattr(structured, "call_llm", boom)
    assert reply_classifier.classify_reply("o", "r")["category"] == "error"
