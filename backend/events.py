"""Outbound platform events for automation (n8n).

The backend calls ``emit_event`` after important user actions. If
``N8N_WEBHOOK_URL`` is set, the event is POSTed to that n8n Webhook node in a
background thread, so a slow or offline n8n never slows down or breaks the API.
If it is not set, events are only logged.

Payload sent to n8n:
    {
      "event": "analysis.completed",      # see EVENTS below
      "occurred_at": "2026-12-13T12:00:00+00:00",
      "user": {"id": ..., "email": ..., "name": ...} | null,   # filled once sign-in exists
      "data": {...}                       # event-specific summary
    }

Header ``X-Webhook-Secret`` carries ``N8N_WEBHOOK_SECRET`` so the n8n workflow
can reject requests that don't come from this backend.
"""
from __future__ import annotations

import logging
import threading
from typing import Any

import requests

from .config import settings
from .database import now_iso

log = logging.getLogger(__name__)

EVENTS = {
    "user.registered",       # new account -> send welcome mail
    "analysis.completed",    # resume analysed -> send "your career report" mail
    "interview.completed",   # mock interview finished -> send interview feedback mail
}


def build_payload(event: str, data: dict[str, Any], user: dict[str, Any] | None = None) -> dict[str, Any]:
    return {"event": event, "occurred_at": now_iso(), "user": user, "data": data}


def _post(payload: dict[str, Any]) -> None:
    headers = {"Content-Type": "application/json"}
    if settings.N8N_WEBHOOK_SECRET:
        headers["X-Webhook-Secret"] = settings.N8N_WEBHOOK_SECRET
    try:
        resp = requests.post(settings.N8N_WEBHOOK_URL, json=payload, headers=headers, timeout=settings.HTTP_TIMEOUT)
        if resp.status_code >= 400:
            log.warning("n8n webhook returned %s for %s", resp.status_code, payload["event"])
    except requests.RequestException as exc:
        log.warning("n8n webhook unreachable for %s: %s", payload["event"], exc)


def emit_event(event: str, data: dict[str, Any], user: dict[str, Any] | None = None) -> dict[str, Any]:
    """Send an event to n8n (non-blocking). Returns the payload for logging/tests."""
    if event not in EVENTS:
        log.warning("Unknown event name %r", event)
    payload = build_payload(event, data, user)
    if not settings.N8N_WEBHOOK_URL:
        log.info("Event %s (n8n not configured, not sent)", event)
        return payload
    threading.Thread(target=_post, args=(payload,), daemon=True).start()
    return payload
