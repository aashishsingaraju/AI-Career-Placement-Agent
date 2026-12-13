"""Job discovery from permitted sources.

Sources (all optional except the bundled sample feed):
  * sample   - bundled demo dataset (backend/data/sample_jobs.json), always on
  * remotive - Remotive public remote-jobs API (no key; attribute & don't hammer)
  * adzuna   - Adzuna official job-search API (free app_id/app_key)
  * jsearch  - JSearch on RapidAPI (aggregates Google for Jobs; needs key)

Every source is normalised to the same dict shape and results are cached in
the database to respect API rate limits.
"""
from __future__ import annotations

import hashlib
import html
import json
import logging
import re
from functools import lru_cache

import requests

from ..config import settings
from ..database import get_db
from .skills_taxonomy import extract_skills

log = logging.getLogger(__name__)
HEADERS = {"User-Agent": "AI-Career-Placement-Agent/1.0 (student project)"}


def _clean_html(raw: str) -> str:
    text = re.sub(r"<br\s*/?>|</p>|</li>", "\n", raw or "", flags=re.I)
    text = re.sub(r"<[^>]+>", " ", text)
    text = html.unescape(text)
    return re.sub(r"[ \t]+", " ", text).strip()


def _job(source: str, ext_id: str, title: str, company: str, location: str,
         description: str, url: str, posted: str = "", job_type: str = "") -> dict:
    description = _clean_html(description)[:4000]
    uid = hashlib.md5(f"{source}:{ext_id}:{title}:{company}".encode()).hexdigest()[:12]
    return {
        "id": uid,
        "title": title.strip(),
        "company": (company or "").strip(),
        "location": (location or "").strip(),
        "description": description,
        "url": url or "",
        "source": source,
        "posted": posted or "",
        "job_type": job_type or "",
        "skills": extract_skills(f"{title}\n{description}"),
    }


# ---------------------------------------------------------------- sources
@lru_cache(maxsize=1)
def _load_sample() -> list[dict]:
    path = settings.DATA_DIR / "sample_jobs.json"
    with open(path, encoding="utf-8") as f:
        raw = json.load(f)
    return [
        _job("sample", r["id"], r["title"], r["company"], r["location"], r["description"],
             r.get("url", ""), r.get("posted", ""), r.get("job_type", "Full-time"))
        for r in raw
    ]


def search_sample(query: str, location: str = "", limit: int = 20) -> list[dict]:
    words = {w for w in re.findall(r"[a-z0-9+#.]+", query.lower()) if len(w) > 2}
    words -= {"fresher", "engineer", "developer", "junior", "entry", "level"}
    q_skills = set(extract_skills(query))
    scored = []
    for job in _load_sample():
        hay = f"{job['title']} {job['description']}".lower()
        score = sum(2 if w in job["title"].lower() else 1 for w in words if w in hay)
        score += 2 * len(q_skills & set(job["skills"]))
        if score:
            scored.append((score, job))
    scored.sort(key=lambda x: -x[0])
    return [j for _, j in scored[:limit]]


def search_remotive(query: str, limit: int = 15) -> list[dict]:
    resp = requests.get(
        "https://remotive.com/api/remote-jobs",
        params={"search": query, "limit": limit},
        headers=HEADERS,
        timeout=settings.HTTP_TIMEOUT,
    )
    resp.raise_for_status()
    return [
        _job("remotive", str(j.get("id")), j.get("title", ""), j.get("company_name", ""),
             j.get("candidate_required_location", "Remote"), j.get("description", ""),
             j.get("url", ""), j.get("publication_date", "")[:10], j.get("job_type", ""))
        for j in resp.json().get("jobs", [])[:limit]
    ]


def search_adzuna(query: str, location: str = "", limit: int = 15) -> list[dict]:
    url = f"https://api.adzuna.com/v1/api/jobs/{settings.ADZUNA_COUNTRY}/search/1"
    params = {
        "app_id": settings.ADZUNA_APP_ID,
        "app_key": settings.ADZUNA_APP_KEY,
        "what": query,
        "results_per_page": limit,
    }
    if location and location.lower() not in {"india", "anywhere", "remote"}:
        params["where"] = location
    resp = requests.get(url, params=params, headers=HEADERS, timeout=settings.HTTP_TIMEOUT)
    resp.raise_for_status()
    return [
        _job("adzuna", str(j.get("id")), j.get("title", ""), (j.get("company") or {}).get("display_name", ""),
             (j.get("location") or {}).get("display_name", ""), j.get("description", ""),
             j.get("redirect_url", ""), (j.get("created") or "")[:10], j.get("contract_time", ""))
        for j in resp.json().get("results", [])
    ]


def search_jsearch(query: str, location: str = "", limit: int = 10) -> list[dict]:
    resp = requests.get(
        "https://jsearch.p.rapidapi.com/search",
        params={"query": f"{query} in {location}" if location else query, "page": 1, "num_pages": 1},
        headers={**HEADERS, "X-RapidAPI-Key": settings.JSEARCH_API_KEY, "X-RapidAPI-Host": "jsearch.p.rapidapi.com"},
        timeout=settings.HTTP_TIMEOUT,
    )
    resp.raise_for_status()
    out = []
    for j in resp.json().get("data", [])[:limit]:
        loc = ", ".join(x for x in [j.get("job_city"), j.get("job_country")] if x)
        out.append(_job("jsearch", str(j.get("job_id")), j.get("job_title", ""), j.get("employer_name", ""),
                        loc, j.get("job_description", ""), j.get("job_apply_link", ""),
                        (j.get("job_posted_at_datetime_utc") or "")[:10], j.get("job_employment_type", "")))
    return out


def enabled_sources() -> list[str]:
    sources = ["sample"]
    if settings.ENABLE_REMOTIVE:
        sources.append("remotive")
    if settings.ADZUNA_APP_ID and settings.ADZUNA_APP_KEY:
        sources.append("adzuna")
    if settings.JSEARCH_API_KEY:
        sources.append("jsearch")
    return sources


def _fetch(source: str, query: str, location: str, limit: int) -> list[dict]:
    if source == "sample":
        return search_sample(query, location, limit)  # local, no need to cache
    key = f"{source}|{query.lower()}|{location.lower()}|{limit}"
    db = get_db()
    cached = db.cache_get(key, settings.JOB_CACHE_HOURS)
    if cached is not None:
        return cached
    if source == "remotive":
        jobs = search_remotive(query, limit)
    elif source == "adzuna":
        jobs = search_adzuna(query, location, limit)
    elif source == "jsearch":
        jobs = search_jsearch(query, location, limit)
    else:
        jobs = []
    db.cache_set(key, jobs)
    return jobs


def search_jobs(queries: list[str], location: str = "India", per_query: int = 12) -> tuple[list[dict], list[str]]:
    """Search every enabled source for every query. Returns (jobs, notes)."""
    jobs: dict[tuple, dict] = {}
    notes: list[str] = []
    for source in enabled_sources():
        count = 0
        for query in queries:
            try:
                for job in _fetch(source, query, location, per_query):
                    key = (job["title"].lower(), job["company"].lower())
                    if key not in jobs:
                        jobs[key] = job
                        count += 1
            except Exception as exc:
                notes.append(f"{source}: {type(exc).__name__} for '{query}'")
                log.warning("Job source %s failed for %r: %s", source, query, exc)
                break  # don't keep hitting a failing source
        notes.append(f"{source}: {count} jobs")
    return list(jobs.values()), notes
