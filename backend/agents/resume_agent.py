"""Agent 1 - Resume Analyzer.

Extracts a structured student profile (skills, education, projects, ...)
from resume text using Gemini, merged with a deterministic rule-based parse,
and produces an ATS-style resume score with improvement tips.
"""
from __future__ import annotations

import re
import time

from ..llm import llm
from ..tools.pdf_parser import rule_based_extract
from ..tools.skills_taxonomy import extract_skills, normalize_skills
from .state import CareerState, as_list, log_step

SYSTEM = (
    "You are an expert campus-placement recruiter and resume parser for Indian "
    "engineering students. Extract information faithfully; never invent details."
)

PROMPT = """Extract a structured profile from the resume below.
Return ONLY JSON with this schema:
{{
  "name": str, "email": str, "phone": str, "linkedin": str, "github": str,
  "summary": "2-3 sentence professional summary written from the resume",
  "education": [{{"degree": str, "institution": str, "year": str, "score": str}}],
  "skills": [str],                      // technical + soft skills explicitly present
  "projects": [{{"title": str, "description": str, "technologies": [str]}}],
  "experience": [str],                  // internships / jobs, one line each
  "certifications": [str],
  "achievements": [str],
  "resume_feedback": [str]              // 4-6 specific, actionable improvements
}}

RESUME:
\"\"\"{resume}\"\"\"
"""

ACTION_VERBS = {
    "built", "developed", "designed", "implemented", "created", "led", "optimized", "optimised",
    "improved", "deployed", "automated", "engineered", "analyzed", "analysed", "reduced",
    "increased", "trained", "integrated", "architected", "launched",
}


def _merge(rule: dict, ai: dict | None) -> dict:
    if not isinstance(ai, dict):
        return rule
    merged = dict(rule)
    for key in ["name", "email", "phone", "linkedin", "github", "summary"]:
        if ai.get(key):
            merged[key] = str(ai[key])
    for key in ["education", "projects", "experience", "certifications", "achievements"]:
        value = as_list(ai.get(key))
        if value:
            merged[key] = value
    merged["skills"] = list(dict.fromkeys(as_list(ai.get("skills")) + rule.get("skills", [])))
    merged["resume_feedback"] = [str(x) for x in as_list(ai.get("resume_feedback"))]
    return merged


def ats_score(text: str, profile: dict) -> dict:
    """Transparent, explainable resume checklist (0-100)."""
    words = re.findall(r"[A-Za-z]+", text)
    lower_words = {w.lower() for w in words}
    quantified = len(re.findall(r"\b\d+(?:\.\d+)?\s*(?:%|x|\+|k\b|users|students|accuracy)", text, re.I))
    sections = set(profile.get("sections_found", []))
    n_skills = len(profile.get("skills", []))
    n_projects = len(profile.get("projects", []))

    checks = [
        ("Email address present", bool(profile.get("email")), 8),
        ("Phone number present", bool(profile.get("phone")), 5),
        ("LinkedIn profile linked", bool(profile.get("linkedin")), 6),
        ("GitHub / portfolio linked", bool(profile.get("github")), 9),
        ("Education section", "education" in sections or bool(profile.get("education")), 8),
        ("Dedicated skills section", "skills" in sections, 10),
        ("At least 8 relevant skills", n_skills >= 8, 10),
        ("At least 2 projects", n_projects >= 2, 14),
        ("Internship / experience listed", bool(profile.get("experience")), 10),
        ("Quantified achievements (numbers, %)", quantified >= 2, 10),
        ("Strong action verbs", len(lower_words & ACTION_VERBS) >= 4, 5),
        ("Length 250-900 words", 250 <= len(words) <= 900, 5),
    ]
    total = sum(p for _, ok, p in checks if ok)
    max_total = sum(p for _, _, p in checks)

    tips = []
    tip_text = {
        "GitHub / portfolio linked": "Add your GitHub link and pin 3-4 well-documented repositories.",
        "LinkedIn profile linked": "Add a LinkedIn URL with a headline that matches your target role.",
        "Quantified achievements (numbers, %)": "Quantify impact: e.g. 'improved accuracy from 82% to 91%' or 'served 500+ users'.",
        "At least 2 projects": "Add at least two substantial projects with tech stack and measurable outcomes.",
        "Internship / experience listed": "Add internships, freelance work, open-source or hackathon experience.",
        "Dedicated skills section": "Add a clear 'Technical Skills' section grouped by Languages / Frameworks / Tools.",
        "At least 8 relevant skills": "List more role-relevant skills you can genuinely discuss in interviews.",
        "Strong action verbs": "Start bullets with action verbs like Built, Designed, Deployed, Optimized.",
        "Length 250-900 words": "Keep the resume to one page (roughly 350-700 words) for freshers.",
    }
    for name, ok, _ in checks:
        if not ok and name in tip_text:
            tips.append(tip_text[name])

    return {
        "score": round(100 * total / max_total),
        "checks": [{"item": n, "passed": ok, "points": p} for n, ok, p in checks],
        "tips": tips,
        "word_count": len(words),
    }


def resume_analyzer_node(state: CareerState) -> dict:
    started = time.time()
    text = state.get("resume_text", "")
    rule_profile = rule_based_extract(text, state.get("resume_links", []))

    ai_profile = llm.generate_json(PROMPT.format(resume=text[:15000]), system=SYSTEM) if llm.available else None
    profile = _merge(rule_profile, ai_profile)

    # Normalise skills to the industry taxonomy and keep anything extra the LLM found.
    profile["skills"] = normalize_skills(as_list(profile.get("skills")) + extract_skills(text))
    for proj in profile.get("projects", []):
        if isinstance(proj, dict):
            proj["technologies"] = normalize_skills(as_list(proj.get("technologies")))
    profile["sections_found"] = rule_profile.get("sections_found", [])

    score = ats_score(text, profile)
    score["tips"] = list(dict.fromkeys(profile.pop("resume_feedback", []) + score["tips"]))[:8]

    msg = (f"Parsed resume of {profile.get('name') or 'student'}: {len(profile['skills'])} skills, "
           f"{len(profile.get('projects', []))} projects, ATS score {score['score']}/100")
    return {"profile": profile, "resume_score": score, **log_step("Resume Analyzer", msg, started, ai_profile is not None)}
