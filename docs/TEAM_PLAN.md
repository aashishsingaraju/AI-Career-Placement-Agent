# AI Career & Placement Agent: completion and deployment plan

Repository: https://github.com/aashishsingaraju/AI-Career-Placement-Agent

This plan covers the work left to finish the project and how to deploy it. Read sections 1 to 3 first, then the section for your own workstream.

> **Status, 14 Dec 2026:** Workstreams A (sign-in) and B (n8n emails, including the weekly-digest and welcome-email stretch goals) are **done** and tested (21 automated tests, plus a live run of both n8n workflows). Only **deployment (section 6)** is left. Sections 4 and 5 now describe what was built, so you can review or extend it.

---

## 1. Where the project stands

The core agentic system works end to end and is tested (`python -m pytest -q`, 14 tests, all passing, no API keys needed).

| Done | Details |
|---|---|
| Multi-agent pipeline (LangGraph) | Resume Analyzer → Role Recommender → Job Scout (with retry loop) → Skill Gap → Roadmap → Career Advisor |
| Mock interview agent | Its own LangGraph: evaluate → follow-up / next question / final report |
| LLM | Gemini with retry, model fallback and rule-based fallback when there is no key |
| Backend | FastAPI, see `/docs` for the REST API |
| Frontend | Streamlit, 7 tabs (`frontend/app.py`) |
| Storage | MongoDB with automatic in-memory fallback |
| Job search | Remotive, Adzuna, JSearch APIs + bundled sample data, ranked with FAISS |
| **New: event hook for n8n** | `backend/events.py` POSTs `analysis.completed` and `interview.completed` to `N8N_WEBHOOK_URL` (non-blocking, with a shared secret) |
| **New: deployment files** | `Dockerfile`, `docker-compose.yml` (backend + frontend + MongoDB + n8n), GitHub Actions CI (`.github/workflows/ci.yml`) |

| **Done: sign-in** | `backend/auth.py` (bcrypt + JWT), `/auth/register`, `/auth/login`, `/auth/me`, Streamlit sign-in screen, every analysis and interview is private to its user |
| **Done: n8n emails** | `n8n/workflows/`: welcome, career report and interview feedback emails + a Monday weekly digest (`GET /reports/weekly`). Templates in `n8n/src/` |

**What's left:**

1. **Deployment:** host everything publicly for the demo (section 6).

---

## 2. Who does what

| Workstream | Owner | Branch | Depends on |
|---|---|---|---|
| A. Sign-in / authentication | Teammate 1 | `feature/auth` | n/a |
| B. n8n report emails | Teammate 2 | `feature/n8n-reports` | Can start right away with test payloads. Real recipient emails need A |
| C. Integration, deployment, final testing | Aashish | `main` | A + B merged |

The only shared contract between A and B is the `user` object in the event payload: `{"id", "email", "name"}`. Agree on it once and don't change it.

---

## 3. Team rules (Git)

1. Clone the repo, then `copy .env.example .env` and add your own keys. **Never commit `.env`** (it is in `.gitignore`).
2. Work only on your feature branch, never push directly to `main`.
   ```bash
   git checkout -b feature/auth
   # ...work...
   git add . && git commit -m "auth: add login endpoint"
   git push -u origin feature/auth
   ```
3. Open a Pull Request into `main`. CI runs the tests automatically, so the PR must be green before it's merged.
4. Pull `main` often (`git pull origin main`) so that merges stay small.
5. Add tests for new code in `tests/`. They must run offline (see `tests/conftest.py`).

Local setup (Python 3.12):
```bash
py -V:3.12 -m venv .venv
.venv\Scripts\activate
pip install -r requirements.txt
run_backend.bat        # terminal 1 -> http://localhost:8000/docs
run_frontend.bat       # terminal 2 -> http://localhost:8501
```
Or run the whole stack with Docker: `docker compose up --build`

---

## 4. Workstream A: Sign-in page (Teammate 1)

### Recommended approach
Use email + password accounts with **JWT tokens issued by the FastAPI backend**, and a login/register screen in Streamlit. This keeps auth in one place and works the same on any deployment host. Google sign-in is an optional extra once the basics work.

### Tasks

**Backend**
1. Add dependencies to `requirements.txt`: `pyjwt`, `bcrypt` (or `passlib[bcrypt]`), `email-validator`.
2. Add settings to `backend/config.py` and `.env.example`: `JWT_SECRET` (long random string), `JWT_EXPIRE_MINUTES=1440`.
3. Create `backend/auth.py`:
   - `hash_password()` / `verify_password()` with bcrypt
   - `create_token(user_id)` / `decode_token(token)` with PyJWT
   - FastAPI dependency `get_current_user()` that reads the `Authorization: Bearer <token>` header and returns the user (or raises 401)
