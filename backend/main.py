"""FastAPI backend for the AI Career & Placement Agent.

Run:  uvicorn backend.main:app --reload --port 8000
Docs: http://localhost:8000/docs
"""
from __future__ import annotations

import hmac
import logging
from datetime import datetime, timedelta, timezone

from fastapi import Depends, FastAPI, File, Form, Header, HTTPException, UploadFile
from fastapi.concurrency import run_in_threadpool
from fastapi.middleware.cors import CORSMiddleware
from pydantic import BaseModel, EmailStr, Field

from .agents.graph import run_career_pipeline
from .agents.interview_agent import build_report, create_interview_plan, interview_graph
from .agents.job_agent import rank_jobs
from .auth import create_token, get_current_user, hash_password, public_user, verify_password
from .config import settings
from .database import get_db
from .events import emit_event
from .llm import llm
from .tools.job_sources import enabled_sources, search_jobs
from .tools.pdf_parser import extract_text_from_pdf
from .tools.skills_taxonomy import ROLES, extract_skills
from .vector_store import VECTOR_BACKEND

logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s: %(message)s")

app = FastAPI(
    title="AI Career & Placement Agent",
    description="Multi-agent (LangGraph + Gemini) placement-preparation system.",
    version="1.1.0",
)
_origins = [o.strip() for o in settings.CORS_ORIGINS.split(",") if o.strip()] or ["*"]
app.add_middleware(CORSMiddleware, allow_origins=_origins, allow_methods=["*"], allow_headers=["*"])

RESULT_KEYS = ["profile", "resume_score", "recommended_roles", "search_queries", "job_source_notes",
               "jobs", "skill_gap", "roadmap", "summary", "agent_log"]


# ---------------------------------------------------------------- schemas
class RegisterRequest(BaseModel):
    name: str = Field(..., min_length=1, max_length=80)
    email: EmailStr
    password: str = Field(..., min_length=8, max_length=72)


class LoginRequest(BaseModel):
    email: EmailStr
    password: str = Field(..., min_length=1, max_length=72)


class JobSearchRequest(BaseModel):
    query: str = Field(..., min_length=2, examples=["machine learning engineer"])
    location: str = "India"
    skills: list[str] = []


class InterviewStartRequest(BaseModel):
    analysis_id: str
    role: str | None = None
    num_questions: int = Field(6, ge=3, le=15)
    mode: str = Field("mixed", pattern="^(mixed|technical|hr)$")


class AnswerRequest(BaseModel):
    answer: str = Field(..., min_length=1, max_length=6000)


# ---------------------------------------------------------------- helpers
def _public(question: dict | None) -> dict | None:
    """Hide expected key points from the candidate while the interview is running."""
    if not question:
        return None
    return {k: question.get(k) for k in ("id", "type", "topic", "difficulty", "question", "is_followup")}


def _owned(collection: str, doc_id: str, user: dict, what: str) -> dict:
    """Load a document that belongs to the signed-in user, else 404 (never reveal other users' data)."""
    doc = get_db().get(collection, doc_id)
    if not doc or doc.get("user_id") != user["_id"]:
        raise HTTPException(404, f"{what} not found")
    return doc


def _analysis_summary(analysis_id: str, doc: dict) -> dict:
    """Compact, mail-friendly summary of an analysis for the n8n event."""
    gap = doc.get("skill_gap") or {}
    score = doc.get("resume_score") or {}
    return {
        "analysis_id": analysis_id,
        "student_name": doc.get("student_name"),
        "target_role": doc.get("target_role"),
        "resume_score": score.get("score") if isinstance(score, dict) else score,
        "match_percent": gap.get("match_percent"),
        "missing_skills": [s.get("skill", s) if isinstance(s, dict) else s for s in (gap.get("missing_skills") or [])][:8],
        "recommended_roles": [r.get("role", r) if isinstance(r, dict) else r for r in (doc.get("recommended_roles") or [])][:3],
        "top_jobs": [{"title": j.get("title"), "company": j.get("company"), "url": j.get("url")}
                     for j in (doc.get("jobs") or [])[:5]],
        "summary": doc.get("summary"),
    }


def _interview_summary(interview_id: str, session: dict, report: dict | None) -> dict:
    return {
        "interview_id": interview_id,
        "analysis_id": session.get("analysis_id"),
        "role": session.get("role"),
        "answered": len(session.get("history") or []),
        "report": report,
    }


# ---------------------------------------------------------------- general
@app.get("/health")
def health() -> dict:
    return {
        "status": "ok",
        "llm": llm.mode,
        "model": (llm.last_model or settings.GEMINI_MODEL) if llm.available else None,
        "models": llm.models if llm.available else [],
        "database": get_db().backend,
        "vector_search": VECTOR_BACKEND,
        "job_sources": enabled_sources(),
        "automation": "n8n" if settings.N8N_WEBHOOK_URL else "off",
    }


