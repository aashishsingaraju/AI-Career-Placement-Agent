"""Shared state passed between the agents in the LangGraph workflow."""
from __future__ import annotations

import operator
import time
from typing import Annotated, Any, TypedDict

from ..llm import llm


class CareerState(TypedDict, total=False):
    # ---- inputs
    resume_text: str
    resume_links: list[str]
    target_role: str | None
    location: str
    weeks: int
    hours_per_week: int
    # ---- produced by agents
    profile: dict                 # Resume Analyzer
    resume_score: dict            # Resume Analyzer (ATS-style review)
    recommended_roles: list[dict] # Role Recommender
    search_queries: list[str]     # Job Scout
    search_attempts: int          # Job Scout (loop counter)
    job_source_notes: list[str]   # Job Scout
    jobs: list[dict]              # Job Scout (ranked with FAISS)
    skill_gap: dict               # Skill Gap Analyst
    roadmap: dict                 # Roadmap Planner
    summary: str                  # Career Advisor
    # ---- trace (reducers append instead of overwrite)
    agent_log: Annotated[list[dict], operator.add]


def log_step(agent: str, message: str, started: float, used_llm: bool | None = None) -> dict:
    return {
        "agent_log": [
            {
                "agent": agent,
                "message": message,
                "mode": ("gemini" if used_llm else "rules") if used_llm is not None else llm.mode,
                "model": llm.last_model if used_llm else None,
                "seconds": round(time.time() - started, 2),
            }
        ]
    }


def profile_to_text(profile: dict) -> str:
    """Compact text representation of a student, used for embeddings & prompts."""
    parts = [
        profile.get("summary", ""),
        "Skills: " + ", ".join(profile.get("skills", [])),
        "Projects: " + " | ".join(
            f"{p.get('title', '')}: {p.get('description', '')[:200]} ({', '.join(p.get('technologies', []))})"
            for p in profile.get("projects", [])
        ),
        "Experience: " + " | ".join(str(e) for e in profile.get("experience", [])[:6]),
        "Education: " + " | ".join(e.get("degree", "") for e in profile.get("education", []) if isinstance(e, dict)),
    ]
    return "\n".join(p for p in parts if p.strip())


def as_list(value: Any) -> list:
    if value is None:
        return []
    return value if isinstance(value, list) else [value]