4. Add a `users` collection: `{_id, name, email (unique, lowercase), password_hash, created_at}`. Add a unique index on `email` in `database.py`, plus a small `find_one(collection, query)` helper because `Database` currently only gets by id.
5. Add these endpoints in `backend/main.py`:
   - `POST /auth/register` `{name, email, password}` → `{token, user}`
   - `POST /auth/login` `{email, password}` → `{token, user}`
   - `GET /auth/me` → current user
6. Protect existing endpoints with `Depends(get_current_user)`:
   - `/analyze` saves `user_id` on the analysis
   - `/analyses` returns **only the current user's** analyses (this needs a filter in `Database.list`)
   - `/analyses/{id}` and `/interview/*` return 404 if the record belongs to someone else
7. Pass the user into the events: `emit_event("analysis.completed", ..., user={"id": u["_id"], "email": u["email"], "name": u["name"]})`. Do the same for both `interview.completed` calls.

**Frontend (`frontend/app.py`)**
1. If `st.session_state.token` is missing, show a Login / Register screen (two tabs, `st.form`) and `st.stop()` before the main app.
2. After login, store `token` and `user` in `st.session_state`.
3. Update the `api()` helper to send `headers={"Authorization": f"Bearer {token}"}`, and on a 401 response clear the session and rerun.
4. Show "Signed in as …" and a **Log out** button in the sidebar.

**Tests**: register → login → `/auth/me`; a request without a token gets 401; user A cannot read user B's analysis.

### Done when
- [x] A new user can register, log in, log out and log in again
- [x] Analyses and interviews are private to each user
- [x] Events sent to n8n contain the real `user.email`
- [x] Passwords are stored only as bcrypt hashes, and `JWT_SECRET` is only in `.env` / host settings
- [x] Tests pass in CI

---

## 5. Workstream B: n8n custom report emails (Teammate 2)

### How it fits together
```
Student acts on platform → FastAPI → emit_event() ──POST──> n8n Webhook
                                                             │
                                          check X-Webhook-Secret
                                                             │
                                              Switch on "event"
                                   ┌─────────────────────────┴───────────────────────┐
                        analysis.completed                                  interview.completed
                   build "Career Report" HTML                         build "Interview Feedback" HTML
                                   └──────────────> Send Email (Gmail / SMTP) <──────┘
```
The backend side is already done. The full payload reference is in `n8n/README.md`.

