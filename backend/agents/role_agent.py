"""Agent 2 - Role Recommender.

Scores the student against industry role profiles (transparent weighted
skill overlap) and asks Gemini to re-rank and explain the best-fit roles.
"""
from __future__ import annotations

import time

from ..llm import llm
from ..tools.skills_taxonomy import ROLES, requirement_label, requirement_met
from .state import CareerState, as_list, log_step, profile_to_text


def score_roles(skills: list[str], resume_text: str = "") -> list[dict]:
    have = set(skills)
    text = resume_text.lower()
    results = []
    for role, info in ROLES.items():
        req, pref = info["required"], info["preferred"]
        req_hit = [r for r in req if requirement_met(r, have)]
        pref_hit = [p for p in pref if requirement_met(p, have)]
        score = (2 * len(req_hit) + len(pref_hit)) / (2 * len(req) + len(pref))
        # Small boost if the resume talks about the role's domain (projects / interests).
        domain_words = [w for w in info["search"].split() if w not in {"engineer", "developer", "fresher", "analyst"}]
        if any(w in text for w in domain_words):
            score += 0.05
        results.append(
            {
                "role": role,
                "fit_score": round(min(score, 1.0) * 100),
                "description": info["description"],
                "matching_skills": [requirement_label(r) for r in req_hit + pref_hit],
                "missing_key_skills": [requirement_label(r) for r in req if r not in req_hit],
                "reason": "",
                "roadmap_url": info["roadmap"],
            }
        )
    results.sort(key=lambda r: -r["fit_score"])
    return results


PROMPT = """You are a placement mentor. Based on the student profile and the
rule-based role-fit scores, choose the 4 most suitable job roles for this student.
You may adjust scores by up to +/-15 points using evidence from projects and
experience. Return ONLY JSON:
[{{"role": str, "fit_score": int (0-100), "reason": "2 sentences citing evidence from the resume"}}]

Use role names exactly as given in the candidate list.

STUDENT PROFILE:
{profile}

CANDIDATE ROLES (rule-based):
{candidates}
"""


def role_recommender_node(state: CareerState) -> dict:
    started = time.time()
    profile = state.get("profile", {})
    scored = score_roles(profile.get("skills", []), state.get("resume_text", ""))
    top = scored[:6]
    used_llm = False

    if llm.available:
        candidates = "\n".join(
            f"- {r['role']}: {r['fit_score']}% (has: {', '.join(r['matching_skills'][:8])}; missing: {', '.join(r['missing_key_skills'][:6])})"
            for r in top
        )
        ai = llm.generate_json(PROMPT.format(profile=profile_to_text(profile)[:6000], candidates=candidates))
        by_name = {r["role"]: r for r in scored}
        if isinstance(ai, list):
            reranked = []
            for item in as_list(ai):
                if isinstance(item, dict) and item.get("role") in by_name:
                    r = dict(by_name[item["role"]])
                    try:
                        r["fit_score"] = max(0, min(100, int(item.get("fit_score", r["fit_score"]))))
                    except (TypeError, ValueError):
                        pass
                    r["reason"] = str(item.get("reason", ""))
                    reranked.append(r)
            if reranked:
                top = sorted(reranked, key=lambda r: -r["fit_score"])
                used_llm = True

    top = top[:4]
    for r in top:
        if not r["reason"]:
            r["reason"] = (
                f"You already have {len(r['matching_skills'])} relevant skills "
                f"({', '.join(r['matching_skills'][:4]) or 'few so far'}). "
                f"Key gaps: {', '.join(r['missing_key_skills'][:3]) or 'none'}."
            )

    target = state.get("target_role")
    if target and target not in [r["role"] for r in top]:
        match = next((r for r in scored if r["role"] == target), None)
        if match:
            top.insert(0, {**match, "reason": "Your chosen target role. " + (match["reason"] or "")})

    msg = "Top roles: " + ", ".join(f"{r['role']} ({r['fit_score']}%)" for r in top)
    return {"recommended_roles": top, **log_step("Role Recommender", msg, started, used_llm)}
