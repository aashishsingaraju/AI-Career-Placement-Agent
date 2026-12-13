"""Agent 5 - Roadmap Planner.

Turns the prioritised skill gaps into a week-by-week learning plan sized to
the student's available hours. Learning links come from the curated resource
table (never from the LLM) so every link is real.
"""
from __future__ import annotations

import time

from ..llm import llm
from ..tools.skills_taxonomy import ROLES, resources_for, topics_for
from .state import CareerState, as_list, log_step

PROMPT = """Create a {weeks}-week placement preparation roadmap for a 3rd-year
engineering student targeting "{role}". They can study {hours} hours/week.
Skills to learn, highest priority first: {gaps}
Skills they already have: {have}
Their existing projects: {projects}

Rules: one or two focus skills per week; the final week is interview preparation
(DSA practice, mock interviews, resume polish). Do NOT include URLs.
Return ONLY JSON:
{{
  "overview": "2-3 sentences",
  "weeks": [{{"week": int, "focus": str, "skills": [str], "topics": [str],
              "tasks": [str], "mini_project": str, "milestone": str}}],
  "capstone_project": {{"title": str, "description": str, "skills": [str]}},
  "daily_habits": [str]
}}
"""


def _rule_based(role: str, gaps: list[str], weeks: int, hours: int) -> dict:
    learn_weeks = max(weeks - 1, 1)
    focus = gaps[: learn_weeks * 2] or ["Data Structures & Algorithms", "System Design"]
    plan = []
    per_week = max(1, -(-len(focus) // learn_weeks))  # ceil
    for w in range(learn_weeks):
        skills = focus[w * per_week : (w + 1) * per_week]
        if not skills:
            skills = ["Data Structures & Algorithms"]
        topics = [t for s in skills for t in topics_for(s)]
        plan.append(
            {
                "week": w + 1,
                "focus": " + ".join(skills),
                "skills": skills,
                "topics": topics,
                "tasks": [
                    f"Study {hours // 2}h of theory/tutorials on {', '.join(skills)}",
                    f"Spend {hours - hours // 2}h coding exercises",
                    "Solve 10 DSA problems on LeetCode/GFG",
                    "Commit your practice code to GitHub",
                ],
                "mini_project": f"Small project applying {skills[0]} (push to GitHub with a README)",
                "milestone": f"Can explain and demo {', '.join(skills)} confidently",
            }
        )
    plan.append(
        {
            "week": weeks,
            "focus": "Interview preparation",
            "skills": ["Data Structures & Algorithms", "Communication"],
            "topics": ["Revise CS fundamentals (OOP, DBMS, OS, CN)", "Top 50 interview DSA questions", "HR answers using the STAR method"],
            "tasks": ["Take 3 mock interviews in the Interview Coach", "Update resume with new skills & projects", "Apply to 15+ matched jobs"],
            "mini_project": "Polish your capstone README and record a 2-minute demo video",
            "milestone": "Interview-ready with an updated resume",
        }
    )
    return {
        "overview": f"A {weeks}-week plan to close your top gaps for {role} at about {hours} hours/week, ending with interview preparation.",
        "weeks": plan,
        "capstone_project": {
            "title": f"End-to-end {role} portfolio project",
            "description": f"Build and deploy one project that combines {', '.join(focus[:3])} with a clean README, tests and a live demo.",
            "skills": focus[:4],
        },
        "daily_habits": ["2 DSA problems a day", "30 minutes of reading docs/articles", "Push code to GitHub daily"],
    }


def roadmap_node(state: CareerState) -> dict:
    started = time.time()
    gap = state.get("skill_gap", {})
    role = gap.get("target_role", "Software Development Engineer")
    weeks = max(2, min(int(state.get("weeks") or 8), 24))
    hours = max(2, min(int(state.get("hours_per_week") or 10), 60))
    gaps = [m["primary"] for m in gap.get("missing_skills", [])][:10]
    have = [m["skill"] for m in gap.get("matched_skills", [])]
    projects = [p.get("title", "") for p in state.get("profile", {}).get("projects", []) if isinstance(p, dict)]

    roadmap, used_llm = None, False
    if llm.available:
        ai = llm.generate_json(
            PROMPT.format(weeks=weeks, role=role, hours=hours, gaps=", ".join(gaps) or "none",
                          have=", ".join(have) or "none", projects="; ".join(projects) or "none"),
            temperature=0.4,
        )
        if isinstance(ai, dict) and as_list(ai.get("weeks")):
            roadmap, used_llm = ai, True
    if roadmap is None:
        roadmap = _rule_based(role, gaps, weeks, hours)

    # Attach verified learning resources to every week.
    for week in as_list(roadmap.get("weeks")):
        if isinstance(week, dict):
            seen, res = set(), []
            for skill in as_list(week.get("skills")):
                for r in resources_for(str(skill)):
                    if r["url"] not in seen:
                        seen.add(r["url"])
                        res.append(r)
            week["resources"] = res[:6]
    roadmap.update({"target_role": role, "total_weeks": weeks, "hours_per_week": hours,
                    "role_roadmap_url": ROLES.get(role, {}).get("roadmap", "https://roadmap.sh")})

    msg = f"{weeks}-week roadmap for {role} covering {', '.join(gaps[:5]) or 'interview prep'}"
    return {"roadmap": roadmap, **log_step("Roadmap Planner", msg, started, used_llm)}