@app.get("/roles")
def roles() -> list[dict]:
    return [{"role": r, "description": i["description"], "required": i["required"], "preferred": i["preferred"]}
            for r, i in ROLES.items()]


# ---------------------------------------------------------------- sign-in
@app.post("/auth/register", status_code=201)
def register(req: RegisterRequest) -> dict:
    db = get_db()
    email = req.email.strip().lower()
    if db.find_one("users", {"email": email}):
        raise HTTPException(409, "An account with this email already exists - please log in")
    try:
        user_id = db.insert("users", {"name": req.name.strip(), "email": email,
                                      "password_hash": hash_password(req.password)})
    except Exception as exc:  # unique index race in MongoDB
        raise HTTPException(409, "An account with this email already exists - please log in") from exc
    user = db.get("users", user_id)
    emit_event("user.registered", {"name": user["name"]}, user=public_user(user))
    return {"token": create_token(user_id), "user": public_user(user)}


@app.post("/auth/login")
def login(req: LoginRequest) -> dict:
    user = get_db().find_one("users", {"email": req.email.strip().lower()})
    if not user or not verify_password(req.password, user.get("password_hash", "")):
        raise HTTPException(401, "Wrong email or password")
    return {"token": create_token(user["_id"]), "user": public_user(user)}


@app.get("/auth/me")
def me(user: dict = Depends(get_current_user)) -> dict:
    return public_user(user)


# ---------------------------------------------------------------- analysis
@app.post("/analyze")
async def analyze(
    file: UploadFile = File(..., description="Resume PDF"),
    target_role: str | None = Form(None),
    location: str = Form("India"),
    weeks: int = Form(8),
    hours_per_week: int = Form(10),
    user: dict = Depends(get_current_user),
) -> dict:
    data = await file.read()
    if len(data) > settings.MAX_UPLOAD_MB * 1024 * 1024:
        raise HTTPException(413, f"File larger than {settings.MAX_UPLOAD_MB} MB")
    if not data.startswith(b"%PDF"):
        raise HTTPException(400, "Please upload a PDF file")
    try:
        parsed = extract_text_from_pdf(data)
    except Exception as exc:
        raise HTTPException(400, f"Could not read PDF: {exc}") from exc
    if len(parsed["text"].strip()) < 100:
        raise HTTPException(422, "Very little text found. Is this a scanned image PDF? Please upload a text-based PDF.")
    if target_role and target_role not in ROLES:
        target_role = None

    state = await run_in_threadpool(
        run_career_pipeline, parsed["text"], parsed["links"], target_role, location, weeks, hours_per_week
    )
    result = {k: state.get(k) for k in RESULT_KEYS}
    doc = {
        **result,
        "user_id": user["_id"],
        "filename": file.filename,
        "student_name": (result["profile"] or {}).get("name", ""),
        "target_role": (result["skill_gap"] or {}).get("target_role"),
        "inputs": {"target_role": target_role, "location": location, "weeks": weeks, "hours_per_week": hours_per_week},
        "resume_text": parsed["text"][:20000],
        "pages": parsed["pages"],
    }
    analysis_id = get_db().insert("analyses", doc)
    emit_event("analysis.completed", _analysis_summary(analysis_id, doc), user=public_user(user))
    return {"analysis_id": analysis_id, **result}


@app.get("/analyses")
def list_analyses(limit: int = 20, user: dict = Depends(get_current_user)) -> list[dict]:
    rows = get_db().list("analyses", limit=limit, where={"user_id": user["_id"]},
                         fields=["student_name", "target_role", "filename", "created_at"])
    return [{"analysis_id": r.pop("_id"), **r} for r in rows]


@app.get("/analyses/{analysis_id}")
def get_analysis(analysis_id: str, user: dict = Depends(get_current_user)) -> dict:
    doc = _owned("analyses", analysis_id, user, "Analysis")
    doc.pop("resume_text", None)
    doc.pop("user_id", None)
    return {"analysis_id": doc.pop("_id"), **doc}


@app.post("/jobs/search")
def jobs_search(req: JobSearchRequest, user: dict = Depends(get_current_user)) -> dict:
    jobs, notes = search_jobs([req.query], req.location)
    profile = {"skills": req.skills or extract_skills(req.query), "summary": req.query}
    return {"jobs": rank_jobs(jobs, profile, top_k=20), "notes": notes}


# ---------------------------------------------------------------- interview
@app.post("/interview/start")
def interview_start(req: InterviewStartRequest, user: dict = Depends(get_current_user)) -> dict:
    analysis = get_db().get("analyses", req.analysis_id)
    if not analysis or analysis.get("user_id") != user["_id"]:
        raise HTTPException(404, "Analysis not found - analyse a resume first")
    role = req.role or (analysis.get("skill_gap") or {}).get("target_role") or "Software Development Engineer"
    plan = create_interview_plan(analysis.get("profile") or {}, role, req.num_questions, req.mode)
    current, remaining = plan[0], plan[1:]
    session = {
        "user_id": user["_id"], "analysis_id": req.analysis_id, "role": role, "mode": req.mode,
        "plan": remaining, "current": current, "history": [], "followups_used": 0,
        "done": False, "report": None, "total_questions": len(plan),
    }
    interview_id = get_db().insert("interviews", session)
    return {"interview_id": interview_id, "role": role, "total_questions": len(plan), "question": _public(current)}


