"""Discovery runs as a saved job: results survive a closed tab, the review
reads saved candidates, confirm imports only the chosen ones, all per org."""
import pytest

from app.services import discovery_jobs, lead_judge

ORIGINAL_START = discovery_jobs.start_discovery

BRIEF = {"services": ["Event photography"], "icp_summary": "Companies running events",
         "lead_signals": ["need a photographer"], "search_queries": ["need event photographer"]}


def _fake_enrich(leads, max_to_enrich=50):
    for i, lead in enumerate(leads):
        if i % 2 == 0:
            lead["email"] = f"person{i}@brightside.example.com"
            lead["status"] = "New"
        else:
            lead["status"] = "Needs Email"
    yield {"type": "result", "leads": leads}


@pytest.fixture()
def offline(monkeypatch, db, two_orgs):
    monkeypatch.setenv("SEARCH_PROVIDER", "fixture")
    monkeypatch.setenv("LLM_DRY_RUN", "1")
    monkeypatch.setattr(discovery_jobs, "enrich_leads_with_email", _fake_enrich)
    monkeypatch.setattr(discovery_jobs, "start_discovery",
                        lambda c, o, u, run_inline=False: ORIGINAL_START(c, o, u, run_inline=True))
    db.campaigns.insert_one({"id": "cA", "org_id": two_orgs["org_a"], "name": "A campaign",
                             "website": "https://lens.example.com", "brief": BRIEF})
    return two_orgs


def test_job_runs_and_saves_candidates(client, db, offline):
    r = client.post("/campaigns/cA/discover", headers=offline["auth_a"])
    assert r.status_code == 202, r.text
    job = r.json()["job"]
    # run inline in tests, so the returned job may still say queued; read it back
    job = client.get(f"/campaigns/cA/jobs/{job['id']}", headers=offline["auth_a"]).json()["job"]
    assert job["status"] == "done", job
    assert job["progress"] == 100 and job["counts"]["found"] >= 1

    latest = client.get("/campaigns/cA/jobs/latest", headers=offline["auth_a"]).json()["job"]
    assert latest["id"] == job["id"]

    c = client.get("/campaigns/cA/candidates", headers=offline["auth_a"]).json()
    assert c["summary"]["total"] == job["counts"]["found"]
    relevant = [x for x in c["candidates"] if x.get("relevant")]
    assert relevant, "dry-run judge marks every other result relevant"
    # Relevant ones come first, and their evidence is a quote from the result
    assert c["candidates"][0]["relevant"] is True
    for x in relevant:
        assert x["evidence"] and x["evidence"].lower() in (x["snippet"] + " " + x["title"]).lower()
    assert db.lead_candidates.count_documents({"org_id": offline["org_a"]}) == c["summary"]["total"]


def test_confirm_imports_only_chosen_candidates(client, db, offline):
    job = client.post("/campaigns/cA/discover", headers=offline["auth_a"]).json()["job"]
    cands = client.get("/campaigns/cA/candidates", headers=offline["auth_a"]).json()["candidates"]
    pick = [cands[0]["id"]]
    r = client.post("/campaigns/cA/confirm", headers=offline["auth_a"],
                    json={"candidate_ids": pick, "job_id": job["id"]})
    assert r.status_code == 200 and r.json()["imported"] == 1
    lead = db.leads.find_one({"id": pick[0], "org_id": offline["org_a"]})
    assert lead and lead["campaign_id"] == "cA"
    # Imported candidates leave the review list
    left = client.get("/campaigns/cA/candidates", headers=offline["auth_a"]).json()["candidates"]
    assert pick[0] not in [x["id"] for x in left]
    # Confirming again finds nothing new
    again = client.post("/campaigns/cA/confirm", headers=offline["auth_a"], json={"candidate_ids": pick})
    assert again.status_code == 404


def test_other_org_cannot_see_or_import(client, offline):
    job = client.post("/campaigns/cA/discover", headers=offline["auth_a"]).json()["job"]
    cands = client.get("/campaigns/cA/candidates", headers=offline["auth_a"]).json()["candidates"]
    b = offline["auth_b"]
    assert client.get(f"/campaigns/cA/jobs/{job['id']}", headers=b).status_code == 404
    assert client.get("/campaigns/cA/jobs/latest", headers=b).status_code == 404
    assert client.get("/campaigns/cA/candidates", headers=b).status_code == 404
    assert client.post("/campaigns/cA/discover", headers=b).status_code == 404
    r = client.post("/campaigns/cA/confirm", headers=b, json={"candidate_ids": [cands[0]["id"]]})
    assert r.status_code == 404


def test_running_job_is_reused_not_duplicated(db, offline, monkeypatch):
    # Keep the job "queued": the worker does nothing
    monkeypatch.setattr(discovery_jobs, "run_discovery_job", lambda *a: None)
    camp = db.campaigns.find_one({"id": "cA"})
    j1 = ORIGINAL_START(camp, offline["org_a"], "u", run_inline=True)
    j2 = ORIGINAL_START(camp, offline["org_a"], "u", run_inline=True)
    assert j1["id"] == j2["id"] and j1["status"] == "queued"
    assert db.jobs.count_documents({"campaign_id": "cA"}) == 1


def test_stale_running_job_reports_failed(db, offline):
    from datetime import timedelta
    old = discovery_jobs._now() - timedelta(minutes=30)
    db.jobs.insert_one({"id": "old", "type": "discover", "org_id": offline["org_a"], "campaign_id": "cA",
                        "status": "running", "created_at": old, "updated_at": old})
    job = discovery_jobs.public_job(discovery_jobs.get_job("old", offline["org_a"]))
    assert job["status"] == "failed" and "restarted" in job["error"]


def test_judge_drops_evidence_not_in_result(monkeypatch):
    from app.services.llm.schemas import CandidateVerdicts
    monkeypatch.delenv("LLM_DRY_RUN", raising=False)
    calls = []

    def fake_run(task, system, user, schema, **kw):
        calls.append(user)
        n = user.count("TITLE:")
        return CandidateVerdicts.model_validate({"verdicts": [
            {"index": i, "relevant": True, "intent_score": 90,
             "evidence": "need a photographer" if i == 0 else "made up quote"} for i in range(n)]})
    monkeypatch.setattr(lead_judge, "run_task", fake_run)
    cands = [{"title": f"t{i}", "snippet": "we need a photographer soon", "url": f"https://x/{i}"} for i in range(12)]
    out = lead_judge.judge_candidates(BRIEF, cands)
    assert len(calls) == 2  # batches of 10
    assert len(out) == 12
    assert out[0]["evidence"] == "need a photographer"
    assert out[1]["evidence"] == ""
