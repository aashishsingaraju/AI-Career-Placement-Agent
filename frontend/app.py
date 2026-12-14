"""Streamlit UI for the AI Career & Placement Agent.

Run:  streamlit run frontend/app.py
(The FastAPI backend must be running - see README.)
"""
from __future__ import annotations

import html
import os

import pandas as pd
import requests
import streamlit as st

BACKEND = os.getenv("BACKEND_URL", "http://localhost:8000").rstrip("/")

st.set_page_config(page_title="AI Career & Placement Agent", page_icon="🎯", layout="wide")

st.markdown(
    """
<style>
.block-container {padding-top: 1.6rem;}
.chip {display:inline-block; padding:3px 10px; margin:2px 4px 2px 0; border-radius:999px;
       font-size:0.82rem; border:1px solid rgba(128,128,128,.35);}
.chip.have {background:rgba(34,197,94,.14); border-color:rgba(34,197,94,.5);}
.chip.miss {background:rgba(239,68,68,.12); border-color:rgba(239,68,68,.45);}
.chip.high {background:rgba(239,68,68,.18);} .chip.medium {background:rgba(245,158,11,.18);}
.chip.low {background:rgba(59,130,246,.15);}
.agent-step {padding:6px 10px; border-left:3px solid #6366f1; margin:4px 0;
             background:rgba(99,102,241,.06); border-radius:4px; font-size:.9rem;}
.muted {opacity:.7; font-size:.85rem;}
</style>
""",
    unsafe_allow_html=True,
)


# ------------------------------------------------------------------ helpers
def api(method: str, path: str, **kwargs):
    headers = kwargs.pop("headers", {}) or {}
    token = st.session_state.get("token")
    if token:
        headers["Authorization"] = f"Bearer {token}"
    try:
        resp = requests.request(method, f"{BACKEND}{path}", timeout=kwargs.pop("timeout", 60), headers=headers, **kwargs)
    except requests.ConnectionError:
        st.error(f"Cannot reach the backend at {BACKEND}. Start it with: `uvicorn backend.main:app --port 8000`")
        return None
    if resp.status_code == 401 and not path.startswith("/auth/"):
        # Token expired or backend restarted with a new secret -> back to the sign-in screen.
        for key in ("token", "user", "analysis", "interview"):
            st.session_state.pop(key, None)
        st.session_state["auth_notice"] = "Your session has expired. Please sign in again."
        st.rerun()
    if resp.status_code >= 400:
        try:
            detail = resp.json().get("detail")
        except Exception:
            detail = resp.text
        if isinstance(detail, list):  # FastAPI validation errors
            detail = "; ".join(f"{'.'.join(str(x) for x in d.get('loc', [])[1:])}: {d.get('msg')}" for d in detail)
        st.error(f"Error {resp.status_code}: {detail}")
        return None
    return resp.json()


def chips(items, cls: str = "") -> str:
    return " ".join(f'<span class="chip {cls}">{html.escape(str(i))}</span>' for i in items) or "<span class='muted'>none</span>"


@st.cache_data(ttl=30)
def get_health():
    try:
        return requests.get(f"{BACKEND}/health", timeout=5).json()
    except Exception:
        return None


@st.cache_data(ttl=300)
def get_roles():
    try:
        return [r["role"] for r in requests.get(f"{BACKEND}/roles", timeout=5).json()]
    except Exception:
        return []


ss = st.session_state
ss.setdefault("analysis", None)
ss.setdefault("interview", None)
ss.setdefault("token", None)
ss.setdefault("user", None)