@app.post("/interview/{interview_id}/answer")
def interview_answer(interview_id: str, req: AnswerRequest, user: dict = Depends(get_current_user)) -> dict:
    db = get_db()
    session = _owned("interviews", interview_id, user, "Interview")
    if session.get("done"):
        raise HTTPException(400, "Interview already finished")

    out = interview_graph.invoke({
        "role": session["role"], "plan": session["plan"], "current": session["current"],
        "answer": req.answer, "history": session["history"], "followups_used": session["followups_used"],
    })
    update = {
        "plan": out.get("plan", session["plan"]),
        "history": out["history"],
        "followups_used": out.get("followups_used", session["followups_used"]),
        "current": out.get("next_question") or session["current"],
        "done": out.get("done", False),
        "report": out.get("report"),
    }
    db.update("interviews", interview_id, update)
    if update["done"]:
        emit_event("interview.completed", _interview_summary(interview_id, {**session, **update}, update["report"]),
                   user=public_user(user))
    return {
        "evaluation": out["evaluation"],
        "next_question": _public(out.get("next_question")),
        "done": update["done"],
        "report": update["report"],
        "answered": len(update["history"]),
    }


@app.post("/interview/{interview_id}/finish")
def interview_finish(interview_id: str, user: dict = Depends(get_current_user)) -> dict:
    """End early and get a report for the questions answered so far."""
    db = get_db()
    session = _owned("interviews", interview_id, user, "Interview")
    if session.get("done") and session.get("report"):
        return {"done": True, "report": session["report"]}
    report = build_report(session["history"], session["role"])
    db.update("interviews", interview_id, {"done": True, "report": report})
    emit_event("interview.completed", _interview_summary(interview_id, session, report), user=public_user(user))
    return {"done": True, "report": report}


@app.get("/interview/{interview_id}")
def interview_get(interview_id: str, user: dict = Depends(get_current_user)) -> dict:
    session = _owned("interviews", interview_id, user, "Interview")
    session["current"] = _public(session.get("current"))
    session.pop("plan", None)
    session.pop("user_id", None)
    return {"interview_id": session.pop("_id"), **session}


# ---------------------------------------------------------------- reports (for n8n)
@app.get("/reports/weekly")
def weekly_report(days: int = 7, x_webhook_secret: str | None = Header(None)) -> dict:
    """Per-user activity for the last `days` days. Called by the n8n weekly-digest workflow.

    Protected by the shared N8N_WEBHOOK_SECRET (header X-Webhook-Secret), not by user login.
    """
    if not settings.N8N_WEBHOOK_SECRET:
        raise HTTPException(503, "Weekly reports are disabled - set N8N_WEBHOOK_SECRET")
    if not x_webhook_secret or not hmac.compare_digest(x_webhook_secret, settings.N8N_WEBHOOK_SECRET):
        raise HTTPException(401, "Invalid webhook secret")

    db = get_db()
    end = datetime.now(timezone.utc)
    start = end - timedelta(days=max(1, min(days, 31)))
    since = start.isoformat()
    users = []
    for user in db.list("users", limit=0, fields=["name", "email", "created_at"]):
        analyses = [a for a in db.list("analyses", limit=0, where={"user_id": user["_id"]},
                                       fields=["created_at", "target_role", "skill_gap", "resume_score"])
                    if a.get("created_at", "") >= since]
        interviews = [i for i in db.list("interviews", limit=0, where={"user_id": user["_id"]},
                                         fields=["created_at", "role", "done", "report"])
                      if i.get("created_at", "") >= since]
        if not analyses and not interviews:
            continue
        reports = [i["report"] for i in interviews if i.get("done") and i.get("report")]
        latest = analyses[0] if analyses else None
        weak = sorted({t for r in reports for t in (r.get("weak_topics") or [])})
        users.append({
            "user": public_user(user),
            "analyses": len(analyses),
            "interviews_completed": len(reports),
            "latest_target_role": latest.get("target_role") if latest else None,
            "latest_match_percent": ((latest or {}).get("skill_gap") or {}).get("match_percent"),
            "latest_resume_score": ((latest or {}).get("resume_score") or {}).get("score"),
            "average_interview_score": round(sum(r.get("overall_score", 0) for r in reports) / len(reports)) if reports else None,
            "weak_topics": weak[:6],
        })
    return {"period_start": since, "period_end": end.isoformat(), "users": users}
