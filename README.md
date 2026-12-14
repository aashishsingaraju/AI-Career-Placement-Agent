# 🎯 AI Career & Placement Agent

An **agentic, multi-agent AI system** that helps engineering students prepare for placements.
Upload a resume PDF and a team of AI agents built with **LangGraph** and **Gemini**:

1. analyses the resume (skills, education, projects) and scores it like an ATS,
2. recommends suitable job roles,
3. finds relevant job openings from permitted job feeds and ranks them with **FAISS**,
4. compares the student's skills with industry requirements (the skill gap),
5. builds a week-by-week learning roadmap with real resource links,
6. runs **mock interviews** and evaluates every answer with adaptive follow-up questions.

> **Problem it solves:** students struggle to find suitable jobs, understand what skills the industry wants, improve their resumes and practise interviews. Today they do all of this by hand across many websites. Here, the agents work together to do it in one place, personalised to the student.

---

## 🧱 Tech stack

| Component | Technology |
|---|---|
| Programming | Python 3.11+ |
| Agent framework | LangGraph (`StateGraph`, conditional edges, loops) |
| LLM | Google Gemini API (`google-genai`, default `gemini-3.8-flash`, with automatic retry + fallback models) |
| Embeddings | Gemini `gemini-embedding-001` (offline fallback: feature hashing) |
| Backend | FastAPI + Uvicorn |
| Frontend | Streamlit (with sign-in screen) |
| Auth | JWT (PyJWT) + bcrypt password hashing |
| Automation | n8n (webhook + scheduled workflows) sending HTML report emails |
| Resume parsing | PyMuPDF (`fitz`) |
| Database | MongoDB (`pymongo`), with an automatic in-memory fallback |
| Job discovery | Remotive public API, Adzuna API, JSearch (RapidAPI), bundled sample feed |
| Vector search | FAISS (`IndexFlatIP`, cosine similarity) |

---

## 🧠 Architecture

```mermaid
flowchart TD
    UI[Streamlit UI] -->|PDF upload| API[FastAPI /analyze]
    API --> P[PyMuPDF parser]
    P --> G

    subgraph G[LangGraph career workflow - shared CareerState]
        A1[1. Resume Analyzer] --> A2[2. Role Recommender]
        A2 --> A3[3. Job Scout]
        A3 -- fewer than 3 jobs: broaden and retry --> A3
        A3 -- enough jobs --> A4[4. Skill Gap Analyst]
        A4 --> A5[5. Roadmap Planner]
        A5 --> A6[6. Career Advisor]
    end

    A3 <--> J[(Job APIs + cache)]
    A3 <--> F[(FAISS index)]
    G --> DB[(MongoDB)]
    A1 & A2 & A4 & A5 & A6 <--> LLM[Gemini API]

    UI -->|answers| IAPI[FastAPI /interview]
    subgraph I[LangGraph interview workflow]
        E[Evaluate answer] -->|weak answer| FU[Adaptive follow-up]
        E -->|more questions| NQ[Next question]
        E -->|plan finished| FIN[Final report]
    end
    IAPI --> I
    I <--> QB[(Question bank in FAISS)]
```

### The agents

| # | Agent | What it does | Tools |
|---|---|---|---|
| 1 | **Resume Analyzer** | Pulls out a structured profile (contact, education, skills, projects, internships). Combines Gemini extraction with a rule-based parser and maps skills to an industry taxonomy. Gives an explainable ATS-style score with tips. | PyMuPDF, Gemini, skills taxonomy |
| 2 | **Role Recommender** | Scores 12 industry role profiles by weighted skill overlap (required ×2, preferred ×1). Gemini then re-ranks the top roles and explains each one using evidence from the resume. | Role profiles, Gemini |
| 3 | **Job Scout** | Builds search queries from the roles and calls the job APIs. Ranks the jobs with **FAISS semantic similarity (40%) + explicit skill overlap (60%)**. If it finds too few jobs, it **loops** back and broadens the search (a conditional edge). | Job APIs, FAISS, MongoDB cache |
| 4 | **Skill Gap Analyst** | Mixes role requirements with how often each skill appears in the top matching job posts. Outputs the match %, matched skills and missing skills ranked High/Medium/Low, each with a reason. | Gemini |
| 5 | **Roadmap Planner** | Builds an N-week plan sized to the student's weekly hours: topics, tasks, mini-projects, milestones and a capstone. **Learning links come from a curated table, never from the LLM**, so they are not hallucinated. | Gemini, resource table |
| 6 | **Career Advisor** | Writes the final short, motivating summary with next steps. | Gemini |
| 7 | **Interview Coach** | Builds a personal question plan: an intro question, a question about the student's own project, and technical/HR questions retrieved with FAISS (RAG) from a bank of 46 questions. Each answer goes through its own LangGraph: **evaluate → follow-up / next / finish**. | FAISS, Gemini |