# ------------------------------------------------------------------ sign-in
def sign_in_screen() -> None:
    """Login / register page. Stops the script until the user is signed in."""
    _, mid, _ = st.columns([1, 2, 1])
    with mid:
        st.title("🎯 AI Career & Placement Agent")
        st.caption("Resume analysis, job matching, skill-gap roadmap and mock interviews, powered by a team of AI agents.")
        if get_health() is None:
            st.error(f"Backend offline at {BACKEND}. Start it with `run_backend.bat` and refresh.")
        if ss.get("auth_notice"):
            st.info(ss.pop("auth_notice"))
        login_tab, register_tab = st.tabs(["Log in", "Create account"])
        with login_tab:
            with st.form("login"):
                email = st.text_input("Email")
                password = st.text_input("Password", type="password")
                submitted = st.form_submit_button("Log in", type="primary", width="stretch")
            if submitted:
                res = api("POST", "/auth/login", json={"email": email, "password": password})
                if res:
                    ss.token, ss.user = res["token"], res["user"]
                    st.rerun()
        with register_tab:
            with st.form("register"):
                name = st.text_input("Full name")
                email = st.text_input("Email", key="reg_email")
                password = st.text_input("Password (min 8 characters)", type="password", key="reg_pw")
                confirm = st.text_input("Confirm password", type="password")
                submitted = st.form_submit_button("Create account", type="primary", width="stretch")
            if submitted:
                if password != confirm:
                    st.error("Passwords do not match.")
                else:
                    res = api("POST", "/auth/register", json={"name": name, "email": email, "password": password})
                    if res:
                        ss.token, ss.user = res["token"], res["user"]
                        st.rerun()
    st.stop()


if not ss.token:
    sign_in_screen()

# ------------------------------------------------------------------ sidebar
with st.sidebar:
    st.title("🎯 Career Agent")
    st.markdown(f"Signed in as **{html.escape(ss.user.get('name') or '')}**  \n<span class='muted'>{html.escape(ss.user.get('email') or '')}</span>",
                unsafe_allow_html=True)
    if st.button("Log out", width="stretch"):
        for key in ("token", "user", "analysis", "interview"):
            ss.pop(key, None)
        st.rerun()
    st.divider()
    health = get_health()
    if health:
        st.success("Backend online")
        st.caption(
            f"LLM: **{health['llm']}**{' (' + health['model'] + ')' if health.get('model') else ''}  \n"
            f"Database: **{health['database']}**  \nVector search: **{health['vector_search']}**  \n"
            f"Job sources: {', '.join(health['job_sources'])}"
        )
        if health["llm"] == "rules":
            st.info("No Gemini key set - agents run in rule-based mode. Add GEMINI_API_KEY to .env for AI answers.")
        elif len(health.get("models", [])) > 1:
            st.caption("Fallback models: " + ", ".join(health["models"][1:]))
    else:
        st.error("Backend offline")

    st.divider()
    st.subheader("Past analyses")
    history = api("GET", "/analyses") if health else None
    if history:
        labels = {f"{h.get('student_name') or 'Student'} - {h.get('target_role') or ''} ({(h.get('created_at') or '')[:10]})": h["analysis_id"] for h in history}
        pick = st.selectbox("Load", ["-"] + list(labels))
        if pick != "-" and st.button("Open analysis"):
            ss.analysis = api("GET", f"/analyses/{labels[pick]}")
            ss.interview = None
            st.rerun()
    else:
        st.caption("No analyses yet.")

st.title("AI Career & Placement Agent")
st.caption("Multi-agent system: Resume Analyzer → Role Recommender → Job Scout → Skill Gap Analyst → Roadmap Planner → Career Advisor, plus an Interview Coach.")

tabs = st.tabs(["📄 Analyze", "👤 Resume", "🎯 Roles", "💼 Jobs", "📊 Skill Gap", "🗺️ Roadmap", "🎤 Mock Interview"])
A = ss.analysis

