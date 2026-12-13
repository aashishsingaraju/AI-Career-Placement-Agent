"""FastAPI backend for the AI Career & Placement Agent.

Run:  uvicorn backend.main:app --reload --port 8000
Docs: http://localhost:8000/docs
"""
from __future__ import annotations

import logging

from fastapi import FastAPI, File, Form, HTTPException, UploadFile
from fastapi.concurrency import run_in_threadpool
from fastapi.middleware.cors import CORSMiddleware
from pydantic import BaseModel, Field

from .agents.graph import run_career_pipeline
from .agents.interview_agent import build_report, create_interview_plan, interview_graph
from .agents.job_agent import rank_jobs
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
    version="1.0.0",
)
_origins = [o.strip() for o in settings.CORS_ORIGINS.split(",") if o.strip()] or ["*"]
app.add_middleware(CORSMiddleware, allow_origins=_origins, allow_methods=["*"], allow_headers=["*"])

RESULT_KEYS = ["profile", "resume_score", "recommended_roles", "search_queries", "job_source_notes",
               "jobs", "skill_gap", "roadmap", "summary", "agent_log"]


# ---------------------------------------------------------------- schemas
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


def _public(question: dict | None) -> dict | None:
    """Hide expected key points from the candidate while the interview is running."""
    if not question:
        return None
    return {k: question.get(k) for k in ("id", "type", "topic", "difficulty", "question", "is_followup")}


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


# ---------------------------------------------------------------- routes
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
    }


@app.get("/roles")
def roles() -> list[dict]:
    return [{"role": r, "description": i["description"], "required": i["required"], "preferred": i["preferred"]}
            for r, i in ROLES.items()]


@app.post("/analyze")
async def analyze(
    file: UploadFile = File(..., description="Resume PDF"),
    target_role: str | None = Form(None),
    location: str = Form("India"),
    weeks: int = Form(8),
    hours_per_week: int = Form(10),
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
        "filename": file.filename,
        "student_name": (result["profile"] or {}).get("name", ""),
        "target_role": (result["skill_gap"] or {}).get("target_role"),
        "inputs": {"target_role": target_role, "location": location, "weeks": weeks, "hours_per_week": hours_per_week},
        "resume_text": parsed["text"][:20000],
        "pages": parsed["pages"],
    }
    analysis_id = get_db().insert("analyses", doc)
    emit_event("analysis.completed", _analysis_summary(analysis_id, doc))
    return {"analysis_id": analysis_id, **result}


@app.get("/analyses")
def list_analyses(limit: int = 20) -> list[dict]:
    rows = get_db().list("analyses", limit=limit, fields=["student_name", "target_role", "filename", "created_at"])
    return [{"analysis_id": r.pop("_id"), **r} for r in rows]


@app.get("/analyses/{analysis_id}")
def get_analysis(analysis_id: str) -> dict:
    doc = get_db().get("analyses", analysis_id)
    if not doc:
        raise HTTPException(404, "Analysis not found")
    doc.pop("resume_text", None)
    return {"analysis_id": doc.pop("_id"), **doc}


@app.post("/jobs/search")
def jobs_search(req: JobSearchRequest) -> dict:
    jobs, notes = search_jobs([req.query], req.location)
    profile = {"skills": req.skills or extract_skills(req.query), "summary": req.query}
    return {"jobs": rank_jobs(jobs, profile, top_k=20), "notes": notes}


@app.post("/interview/start")
def interview_start(req: InterviewStartRequest) -> dict:
    analysis = get_db().get("analyses", req.analysis_id)
    if not analysis:
        raise HTTPException(404, "Analysis not found - analyse a resume first")
    role = req.role or (analysis.get("skill_gap") or {}).get("target_role") or "Software Development Engineer"
    plan = create_interview_plan(analysis.get("profile") or {}, role, req.num_questions, req.mode)
    current, remaining = plan[0], plan[1:]
    session = {
        "analysis_id": req.analysis_id, "role": role, "mode": req.mode,
        "plan": remaining, "current": current, "history": [], "followups_used": 0,
        "done": False, "report": None, "total_questions": len(plan),
    }
    interview_id = get_db().insert("interviews", session)
    return {"interview_id": interview_id, "role": role, "total_questions": len(plan), "question": _public(current)}


@app.post("/interview/{interview_id}/answer")
def interview_answer(interview_id: str, req: AnswerRequest) -> dict:
    db = get_db()
    session = db.get("interviews", interview_id)
    if not session:
        raise HTTPException(404, "Interview not found")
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
        emit_event("interview.completed", _interview_summary(interview_id, {**session, **update}, update["report"]))
    return {
        "evaluation": out["evaluation"],
        "next_question": _public(out.get("next_question")),
        "done": update["done"],
        "report": update["report"],
        "answered": len(update["history"]),
    }


@app.post("/interview/{interview_id}/finish")
def interview_finish(interview_id: str) -> dict:
    """End early and get a report for the questions answered so far."""
    db = get_db()
    session = db.get("interviews", interview_id)
    if not session:
        raise HTTPException(404, "Interview not found")
    report = build_report(session["history"], session["role"])
    db.update("interviews", interview_id, {"done": True, "report": report})
    emit_event("interview.completed", _interview_summary(interview_id, session, report))
    return {"done": True, "report": report}


@app.get("/interview/{interview_id}")
def interview_get(interview_id: str) -> dict:
    session = get_db().get("interviews", interview_id)
    if not session:
        raise HTTPException(404, "Interview not found")
    session["current"] = _public(session.get("current"))
    session.pop("plan", None)
    return {"interview_id": session.pop("_id"), **session}