**Model fallback:** if Gemini answers 503 (high demand), 429 (rate limit) or 404 (model retired), the call is retried once. It then moves to the next model in `GEMINI_FALLBACK_MODELS`. A busy model is skipped for 60 s so later calls don't wait on it again. The Agent trace shows which model answered each step.

**Graceful degradation:** each agent has a deterministic rule-based fallback. Without a Gemini key, with MongoDB down, without FAISS or with no internet, the system still runs end to end. The UI shows which mode each agent used (`gemini` or `rules`) in the *Agent trace*.

---

## 📁 Project structure

```
AI-Career-Placement-Agent/
├── backend/
│   ├── main.py               # FastAPI app & REST endpoints
│   ├── config.py             # settings from .env
│   ├── llm.py                # Gemini wrapper (generate / JSON / embeddings)
│   ├── database.py           # MongoDB + in-memory fallback
│   ├── vector_store.py       # FAISS vector store
│   ├── agents/
│   │   ├── state.py          # shared CareerState (TypedDict)
│   │   ├── graph.py          # LangGraph workflow wiring
│   │   ├── resume_agent.py   # 1. Resume Analyzer
│   │   ├── role_agent.py     # 2. Role Recommender
│   │   ├── job_agent.py      # 3. Job Scout
│   │   ├── skill_gap_agent.py# 4. Skill Gap Analyst
│   │   ├── roadmap_agent.py  # 5. Roadmap Planner
│   │   ├── advisor_agent.py  # 6. Career Advisor
│   │   └── interview_agent.py# 7. Interview Coach (own LangGraph)
│   ├── tools/
│   │   ├── pdf_parser.py     # PyMuPDF text + section/field extraction
│   │   ├── job_sources.py    # Remotive / Adzuna / JSearch / sample feed
│   │   ├── skills_taxonomy.py# ~100 skills, 12 roles, curated resources
│   │   └── question_bank.py  # 46 interview questions with key points
│   └── data/sample_jobs.json # demo job feed (clearly marked sample data)
├── frontend/app.py           # Streamlit UI (7 tabs)
├── scripts/                  # make_sample_resume.py, build_n8n_workflows.py
├── samples/sample_resume.pdf # fictional resume for demos
│   ├── auth.py               # sign-in: bcrypt passwords, JWT tokens
│   └── events.py             # platform events -> n8n webhook (report emails)
├── n8n/                      # n8n workflows (workflows/), email templates (src/), setup guide
├── docs/TEAM_PLAN.md         # remaining work & deployment plan
├── tests/                    # offline tests (pipeline, LLM fallback, events)
├── Dockerfile / docker-compose.yml
├── .github/workflows/ci.yml  # runs tests on every push / PR
├── requirements.txt
├── .env.example
├── run_backend.(bat|sh) / run_frontend.(bat|sh)
```

---

## 🚀 Setup & run (Windows)

> Use **Python 3.12** (3.11 also works). Brand-new versions like 3.15 do not have ready-made wheels yet for `faiss-cpu` and some LangGraph dependencies. If you have the Python Install Manager, run `py install 3.12` to get it. If FAISS ever fails to import, the app switches to NumPy similarity search automatically.

