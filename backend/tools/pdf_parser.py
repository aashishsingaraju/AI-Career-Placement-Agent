"""Resume PDF parsing with PyMuPDF plus rule-based section/field extraction."""
from __future__ import annotations

import re

import pymupdf as fitz  # PyMuPDF

from .skills_taxonomy import extract_skills

SECTION_ALIASES: dict[str, list[str]] = {
    "summary": ["summary", "objective", "career objective", "profile", "about me", "professional summary"],
    "education": ["education", "academic details", "academics", "educational qualifications", "academic qualifications"],
    "skills": ["skills", "technical skills", "skills & tools", "core competencies", "technologies", "tech stack", "skill set", "key skills"],
    "projects": ["projects", "academic projects", "personal projects", "key projects", "major projects"],
    "experience": ["experience", "work experience", "internships", "internship", "professional experience", "internship experience"],
    "certifications": ["certifications", "certificates", "courses", "certifications & courses", "online courses"],
    "achievements": ["achievements", "awards", "accomplishments", "extracurricular activities", "extra-curricular", "positions of responsibility", "hackathons"],
}
_HEADING_LOOKUP = {alias: sec for sec, aliases in SECTION_ALIASES.items() for alias in aliases}

EMAIL_RE = re.compile(r"[\w.+-]+@[\w-]+\.[\w.-]+")
PHONE_RE = re.compile(r"(?:\+?\d{1,3}[\s-]?)?(?:\d[\s-]?){10}")
URL_RE = re.compile(r"(?:https?://)?(?:www\.)?(?:linkedin\.com|github\.com)/[\w\-/.%]+", re.I)
CGPA_RE = re.compile(r"(?:cgpa|gpa|cpi|sgpa)\s*[:\-]?\s*(\d{1,2}(?:\.\d{1,2})?)(?:\s*/\s*(\d{1,2}))?", re.I)
PERCENT_RE = re.compile(r"(\d{2}(?:\.\d{1,2})?)\s*%")
YEAR_RE = re.compile(r"(?:19|20)\d{2}")
DEGREE_RE = re.compile(
    r"\b(b\.?\s?tech|b\.?e\.?|bachelor|m\.?\s?tech|master|m\.?sc|b\.?sc|mca|bca|diploma|ph\.?d|"
    r"class\s*(?:x|xii|10|12)|12th|10th|hsc|ssc|intermediate|senior secondary|higher secondary)\b",
    re.I,
)
BULLET_RE = re.compile(r"^\s*[•●▪‣⁃\-\*➢◦–]+\s*")


def extract_text_from_pdf(data: bytes) -> dict:
    """Return raw text, page count and embedded hyperlinks from a PDF."""
    with fitz.open(stream=data, filetype="pdf") as doc:
        pages = [page.get_text("text") for page in doc]
        links = []
        for page in doc:
            for link in page.get_links():
                uri = link.get("uri")
                if uri and uri not in links:
                    links.append(uri)
        return {"text": "\n".join(pages), "pages": len(pages), "links": links}


def _is_heading(line: str) -> str | None:
    clean = re.sub(r"[:\-_|•]+$", "", line.strip()).strip().lower()
    clean = re.sub(r"\s+", " ", clean)
    if 2 < len(clean) < 40:
        return _HEADING_LOOKUP.get(clean)
    return None


def split_sections(text: str) -> dict[str, list[str]]:
    sections: dict[str, list[str]] = {"header": []}
    current = "header"
    for raw in text.splitlines():
        line = raw.strip()
        if not line:
            continue
        sec = _is_heading(line)
        if sec:
            current = sec
            sections.setdefault(current, [])
            continue
        sections.setdefault(current, []).append(line)
    return sections


def _guess_name(header: list[str]) -> str:
    for line in header[:5]:
        if EMAIL_RE.search(line) or PHONE_RE.search(line) or "http" in line.lower():
            continue
        words = line.replace(".", " ").split()
        if 1 < len(words) <= 4 and all(w.isalpha() for w in words):
            return line.title() if line.isupper() else line
    return ""


def _parse_education(lines: list[str]) -> list[dict]:
    entries: list[dict] = []
    for i, line in enumerate(lines):
        if not DEGREE_RE.search(line):
            continue
        window = " ".join(lines[i : i + 2])
        cgpa = CGPA_RE.search(window)
        pct = PERCENT_RE.search(window)
        years = YEAR_RE.findall(window)
        institution = ""
        candidates = lines[i : i + 2] + ([lines[i - 1]] if i > 0 and not DEGREE_RE.search(lines[i - 1]) else [])
        for cand in candidates:
            if re.search(r"(university|institute|college|school|iit|nit|vidyalaya)", cand, re.I):
                institution = cand
                break
        entries.append(
            {
                "degree": line,
                "institution": institution,
                "year": years[-1] if years else "",
                "score": (cgpa.group(1) + (f"/{cgpa.group(2)}" if cgpa.group(2) else "") + " CGPA") if cgpa else (f"{pct.group(1)}%" if pct else ""),
            }
        )
    return entries[:5]


def _parse_projects(lines: list[str]) -> list[dict]:
    projects: list[dict] = []
    current: dict | None = None
    prev = ""
    for line in lines:
        is_bullet = bool(BULLET_RE.match(line))
        text = BULLET_RE.sub("", line).strip()
        # A wrapped bullet continues on the next line: previous line long and unfinished.
        continues_prev = bool(prev) and len(prev) > 60 and not prev.rstrip().endswith((".", "!", "?", ")"))
        looks_like_title = (not is_bullet and len(text) <= 80 and not text[:1].islower() and not continues_prev)
        prev = text
        if looks_like_title and (current is None or current["description"]):
            current = {"title": text, "description": "", "technologies": []}
            projects.append(current)
        elif current is not None:
            current["description"] = (current["description"] + " " + text).strip()
        else:
            current = {"title": text[:60], "description": text, "technologies": []}
            projects.append(current)
    for p in projects:
        p["technologies"] = extract_skills(p["title"] + " " + p["description"])
    return [p for p in projects if p["title"]][:8]


def rule_based_extract(text: str, links: list[str] | None = None) -> dict:
    """Heuristic resume parser used directly in offline mode and as LLM fallback."""
    sections = split_sections(text)
    links = links or []
    all_urls = set(URL_RE.findall(text)) | {l for l in links if "linkedin" in l or "github" in l}
    linkedin = next((u for u in all_urls if "linkedin" in u.lower()), "")
    github = next((u for u in all_urls if "github" in u.lower()), "")
    email = EMAIL_RE.search(text)
    phone = PHONE_RE.search(text)

    skills_text = " ".join(sections.get("skills", []))
    skills = extract_skills(skills_text) + [s for s in extract_skills(text) if s not in extract_skills(skills_text)]

    return {
        "name": _guess_name(sections.get("header", [])),
        "email": email.group(0) if email else "",
        "phone": re.sub(r"\s+", " ", phone.group(0)).strip() if phone else "",
        "linkedin": linkedin,
        "github": github,
        "summary": " ".join(sections.get("summary", []))[:600],
        "education": _parse_education(sections.get("education", []) or sections.get("header", [])),
        "skills": skills,
        "projects": _parse_projects(sections.get("projects", [])),
        "experience": [BULLET_RE.sub("", l) for l in sections.get("experience", [])][:12],
        "certifications": [BULLET_RE.sub("", l) for l in sections.get("certifications", [])][:10],
        "achievements": [BULLET_RE.sub("", l) for l in sections.get("achievements", [])][:10],
        "sections_found": [s for s in sections if s != "header" and sections[s]],
    }
