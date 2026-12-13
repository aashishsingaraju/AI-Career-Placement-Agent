# n8n automation (custom report emails)

The backend sends a POST to `N8N_WEBHOOK_URL` after key user actions (see `backend/events.py`).
Build the email workflows in n8n and **export them as JSON into `n8n/workflows/`** so they are versioned with the code.

## Events

| Event | When | `data` contains |
|---|---|---|
| `analysis.completed` | a resume is analysed (`POST /analyze`) | `analysis_id`, `student_name`, `target_role`, `resume_score`, `match_percent`, `missing_skills[]`, `recommended_roles[]`, `top_jobs[] {title, company, url}`, `summary` |
| `interview.completed` | a mock interview ends (last answer or `POST /interview/{id}/finish`) | `interview_id`, `analysis_id`, `role`, `answered`, `report {overall_score, verdict, strong_topics, weak_topics, summary, ...}` |

Envelope:

```json
{
  "event": "analysis.completed",
  "occurred_at": "2026-12-13T12:00:00+00:00",
  "user": {"id": "...", "email": "student@example.com", "name": "..."},
  "data": { "...": "..." }
}
```

`user` is `null` until sign-in is implemented. The request carries the header `X-Webhook-Secret: <N8N_WEBHOOK_SECRET>`.

## Test without the app

```bash
curl -X POST "http://localhost:5678/webhook-test/career-agent-events" \
  -H "Content-Type: application/json" -H "X-Webhook-Secret: change-me" \
  -d '{"event":"analysis.completed","occurred_at":"2026-12-13T12:00:00Z","user":{"email":"you@example.com","name":"Test"},"data":{"student_name":"Test","target_role":"Data Scientist","resume_score":82,"match_percent":70,"missing_skills":["Docker","SQL"],"recommended_roles":["Data Scientist"],"top_jobs":[],"summary":"..."}}'
```
