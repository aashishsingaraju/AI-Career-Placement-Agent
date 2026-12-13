"""Agent 4 - Skill Gap Analyst.

Combines two signals of industry demand:
  1. the role profile's required / preferred skills, and
  2. how often each skill appears in the best-matching live job descriptions,
then compares them with the student's skills to produce a prioritised gap list.
"""
from __future__ import annotations

import time
from collections import Counter

from ..llm import llm
from ..tools.skills_taxonomy import ROLES, requirement_label, requirement_met, requirement_options, skill_category
from .state import CareerState, as_list, log_step

PROMPT = """You are a placement mentor. A student targets the role "{role}".
Skills they HAVE that the industry wants: {matched}
Skills they are MISSING (ordered by industry demand): {missing}
Their projects: {projects}

Return ONLY JSON:
{{
  "summary": "3-4 sentence honest assessment of readiness for the role",
  "strengths": [str],                         // 3-4 strengths
  "gap_reasons": {{"<missing skill>": "why it matters for this role, 1 sentence"}},
  "resume_improvements": [str]                // 3-5 role-specific resume edits
}}
"""


def analyse_gap(skills: list[str], role: str, jobs: list[dict]) -> dict:
    have = set(skills)
    have_low = {s.lower() for s in have}
    info = ROLES.get(role, {"required": [], "preferred": []})
    top_jobs = jobs[:10]
    freq = Counter(s for j in top_jobs for s in set(j.get("skills", [])))
    n_jobs = max(len(top_jobs), 1)

    demand: dict[str, dict] = {}
    for req in info["required"]:
        demand[req] = {"importance": 0.6, "level": "required"}
    for pref in info["preferred"]:
        demand.setdefault(pref, {"importance": 0.25, "level": "preferred"})
    for skill, count in freq.items():
        if skill_category(skill) == "Soft Skills":
            continue
        # Skip skills already covered by an any-of requirement (e.g. "Java|C++|Python").
        covering = next((k for k in demand if skill in requirement_options(k)), None)
        key = covering or skill
        entry = demand.setdefault(key, {"importance": 0.0, "level": "in job posts"})
        entry["importance"] += 0.4 * count / n_jobs
        entry["jobs"] = entry.get("jobs", 0) + count

    matched, missing = [], []
    for req, d in demand.items():
        item = {
            "skill": requirement_label(req),
            "primary": next((o for o in requirement_options(req) if o.lower() in have_low), requirement_options(req)[0]),
            "importance": round(min(d["importance"], 1.0), 2),
            "level": d["level"],
            "demand_in_jobs": d.get("jobs", 0),
        }
        (matched if requirement_met(req, have) else missing).append(item)

    # Only keep job-post-only skills if they are reasonably common.
    missing = [m for m in missing if m["level"] != "in job posts" or m["demand_in_jobs"] >= 2]
    matched.sort(key=lambda x: -x["importance"])
    missing.sort(key=lambda x: -x["importance"])
    for m in missing:
        m["priority"] = "High" if m["importance"] >= 0.6 else "Medium" if m["importance"] >= 0.3 else "Low"
        m["reason"] = ""

    total = sum(x["importance"] for x in matched + missing) or 1.0
    match_percent = round(100 * sum(x["importance"] for x in matched) / total)
    return {
        "target_role": role,
        "match_percent": match_percent,
        "matched_skills": matched,
        "missing_skills": missing,
        "jobs_analysed": len(top_jobs),
    }


def skill_gap_node(state: CareerState) -> dict:
    started = time.time()
    profile = state.get("profile", {})
    roles = state.get("recommended_roles", [])
    role = state.get("target_role") or (roles[0]["role"] if roles else "Software Development Engineer")

    gap = analyse_gap(profile.get("skills", []), role, state.get("jobs", []))
    used_llm = False
    if llm.available:
        ai = llm.generate_json(
            PROMPT.format(
                role=role,
                matched=", ".join(m["skill"] for m in gap["matched_skills"]) or "none",
                missing=", ".join(m["skill"] for m in gap["missing_skills"][:12]) or "none",
                projects="; ".join(p.get("title", "") for p in profile.get("projects", []) if isinstance(p, dict)) or "none",
            )
        )
        if isinstance(ai, dict):
            used_llm = True
            gap["summary"] = str(ai.get("summary", ""))
            gap["strengths"] = [str(s) for s in as_list(ai.get("strengths"))]
            gap["resume_improvements"] = [str(s) for s in as_list(ai.get("resume_improvements"))]
            reasons = ai.get("gap_reasons") or {}
            if isinstance(reasons, dict):
                low = {k.lower(): v for k, v in reasons.items()}
                for m in gap["missing_skills"]:
                    m["reason"] = str(low.get(m["skill"].lower()) or low.get(m["primary"].lower()) or "")

    if not gap.get("summary"):
        high = [m["skill"] for m in gap["missing_skills"] if m["priority"] == "High"]
        gap["summary"] = (
            f"You match about {gap['match_percent']}% of what employers ask for in {role} roles. "
            + (f"Your strongest assets are {', '.join(m['skill'] for m in gap['matched_skills'][:3])}. " if gap["matched_skills"] else "")
            + (f"Focus first on: {', '.join(high[:4])}." if high else "Your core skills are covered - deepen them with projects.")
        )
        gap["strengths"] = [f"Hands-on with {m['skill']}" for m in gap["matched_skills"][:4]]
        gap["resume_improvements"] = [
            f"Mention {m['skill']} explicitly in a project bullet once you have used it." for m in gap["missing_skills"][:3]
        ]
    for m in gap["missing_skills"]:
        if not m["reason"]:
            where = f"appears in {m['demand_in_jobs']} of the top {gap['jobs_analysed']} matching jobs" if m["demand_in_jobs"] else "is part of the standard role profile"
            m["reason"] = f"{m['skill']} is {m['level']} for {role} and {where}."

    msg = f"{role}: {gap['match_percent']}% match, {len(gap['missing_skills'])} gaps ({sum(m['priority'] == 'High' for m in gap['missing_skills'])} high priority)"
    return {"skill_gap": gap, **log_step("Skill Gap Analyst", msg, started, used_llm)}