### Tasks
1. **Run n8n locally:** `docker compose up n8n` (opens http://localhost:5678), or `npx n8n`.
2. **Webhook node:** POST, path `career-agent-events`, respond "Immediately".
   - The test URL is `/webhook-test/career-agent-events`, and the production URL (after you activate the workflow) is `/webhook/career-agent-events`.
3. **Security check:** add an IF node that compares `{{$json.headers["x-webhook-secret"]}}` with the secret. Stop if it doesn't match.
4. **Switch node** on `{{$json.body.event}}`.
5. **Career Report email** (`analysis.completed`), built in a Code or HTML node, should include:
   - greeting with `student_name`, `target_role`, resume score, skill match %
   - top missing skills (as a list) and the recommended roles
   - the top 5 jobs with links
   - the advisor summary and a "Practise a mock interview" call to action
6. **Interview Feedback email** (`interview.completed`) should include the overall score, verdict, strong and weak topics, and the summary.
7. **Send Email node:** use the Gmail node (OAuth2) or SMTP (a Gmail App Password works). Send to `{{$json.body.user.email}}`. Until sign-in is merged, use a fixed test address.
8. Skip sending (no error) when `user` is null.
9. **Test** with the `curl` command in `n8n/README.md`, then from the real app by setting `N8N_WEBHOOK_URL` in `.env`.
10. **Export** each workflow (`… → Download`) to `n8n/workflows/*.json` and commit it. **Remove credentials before committing**, because n8n exports don't include secrets but double-check anyway.

How to import and configure the finished workflows: see `n8n/README.md`.

### Stretch goals (if time permits): weekly digest and welcome email are done
- **Weekly progress digest:** a Schedule trigger → HTTP Request to a new backend endpoint (e.g. `GET /reports/weekly`, protected by the same secret) → one email per user with that week's activity.
- Log every sent email to a Google Sheet for the demo.
- A `user.registered` welcome email (Teammate 1 adds the `emit_event` call, and you add the branch).

### Done when
- [x] Analysing a resume sends a formatted Career Report email to the signed-in user within a minute
- [x] Finishing an interview sends an Interview Feedback email
- [x] Requests with a wrong secret are rejected
- [x] Workflow JSON files are committed in `n8n/workflows/`

---

## 6. Workstream C: Integration and deployment (Aashish)

### Recommended hosting (free or cheap tiers, good for a student demo)

| Part | Host | Notes |
|---|---|---|
| Database | **MongoDB Atlas** (free shared cluster) | Copy its `mongodb+srv://…` connection string into `MONGO_URI` |
| Backend (FastAPI) | **Render** web service from the repo's `Dockerfile` | Free instances sleep when idle, so the first request after a pause is slow. Open the site a minute before the demo |
| Frontend (Streamlit) | **Streamlit Community Cloud** | Deploys straight from GitHub. Main file `frontend/app.py`, Python 3.12 |
| n8n | **n8n Cloud** (trial), or self-host on Railway / Render / a small VM with a persistent volume | n8n needs persistent storage, because otherwise workflows and credentials are lost on restart |

Check each provider's current free-tier limits before you pick. An alternative is to run everything with `docker compose` on one small VM (AWS / GCP / Azure student credits).

### Deployment steps (in order)
1. **MongoDB Atlas:** create a free cluster and a database user. Under Network Access, allow `0.0.0.0/0` for the demo, then copy the connection string.
2. **n8n:** create the instance, import the workflows from `n8n/workflows/`, add email credentials, **activate** the workflow, and copy the **production** webhook URL.
3. **Backend on Render:** New → Web Service → connect the GitHub repo → Runtime: Docker. Then set these environment variables:
   | Variable | Value |
   |---|---|
   | `GEMINI_API_KEY` | your key |
   | `MONGO_URI` | Atlas string |
   | `DB_BACKEND` | `mongodb` |
   | `JWT_SECRET` | long random string |
   | `N8N_WEBHOOK_URL` | n8n production webhook URL |
   | `N8N_WEBHOOK_SECRET` | same secret as in n8n |
   | `CORS_ORIGINS` | frontend URL |
   | `ADZUNA_APP_ID` / `ADZUNA_APP_KEY` / `JSEARCH_API_KEY` | optional |

   Render provides `$PORT`, which the Dockerfile already uses. Check `https://<backend>.onrender.com/health`.
4. **Frontend on Streamlit Cloud:** New app → repo, branch `main`, file `frontend/app.py` → Advanced settings: Python 3.12. Add a secret `BACKEND_URL = "https://<backend>.onrender.com"`. Top-level Streamlit secrets are also exposed as environment variables, which the app reads.
5. Update `CORS_ORIGINS` on the backend to the Streamlit URL.
6. **Smoke test in production:** register → upload `samples/sample_resume.pdf` → check that the email arrives → run a 3-question interview → check that the feedback email arrives → log in as a second user and confirm you can't see the first user's data.
7. Add the live links to the top of `README.md`.

### Before the demo
- [ ] All PRs merged and CI is green on `main`
- [ ] No secrets in the repo (`git log -p | findstr /i "api_key mongodb+srv"` finds nothing real)
- [ ] Backend warmed up (open `/health`) 2 minutes before presenting
- [ ] A backup demo: `docker compose up` on a laptop in case the hosting is slow
- [ ] Demo script: sign up → upload resume → agent trace → jobs → roadmap → mock interview → show both emails in the inbox

---

## 7. Suggested timeline

| Phase | Teammate 1 (Auth) | Teammate 2 (n8n) | Aashish |
|---|---|---|---|
| Days 1–2 | Backend auth module, endpoints, tests | n8n running, webhook + secret check, test with curl | Repo pushed, collaborators added, Atlas + Render accounts set up |
| Days 3–4 | Streamlit login UI, per-user data | Both email templates working with a test address | First deployment of the current `main` (without auth) |
| Day 5 | PR → review → merge | Switch to `user.email`, export workflows, PR → merge | Deploy n8n, connect the webhook |
| Day 6 | Bug fixes | Stretch: weekly digest | Full production smoke test, update README |
| Day 7 | Joint demo rehearsal (all three) | | |

---

## 8. Risks and how to handle them

| Risk | Mitigation |
|---|---|
| Gemini rate limits during the demo | Fallback models + rule-based mode are already built in. Use your own key and don't share it |
| Free backend sleeps | Warm it up before the demo, and keep the Docker Compose backup |
| Emails land in spam | Send from a real Gmail account via OAuth2/App Password with a plain subject. Check the spam folder in the rehearsal |
| Merge conflicts in `main.py` / `app.py` | Small, frequent PRs. Auth owns the route decorators and n8n only touches `n8n/` |
| Leaked keys | `.env` is git-ignored. If a key is ever pushed, revoke it immediately |