# ------------------------------------------------------------------ Analyze
with tabs[0]:
    c1, c2 = st.columns([3, 2])
    with c1:
        upload = st.file_uploader("Upload your resume (PDF)", type=["pdf"])
        role_opts = ["Auto-detect best role"] + get_roles()
        target = st.selectbox("Target role", role_opts)
        location = st.text_input("Preferred location", "India")
    with c2:
        weeks = st.slider("Roadmap length (weeks)", 4, 16, 8)
        hours = st.slider("Study hours per week", 4, 40, 12)
        go = st.button("🚀 Run the agents", type="primary", disabled=upload is None, width="stretch")

    if go and upload is not None:
        with st.spinner("Agents are collaborating on your profile... (20-60 s with Gemini)"):
            result = api(
                "POST", "/analyze", timeout=300,
                files={"file": (upload.name, upload.getvalue(), "application/pdf")},
                data={"target_role": "" if target.startswith("Auto") else target, "location": location,
                      "weeks": weeks, "hours_per_week": hours},
            )
        if result:
            ss.analysis, ss.interview = result, None
            st.rerun()

    if A:
        st.subheader("Career Advisor summary")
        st.markdown(A.get("summary", ""))
        gap = A.get("skill_gap") or {}
        m1, m2, m3, m4 = st.columns(4)
        m1.metric("Resume score", f"{(A.get('resume_score') or {}).get('score', 0)}/100")
        m2.metric("Best-fit role", gap.get("target_role", "-"))
        m3.metric("Skill match", f"{gap.get('match_percent', 0)}%")
        m4.metric("Jobs matched", len(A.get("jobs") or []))
        with st.expander("🔎 Agent trace (what each agent did)", expanded=True):
            for step in A.get("agent_log") or []:
                st.markdown(
                    f"<div class='agent-step'><b>{html.escape(step['agent'])}</b> "
                    f"<span class='muted'>[{step.get('model') or step['mode']} · {step['seconds']}s]</span><br>{html.escape(step['message'])}</div>",
                    unsafe_allow_html=True,
                )
    else:
        st.info("Upload a resume PDF and click **Run the agents**. A sample resume is in `samples/sample_resume.pdf`.")

# ------------------------------------------------------------------ Resume
with tabs[1]:
    if not A:
        st.info("Run an analysis first.")
    else:
        p, rs = A.get("profile") or {}, A.get("resume_score") or {}
        c1, c2 = st.columns([3, 2])
        with c1:
            st.subheader(p.get("name") or "Student profile")
            contact = " · ".join(x for x in [p.get("email"), p.get("phone"), p.get("linkedin"), p.get("github")] if x)
            st.caption(contact)
            if p.get("summary"):
                st.write(p["summary"])
            st.markdown("**Skills**")
            st.markdown(chips(p.get("skills", []), "have"), unsafe_allow_html=True)
            st.markdown("**Education**")
            edu = [e for e in p.get("education", []) if isinstance(e, dict)]
            if edu:
                st.dataframe(pd.DataFrame(edu), hide_index=True, width="stretch")
            st.markdown("**Projects**")
            for proj in p.get("projects", []):
                if isinstance(proj, dict):
                    with st.expander(proj.get("title", "Project")):
                        st.write(proj.get("description", ""))
                        st.markdown(chips(proj.get("technologies", [])), unsafe_allow_html=True)
            for label, key in [("Experience", "experience"), ("Certifications", "certifications"), ("Achievements", "achievements")]:
                if p.get(key):
                    st.markdown(f"**{label}**")
                    for item in p[key]:
                        st.markdown(f"- {item}")
        with c2:
            st.subheader("Resume review")
            st.progress(rs.get("score", 0) / 100, text=f"ATS-style score: {rs.get('score', 0)}/100")
            for chk in rs.get("checks", []):
                st.markdown(f"{'✅' if chk['passed'] else '❌'} {chk['item']} <span class='muted'>({chk['points']} pts)</span>", unsafe_allow_html=True)
            st.markdown("**How to improve**")
            for tip in rs.get("tips", []):
                st.markdown(f"- {tip}")

# ------------------------------------------------------------------ Roles
with tabs[2]:
    if not A:
        st.info("Run an analysis first.")
    else:
        for r in A.get("recommended_roles") or []:
            with st.container(border=True):
                c1, c2 = st.columns([4, 1])
                c1.markdown(f"### {r['role']}")
                c1.caption(r.get("description", ""))
                c2.metric("Fit", f"{r['fit_score']}%")
                st.progress(r["fit_score"] / 100)
                st.write(r.get("reason", ""))
                st.markdown("You have: " + chips(r.get("matching_skills", []), "have"), unsafe_allow_html=True)
                st.markdown("Missing: " + chips(r.get("missing_key_skills", []), "miss"), unsafe_allow_html=True)
                if r.get("roadmap_url"):
                    st.markdown(f"[Community roadmap for this role ↗]({r['roadmap_url']})")


