# n8n automation (custom report emails)

The backend POSTs an event to `N8N_WEBHOOK_URL` after key user actions (`backend/events.py`).
Two workflows in `n8n/workflows/` turn these into HTML emails:

| Workflow file | Trigger | Emails |
|---|---|---|
| `career-agent-event-emails.json` | Webhook `POST /webhook/career-agent-events` | Welcome (sign-up), Career report (analysis done), Interview feedback (interview done) |
| `career-agent-weekly-digest.json` | Every Monday 09:00 (Asia/Kolkata) | Weekly progress digest for each user active in the last 7 days (calls `GET /reports/weekly`) |

```
Backend ──POST event──> [Platform event] ──> [Build email] ──> [Send email]
                         (Webhook, Header Auth)  (Code node)     (SMTP)

[Every Monday 9:00] ──> [Get weekly report] ──> [Build digest emails] ──> [Send email]
                         GET /reports/weekly       (Code node)             (SMTP)
```

## Set up (about 10 minutes)

1. **Start n8n**: `docker compose up n8n` and open http://localhost:5678 (or use n8n Cloud). Create the owner account.
2. **Create 2 credentials** (Overview → Credentials → Create):
   - **Header Auth**, named `Career Agent webhook secret`: Name = `X-Webhook-Secret`, Value = the same value as `N8N_WEBHOOK_SECRET` in the backend `.env`.
   - **SMTP**, named `Career Agent SMTP`. For Gmail: Host `smtp.gmail.com`, Port `465`, SSL/TLS on, User = your Gmail address, Password = a Gmail **App Password** (Google Account → Security → 2-Step Verification → App passwords).
3. **Import both workflows**: Workflows → ⋯ → *Import from File* → pick each file in `n8n/workflows/`.
4. In each workflow, open the nodes with a warning icon and select the credential you created (the names match).
5. Open both **Build …** Code nodes and edit the two lines at the top:
   - `FROM`: the sender, which must be the Gmail/SMTP account from step 2
   - `APP_URL`: your Streamlit URL (http://localhost:8501 locally)
6. Weekly digest only: in **Get weekly report**, set the URL to your backend:
   - `http://backend:8000/reports/weekly` inside docker-compose (the default)
   - `http://host.docker.internal:8000/reports/weekly` if n8n runs in Docker but the backend runs with `run_backend.bat`
   - `https://<your-backend>.onrender.com/reports/weekly` after deployment
7. **Activate** both workflows (toggle top-right). Copy the **Production URL** of the *Platform event* node.
8. In the backend `.env`, set:
   ```
   N8N_WEBHOOK_URL=http://localhost:5678/webhook/career-agent-events
   N8N_WEBHOOK_SECRET=<same value as the Header Auth credential>
   ```
   Inside docker-compose the backend already uses `http://n8n:5678/webhook/career-agent-events`. Restart the backend; `/health` now shows `"automation": "n8n"`.

## Test

- Sign up in the app → welcome email. Analyse a resume → career report. Finish a mock interview → feedback email.
- Weekly digest: open the workflow and click **Execute workflow** to send it now instead of waiting for Monday.
- Without the app (the workflow must be active):
  ```bash
  curl -X POST "http://localhost:5678/webhook/career-agent-events" \
    -H "Content-Type: application/json" -H "X-Webhook-Secret: <your secret>" \
    -d '{"event":"user.registered","occurred_at":"2026-12-14T12:00:00Z","user":{"id":"1","email":"you@example.com","name":"Test"},"data":{}}'
  ```
  A wrong or missing secret returns `403` and nothing is sent.

## Change the email templates

The HTML of every email lives in `n8n/src/event_emails.js` and `n8n/src/weekly_digest.js`. Either edit the Code node in n8n and re-export the workflow, or edit the `.js` file and rebuild the workflow files:

```bash
python scripts/build_n8n_workflows.py
```

then re-import them. Exported workflows reference credentials by name only and never contain the secret values.

## Event payloads

Envelope (header `X-Webhook-Secret: <N8N_WEBHOOK_SECRET>`):

```json
{
  "event": "analysis.completed",
  "occurred_at": "2026-12-14T12:00:00+00:00",
  "user": {"id": "...", "email": "student@example.com", "name": "..."},
  "data": { "...": "..." }
}
```

| Event | When | `data` contains |
|---|---|---|
| `user.registered` | account created (`POST /auth/register`) | `name` |
| `analysis.completed` | a resume is analysed (`POST /analyze`) | `analysis_id`, `student_name`, `target_role`, `resume_score`, `match_percent`, `missing_skills[]`, `recommended_roles[]`, `top_jobs[] {title, company, url}`, `summary` |
| `interview.completed` | a mock interview ends (last answer or `POST /interview/{id}/finish`) | `interview_id`, `analysis_id`, `role`, `answered`, `report {overall_score, verdict, strong_topics, weak_topics, summary, ...}` |

`GET /reports/weekly` (same header) returns `{period_start, period_end, users: [{user, analyses, interviews_completed, latest_target_role, latest_match_percent, latest_resume_score, average_interview_score, weak_topics}]}`.
