"""Agent 3 - Job Scout.

Builds search queries from the target / recommended roles, pulls jobs from
the permitted job sources, then ranks them against the student profile with
FAISS semantic search + explicit skill overlap.
"""
from __future__ import annotations

import time

from ..tools.job_sources import search_jobs
from ..tools.skills_taxonomy import ROLES
from ..vector_store import VectorStore
from .state import CareerState, log_step, profile_to_text


def build_queries(state: CareerState) -> list[str]:
    attempts = state.get("search_attempts", 0)
    roles = [r["role"] for r in state.get("recommended_roles", [])]
    if state.get("target_role"):
        roles.insert(0, state["target_role"])
    roles = list(dict.fromkeys(roles))[:3]

    if attempts == 0:
        return [ROLES[r]["search"] if r in ROLES else r for r in roles] or ["software engineer fresher"]
    # Broadened retry: search by the student's strongest skills instead of role titles.
    skills = state.get("profile", {}).get("skills", [])[:3]
    return [f"{s} developer" for s in skills] + ["software engineer", "graduate engineer trainee"]


def rank_jobs(jobs: list[dict], profile: dict, top_k: int = 15) -> list[dict]:
    if not jobs:
        return []
    have = {s.lower() for s in profile.get("skills", [])}
    store = VectorStore().build(
        [f"{j['title']}\n{', '.join(j['skills'])}\n{j['description'][:1500]}" for j in jobs], jobs
    )
    hits = store.search(profile_to_text(profile), k=len(jobs))
    if not hits:
        return []
    best = max(max(s for _, s in hits), 1e-6)
    ranked = []
    for job, sim in hits:
        job_skills = job.get("skills", [])
        matched = [s for s in job_skills if s.lower() in have]
        missing = [s for s in job_skills if s.lower() not in have]
        skill_ratio = len(matched) / len(job_skills) if job_skills else 0.0
        semantic = max(sim, 0.0) / best
        ranked.append(
            {
                **job,
                "description": job["description"][:1200],
                "semantic_score": round(semantic, 3),
                "match_score": round(100 * (0.6 * skill_ratio + 0.4 * semantic)),
                "matched_skills": matched,
                "missing_skills": missing,
                "vector_backend": store.mode,
            }
        )
    ranked.sort(key=lambda j: -j["match_score"])
    return ranked[:top_k]


def job_scout_node(state: CareerState) -> dict:
    started = time.time()
    queries = build_queries(state)
    jobs, notes = search_jobs(queries, state.get("location") or "India")
    ranked = rank_jobs(jobs, state.get("profile", {}))
    attempt = state.get("search_attempts", 0) + 1
    msg = (f"Attempt {attempt}: searched {queries} -> {len(jobs)} jobs found, "
           f"top {len(ranked)} ranked with {'FAISS' if ranked else 'n/a'} ({'; '.join(notes)})")
    return {
        "search_queries": queries,
        "search_attempts": attempt,
        "jobs": ranked,
        "job_source_notes": notes,
        **log_step("Job Scout", msg, started, False),
    }


def route_after_job_search(state: CareerState) -> str:
    """Conditional edge: broaden the search once if nothing relevant was found."""
    if len(state.get("jobs", [])) < 3 and state.get("search_attempts", 0) < 2:
        return "retry"
    return "continue"