```bash
cd AI-Career-Placement-Agent
py -V:3.12 -m venv .venv
.venv\Scripts\activate
pip install -r requirements.txt
copy .env.example .env
```

Edit `.env` and set `GEMINI_API_KEY` (free key from https://aistudio.google.com/apikey) and `JWT_SECRET` (any long random string: `python -c "import secrets; print(secrets.token_urlsafe(48))"`).
Optional: start MongoDB (`mongod`) and add Adzuna / JSearch keys for more live jobs.

Run the backend and the frontend in **two terminals**:

```bash
run_backend.bat
```

```bash
run_frontend.bat
```

* Frontend: http://localhost:8501 (create an account on the sign-in screen)
* API docs (Swagger): http://localhost:8000/docs

Make a demo resume (already included in `samples/`):

```bash
python scripts/make_sample_resume.py
```

Run the tests (offline: they need no API keys or network):

```bash
python -m pytest -q
```

---

### Run with Docker (backend + frontend + MongoDB + n8n)

```bash
copy .env.example .env      # then fill in GEMINI_API_KEY
docker compose up --build
```

---

## 🔌 REST API

| Method | Endpoint | Description |
|---|---|---|
| GET | `/health` | LLM / DB / vector backend / automation status (public) |
| POST | `/auth/register` | `{name, email, password}` returns `{token, user}` |
| POST | `/auth/login` | `{email, password}` returns `{token, user}` |
| GET | `/auth/me` | The signed-in user |
| GET | `/roles` | Role profiles |
| POST | `/analyze` | multipart: `file` (PDF), `target_role`, `location`, `weeks`, `hours_per_week`. Runs the full agent graph |
| GET | `/analyses` · `/analyses/{id}` | History of saved analyses (MongoDB) |
| POST | `/jobs/search` | `{query, location, skills}`. Search and rank jobs |
| POST | `/interview/start` | `{analysis_id, role, num_questions, mode: mixed/technical/hr}` |
| POST | `/interview/{id}/answer` | `{answer}` returns the evaluation and the next or follow-up question |
| POST | `/interview/{id}/finish` | End early and get the report |
| GET | `/interview/{id}` | Full interview transcript |
| GET | `/reports/weekly` | Per-user activity of the last 7 days, for the n8n weekly digest (header `X-Webhook-Secret`) |

All endpoints except `/health`, `/roles`, `/auth/register`, `/auth/login` and `/reports/weekly` need `Authorization: Bearer <token>`. Every user only sees their own analyses and interviews.

**MongoDB collections:** `users`, `analyses`, `interviews`, `job_cache`.

---

## 📬 Automation (n8n)

The backend sends an event to `N8N_WEBHOOK_URL` when a user signs up, finishes a resume analysis or finishes a mock interview. Two ready-made n8n workflows (in `n8n/workflows/`) turn these into emails:

* **Event emails:** a welcome mail, a career report (scores, skills to learn, top jobs) and interview feedback
* **Weekly digest:** every Monday at 9:00 each active user gets a progress summary

Setup steps are in [`n8n/README.md`](n8n/README.md).

## 🗺️ Roadmap & team plan

Sign-in and the n8n report emails are done. Deployment is next. See [`docs/TEAM_PLAN.md`](docs/TEAM_PLAN.md).

---

## ⚖️ Responsible & permitted data use

* Jobs come only from **official / public APIs** (Remotive public API, Adzuna developer API, JSearch on RapidAPI) or the bundled sample feed. There is **no scraping** of sites that forbid it. Results are cached to respect rate limits. Remotive asks that you link back to the original posting, and the UI does this.
* The sample jobs and sample resume are **fictional demo data** and are clearly labelled.
* Resumes are personal data. They are stored only in your own MongoDB, and API keys stay in `.env`, which git ignores.

## 🔭 Future scope

Voice-based interviews (speech-to-text), resume rewriting/export, LinkedIn profile review, company-specific question sets, aptitude tests, multilingual support, and a placement-cell dashboard for faculty.
