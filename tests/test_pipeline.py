from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from make_sample_resume import build_pdf

from backend.main import app
from backend.tools.pdf_parser import extract_text_from_pdf, rule_based_extract
from backend.tools.skills_taxonomy import extract_skills, normalize_skill


@pytest.fixture(scope="session")
def resume_bytes(tmp_path_factory) -> bytes:
    path = build_pdf(tmp_path_factory.mktemp("cv") / "resume.pdf")
    return Path(path).read_bytes()


@pytest.fixture(scope="session")
def client():
    return TestClient(app)


def test_skill_extraction():
    skills = extract_skills("Worked with ReactJS, node.js, scikit learn, C/C++ and Java; not JavaScript-only.")
    assert {"React", "Node.js", "Scikit-learn", "C", "C++", "Java", "JavaScript"} <= set(skills)
    assert normalize_skill("sklearn") == "Scikit-learn"
    assert "Java" not in extract_skills("I love JavaScript")


def test_pdf_parsing(resume_bytes):
    parsed = extract_text_from_pdf(resume_bytes)
    profile = rule_based_extract(parsed["text"], parsed["links"])
    assert profile["email"] == "arjun.mehta.demo@example.com"
    assert "Python" in profile["skills"]
    assert len(profile["projects"]) >= 2
    assert profile["education"]


def test_full_analysis_and_interview(client, resume_bytes):
    assert client.get("/health").json()["status"] == "ok"

    res = client.post("/analyze", files={"file": ("cv.pdf", resume_bytes, "application/pdf")},
                      data={"weeks": 6, "hours_per_week": 10})
    assert res.status_code == 200, res.text
    data = res.json()
    for key in ["profile", "resume_score", "recommended_roles", "jobs", "skill_gap", "roadmap", "summary"]:
        assert data[key], key
    assert [s["agent"] for s in data["agent_log"]][:2] == ["Resume Analyzer", "Role Recommender"]
    assert data["recommended_roles"][0]["role"] in {"Machine Learning Engineer", "Data Scientist", "Data Analyst", "AI / GenAI Engineer"}
    assert len(data["roadmap"]["weeks"]) == 6
    assert all(w["resources"] for w in data["roadmap"]["weeks"])
    assert 0 <= data["skill_gap"]["match_percent"] <= 100

    # History endpoint
    assert client.get(f"/analyses/{data['analysis_id']}").status_code == 200

    # Mock interview: weak answer -> adaptive follow-up, then finish
    start = client.post("/interview/start", json={"analysis_id": data["analysis_id"], "num_questions": 3, "mode": "technical"}).json()
    assert start["question"]["question"]
    iid = start["interview_id"]
    r1 = client.post(f"/interview/{iid}/answer", json={"answer": "I don't know"}).json()
    assert r1["evaluation"]["score"] <= 2
    assert r1["next_question"]["is_followup"] is True
    done = False
    for _ in range(10):
        r = client.post(f"/interview/{iid}/answer", json={
            "answer": "The model memorises training data so I use cross validation, regularization like L1 and L2, "
                      "dropout, early stopping and more data augmentation to improve generalisation. " * 2})
        if r.json()["done"]:
            done = True
            assert r.json()["report"]["overall_score"] > 0
            break
    assert done


def test_rejects_non_pdf(client):
    res = client.post("/analyze", files={"file": ("x.txt", b"hello", "text/plain")})
    assert res.status_code == 400