# ------------------------------------------------------------------ Jobs
def show_jobs(jobs):
    for j in jobs:
        with st.container(border=True):
            c1, c2 = st.columns([5, 1])
            c1.markdown(f"**{j['title']}** — {j.get('company', '')}")
            c1.caption(f"📍 {j.get('location', '')} · source: {j.get('source')} · {j.get('posted', '')}")
            c2.metric("Match", f"{j.get('match_score', 0)}%")
            st.markdown("Matched: " + chips(j.get("matched_skills", []), "have"), unsafe_allow_html=True)
            st.markdown("To learn: " + chips(j.get("missing_skills", []), "miss"), unsafe_allow_html=True)
            with st.expander("Description"):
                st.write(j.get("description", ""))
            if j.get("url"):
                st.markdown(f"[View / apply ↗]({j['url']})")


with tabs[3]:
    if A:
        st.caption(f"Searched: {', '.join(A.get('search_queries') or [])} · {' · '.join(A.get('job_source_notes') or [])}")
        show_jobs(A.get("jobs") or [])
    st.divider()
    st.subheader("Custom job search")
    q = st.text_input("Search jobs", placeholder="e.g. data analyst, python developer")
    if st.button("Search") and q:
        skills = (A.get("profile") or {}).get("skills", []) if A else []
        res = api("POST", "/jobs/search", json={"query": q, "location": "India", "skills": skills})
        if res:
            st.caption(" · ".join(res["notes"]))
            show_jobs(res["jobs"])

# ------------------------------------------------------------------ Skill gap
with tabs[4]:
    if not A:
        st.info("Run an analysis first.")
    else:
        g = A.get("skill_gap") or {}
        c1, c2 = st.columns([1, 3])
        c1.metric(f"Match for {g.get('target_role')}", f"{g.get('match_percent', 0)}%")
        c2.write(g.get("summary", ""))
        st.markdown("**Strengths**")
        for s in g.get("strengths", []):
            st.markdown(f"- {s}")
        st.markdown("**Skills you have that employers want**")
        st.markdown(chips([m["skill"] for m in g.get("matched_skills", [])], "have"), unsafe_allow_html=True)
        st.markdown("**Missing skills (priority)**")
        missing = g.get("missing_skills", [])
        st.markdown(" ".join(f'<span class="chip {m["priority"].lower()}">{html.escape(m["skill"])} · {m["priority"]}</span>' for m in missing), unsafe_allow_html=True)
        if missing:
            df = pd.DataFrame(missing)[["skill", "importance", "priority", "level", "demand_in_jobs", "reason"]]
            st.bar_chart(df.set_index("skill")["importance"].head(12), horizontal=True)
            st.dataframe(df, hide_index=True, width="stretch")
        if g.get("resume_improvements"):
            st.markdown("**Role-specific resume improvements**")
            for s in g["resume_improvements"]:
                st.markdown(f"- {s}")

# ------------------------------------------------------------------ Roadmap
with tabs[5]:
    if not A:
        st.info("Run an analysis first.")
    else:
        rm = A.get("roadmap") or {}
        st.subheader(f"{rm.get('total_weeks')}-week roadmap → {rm.get('target_role')}")
        st.caption(f"{rm.get('hours_per_week')} hours/week · [Full community roadmap ↗]({rm.get('role_roadmap_url')})")
        st.write(rm.get("overview", ""))
        for w in rm.get("weeks", []):
            with st.expander(f"Week {w.get('week')}: {w.get('focus', '')}", expanded=w.get("week") == 1):
                c1, c2 = st.columns(2)
                with c1:
                    st.markdown("**Topics**")
                    for t in w.get("topics", []):
                        st.markdown(f"- {t}")
                    st.markdown("**Tasks**")
                    for t in w.get("tasks", []):
                        st.checkbox(t, key=f"task-{w.get('week')}-{t}")
                with c2:
                    st.markdown(f"**Mini project:** {w.get('mini_project', '')}")
                    st.markdown(f"**Milestone:** {w.get('milestone', '')}")
                    st.markdown("**Resources**")
                    for r in w.get("resources", []):
                        st.markdown(f"- [{r['title']}]({r['url']})")
        cap = rm.get("capstone_project") or {}
        if cap:
            st.success(f"**Capstone:** {cap.get('title', '')} — {cap.get('description', '')}")
        if rm.get("daily_habits"):
            st.markdown("**Daily habits:** " + " · ".join(rm["daily_habits"]))

