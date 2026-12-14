"""Sign-in, per-user privacy and the n8n weekly report endpoint."""
from pathlib import Path

import pytest
from make_sample_resume import build_pdf

from backend import main
from backend.config import settings


@pytest.fixture(scope="module")
def resume(tmp_path_factory) -> bytes:
    return Path(build_pdf(tmp_path_factory.mktemp("cv") / "r.pdf")).read_bytes()


def test_register_login_me(client):
    body = {"name": "Asha", "email": "Asha.Test@Example.com", "password": "password123"}
    r = client.post("/auth/register", json=body)
    assert r.status_code == 201
    assert r.json()["user"]["email"] == "asha.test@example.com"      # stored lower-case
    assert "password" not in str(r.json())

    assert client.post("/auth/register", json=body).status_code == 409   # duplicate
    assert client.post("/auth/login", json={"email": body["email"], "password": "wrong-pass"}).status_code == 401

    tok = client.post("/auth/login", json={"email": "asha.test@example.com", "password": "password123"}).json()["token"]
    me = client.get("/auth/me", headers={"Authorization": f"Bearer {tok}"})
    assert me.status_code == 200 and me.json()["name"] == "Asha"


def test_validation(client):
    assert client.post("/auth/register", json={"name": "x", "email": "not-an-email", "password": "password123"}).status_code == 422
    assert client.post("/auth/register", json={"name": "x", "email": "a@b.com", "password": "short"}).status_code == 422


def test_protected_routes_need_token(client):
    assert client.get("/analyses").status_code == 401
    assert client.get("/auth/me", headers={"Authorization": "Bearer garbage"}).status_code == 401
    assert client.post("/jobs/search", json={"query": "python developer"}).status_code == 401
    assert client.get("/health").status_code == 200        # public
    assert client.get("/roles").status_code == 200         # public


def test_users_cannot_see_each_others_data(client, make_user, resume):
    h_a, _ = make_user("A")
    h_b, _ = make_user("B")
    aid = client.post("/analyze", files={"file": ("cv.pdf", resume, "application/pdf")}, headers=h_a).json()["analysis_id"]

    assert [x["analysis_id"] for x in client.get("/analyses", headers=h_a).json()] == [aid]
    assert client.get("/analyses", headers=h_b).json() == []
    assert client.get(f"/analyses/{aid}", headers=h_b).status_code == 404
    assert client.post("/interview/start", json={"analysis_id": aid}, headers=h_b).status_code == 404

    iid = client.post("/interview/start", json={"analysis_id": aid, "num_questions": 3}, headers=h_a).json()["interview_id"]
    assert client.get(f"/interview/{iid}", headers=h_b).status_code == 404
    assert client.post(f"/interview/{iid}/answer", json={"answer": "hi"}, headers=h_b).status_code == 404
    assert client.get(f"/interview/{iid}", headers=h_a).status_code == 200


def test_events_carry_the_user(client, make_user, resume, monkeypatch):
    sent = []
    monkeypatch.setattr(main, "emit_event", lambda event, data, user=None: sent.append((event, data, user)))
    h, user = make_user("Ravi")
    client.post("/analyze", files={"file": ("cv.pdf", resume, "application/pdf")}, headers=h)
    event, data, who = sent[-1]
    assert event == "analysis.completed"
    assert who == user and who["email"].endswith("@example.com")
    assert data["top_jobs"] and "match_percent" in data


def test_weekly_report(client, make_user, resume, monkeypatch):
    monkeypatch.setattr(settings, "N8N_WEBHOOK_SECRET", "digest-secret")
    h, user = make_user("Weekly")
    aid = client.post("/analyze", files={"file": ("cv.pdf", resume, "application/pdf")}, headers=h).json()["analysis_id"]
    iid = client.post("/interview/start", json={"analysis_id": aid, "num_questions": 3}, headers=h).json()["interview_id"]
    client.post(f"/interview/{iid}/answer", json={"answer": "I used Python and pandas to clean data."}, headers=h)
    client.post(f"/interview/{iid}/finish", headers=h)

    assert client.get("/reports/weekly").status_code == 401
    assert client.get("/reports/weekly", headers={"X-Webhook-Secret": "nope"}).status_code == 401
    rep = client.get("/reports/weekly", headers={"X-Webhook-Secret": "digest-secret"}).json()
    mine = [u for u in rep["users"] if u["user"]["id"] == user["id"]][0]
    assert mine["analyses"] == 1 and mine["interviews_completed"] == 1
    assert mine["latest_match_percent"] is not None and mine["average_interview_score"] is not None


def test_weekly_report_disabled_without_secret(client, monkeypatch):
    monkeypatch.setattr(settings, "N8N_WEBHOOK_SECRET", "")
    assert client.get("/reports/weekly", headers={"X-Webhook-Secret": "x"}).status_code == 503
