"""Agent 6 - Career Advisor (final summariser).

Reads everything the other agents produced and writes a short, motivating,
action-oriented summary for the student.
"""
from __future__ import annotations

import time

from ..llm import llm
from .state import CareerState, log_step

PROMPT = """You are a friendly placement mentor. Write a concise report (max 150 words,
Markdown, use 3-5 bullet points) for the student based on this analysis.
Mention their best-fit role, match %, top 3 skills to learn, the top matching job,
and one concrete next step for this week.

Name: {name}
Resume score: {ats}/100
Recommended roles: {roles}
Target role: {role} (match {match}%)
Top gaps: {gaps}
Top job: {job}
"""


def career_advisor_node(state: CareerState) -> dict:
    started = time.time()
    profile = state.get("profile", {})
    gap = state.get("skill_gap", {})
    roles = state.get("recommended_roles", [])
    jobs = state.get("jobs", [])
    gaps = [m["skill"] for m in gap.get("missing_skills", [])[:3]]
    top_job = f"{jobs[0]['title']} at {jobs[0]['company']} ({jobs[0]['match_score']}% match)" if jobs else "none found"
    ats = state.get("resume_score", {}).get("score", 0)

    summary = None
    if llm.available:
        summary = llm.generate(
            PROMPT.format(
                name=profile.get("name") or "Student", ats=ats,
                roles=", ".join(f"{r['role']} {r['fit_score']}%" for r in roles),
                role=gap.get("target_role"), match=gap.get("match_percent"),
                gaps=", ".join(gaps) or "none", job=top_job,
            ),
            temperature=0.6,
        )
    used_llm = bool(summary)
    if not summary:
        name = (profile.get("name") or "there").split()[0]
        summary = "\n".join([
            f"Hi {name}! Here is your placement snapshot:",
            "",
            f"- **Best-fit role:** {gap.get('target_role')} - you match **{gap.get('match_percent', 0)}%** of industry requirements.",
            f"- **Resume score:** {ats}/100 - see the Resume tab for quick fixes.",
            f"- **Learn next:** {', '.join(gaps) or 'deepen your existing skills'}.",
            f"- **Top matching job:** {top_job}.",
            f"- **This week:** start Week 1 of your roadmap and take one mock interview.",
        ])
    return {"summary": summary.strip(), **log_step("Career Advisor", "Wrote final summary", started, used_llm)}