# ------------------------------------------------------------------ Interview
with tabs[6]:
    if not A:
        st.info("Run an analysis first - the interview is personalised to your resume.")
    else:
        iv = ss.interview
        if iv is None:
            roles = get_roles()
            default_role = (A.get("skill_gap") or {}).get("target_role")
            c1, c2, c3 = st.columns(3)
            role = c1.selectbox("Interview for role", roles, index=roles.index(default_role) if default_role in roles else 0)
            mode = c2.selectbox("Type", ["mixed", "technical", "hr"])
            n = c3.slider("Questions", 3, 12, 6)
            if st.button("🎤 Start mock interview", type="primary"):
                res = api("POST", "/interview/start", json={"analysis_id": A["analysis_id"], "role": role, "num_questions": n, "mode": mode})
                if res:
                    ss.interview = {"id": res["interview_id"], "role": res["role"], "total": res["total_questions"],
                                    "current": res["question"], "chat": [], "done": False, "report": None}
                    st.rerun()
        else:
            st.caption(f"Role: {iv['role']} · {iv['total']} main questions (weak answers get adaptive follow-ups)")
            for msg in iv["chat"]:
                with st.chat_message(msg["role"], avatar="🧑‍💼" if msg["role"] == "assistant" else "🧑‍🎓"):
                    st.markdown(msg["text"])
                    ev = msg.get("evaluation")
                    if ev:
                        st.progress(ev["score"] / 10, text=f"Score: {ev['score']}/10 · {ev.get('evaluator')}")
                        st.write(ev.get("feedback", ""))
                        with st.expander("Detailed feedback"):
                            for s in ev.get("strengths", []):
                                st.markdown(f"✅ {s}")
                            for s in ev.get("improvements", []):
                                st.markdown(f"🔧 {s}")
                            if ev.get("ideal_answer"):
                                st.markdown(f"**Model answer:** {ev['ideal_answer']}")

            if not iv["done"] and iv["current"]:
                q = iv["current"]
                with st.chat_message("assistant", avatar="🧑‍💼"):
                    tag = "Follow-up" if q.get("is_followup") else q.get("topic", "")
                    st.markdown(f"**[{tag}]** {q['question']}")
                answer = st.chat_input("Type your answer...")
                if answer:
                    with st.spinner("Interview Coach is evaluating..."):
                        res = api("POST", f"/interview/{iv['id']}/answer", json={"answer": answer})
                    if res:
                        tag = "Follow-up" if q.get("is_followup") else q.get("topic", "")
                        iv["chat"].append({"role": "assistant", "text": f"**[{tag}]** {q['question']}"})
                        iv["chat"].append({"role": "user", "text": answer, "evaluation": res["evaluation"]})
                        iv["current"], iv["done"], iv["report"] = res["next_question"], res["done"], res["report"]
                        st.rerun()
                if st.button("End interview now"):
                    res = api("POST", f"/interview/{iv['id']}/finish")
                    if res:
                        iv["done"], iv["report"] = True, res["report"]
                        st.rerun()

            if iv["done"] and iv.get("report"):
                rep = iv["report"]
                st.divider()
                st.subheader("Interview report")
                c1, c2 = st.columns(2)
                c1.metric("Overall", f"{rep['overall_score']}/100")
                c2.metric("Verdict", rep["verdict"])
                st.write(rep.get("summary", ""))
                if rep.get("topics"):
                    st.bar_chart(pd.DataFrame(rep["topics"]).set_index("topic")["score"])
            if st.button("Start a new interview"):
                ss.interview = None
                st.rerun()
