"""Build the n8n workflow JSON files from the Code-node scripts in n8n/src/.

Edit the email templates in n8n/src/*.js, then run:
    python scripts/build_n8n_workflows.py
and import the files in n8n/workflows/ into n8n (Workflows -> Import from file).

Credentials are referenced by name only (no secrets in the files). After importing,
open each node marked with a warning and pick / create the credential:
  * "Career Agent webhook secret"  (Header Auth: name X-Webhook-Secret, value = N8N_WEBHOOK_SECRET)
  * "Career Agent SMTP"            (SMTP, e.g. Gmail: smtp.gmail.com, port 465, SSL, App Password)
"""
from __future__ import annotations

import json
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
SRC = ROOT / "n8n" / "src"
OUT = ROOT / "n8n" / "workflows"

HEADER_AUTH = {"httpHeaderAuth": {"id": "careerAgentSecret", "name": "Career Agent webhook secret"}}
SMTP = {"smtp": {"id": "careerAgentSmtp", "name": "Career Agent SMTP"}}

# Backend URL used by the weekly digest. Inside docker-compose the backend is reachable as http://backend:8000.
BACKEND_URL = "http://backend:8000"


def send_email_node(node_id: str, position: list[int]) -> dict:
    return {
        "id": node_id,
        "name": "Send email",
        "type": "n8n-nodes-base.emailSend",
        "typeVersion": 2.1,
        "position": position,
        "parameters": {
            "fromEmail": "={{ $json.from }}",
            "toEmail": "={{ $json.to }}",
            "subject": "={{ $json.subject }}",
            "emailFormat": "html",
            "html": "={{ $json.html }}",
            "options": {"appendAttribution": False},
        },
        "credentials": SMTP,
    }


def code_node(node_id: str, name: str, script: str, position: list[int]) -> dict:
    return {
        "id": node_id,
        "name": name,
        "type": "n8n-nodes-base.code",
        "typeVersion": 2,
        "position": position,
        "parameters": {"jsCode": (SRC / script).read_text(encoding="utf-8")},
    }


def event_workflow() -> dict:
    return {
        "name": "Career Agent - event emails",
        "nodes": [
            {
                "id": "evt-webhook",
                "name": "Platform event",
                "type": "n8n-nodes-base.webhook",
                "typeVersion": 2,
                "position": [0, 0],
                "webhookId": "5f0c3b2e-8a7d-4a51-9a52-0c6c2a7e1a01",
                "parameters": {
                    "httpMethod": "POST",
                    "path": "career-agent-events",
                    "authentication": "headerAuth",
                    "responseMode": "onReceived",
                    "options": {},
                },
                "credentials": HEADER_AUTH,
            },
            code_node("evt-build", "Build email", "event_emails.js", [260, 0]),
            send_email_node("evt-send", [520, 0]),
        ],
        "connections": {
            "Platform event": {"main": [[{"node": "Build email", "type": "main", "index": 0}]]},
            "Build email": {"main": [[{"node": "Send email", "type": "main", "index": 0}]]},
        },
        "settings": {"executionOrder": "v1"},
        "active": False,
        "pinData": {},
    }


def weekly_workflow() -> dict:
    return {
        "name": "Career Agent - weekly digest",
        "nodes": [
            {
                "id": "wk-schedule",
                "name": "Every Monday 9:00",
                "type": "n8n-nodes-base.scheduleTrigger",
                "typeVersion": 1.2,
                "position": [0, 0],
                "parameters": {
                    "rule": {"interval": [{"field": "weeks", "weeksInterval": 1, "triggerAtDay": [1],
                                           "triggerAtHour": 9, "triggerAtMinute": 0}]}
                },
            },
            {
                "id": "wk-manual",
                "name": "Send now (test)",
                "type": "n8n-nodes-base.manualTrigger",
                "typeVersion": 1,
                "position": [0, 200],
                "parameters": {},
            },
            {
                "id": "wk-fetch",
                "name": "Get weekly report",
                "type": "n8n-nodes-base.httpRequest",
                "typeVersion": 4.2,
                "position": [260, 0],
                "parameters": {
                    "url": f"{BACKEND_URL}/reports/weekly",
                    "authentication": "genericCredentialType",
                    "genericAuthType": "httpHeaderAuth",
                    "options": {},
                },
                "credentials": HEADER_AUTH,
            },
            code_node("wk-build", "Build digest emails", "weekly_digest.js", [520, 0]),
            send_email_node("wk-send", [780, 0]),
        ],
        "connections": {
            "Every Monday 9:00": {"main": [[{"node": "Get weekly report", "type": "main", "index": 0}]]},
            "Send now (test)": {"main": [[{"node": "Get weekly report", "type": "main", "index": 0}]]},
            "Get weekly report": {"main": [[{"node": "Build digest emails", "type": "main", "index": 0}]]},
            "Build digest emails": {"main": [[{"node": "Send email", "type": "main", "index": 0}]]},
        },
        "settings": {"executionOrder": "v1", "timezone": "Asia/Kolkata"},
        "active": False,
        "pinData": {},
    }


def main() -> None:
    OUT.mkdir(parents=True, exist_ok=True)
    for filename, wf in [("career-agent-event-emails.json", event_workflow()),
                         ("career-agent-weekly-digest.json", weekly_workflow())]:
        (OUT / filename).write_text(json.dumps(wf, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
        print("wrote", OUT / filename)


if __name__ == "__main__":
    main()
