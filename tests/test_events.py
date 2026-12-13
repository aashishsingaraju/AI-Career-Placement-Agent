"""The n8n event hook must never break the API, and must send the right payload."""
from backend import events
from backend.config import settings


def test_emit_without_webhook_is_noop(monkeypatch):
    monkeypatch.setattr(settings, "N8N_WEBHOOK_URL", "")
    called = []
    monkeypatch.setattr(events, "_post", lambda p: called.append(p))
    payload = events.emit_event("analysis.completed", {"analysis_id": "x"})
    assert payload["event"] == "analysis.completed"
    assert payload["data"] == {"analysis_id": "x"}
    assert payload["user"] is None
    assert called == []


def test_emit_posts_with_secret(monkeypatch):
    monkeypatch.setattr(settings, "N8N_WEBHOOK_URL", "http://n8n.test/webhook/x")
    monkeypatch.setattr(settings, "N8N_WEBHOOK_SECRET", "s3cret")
    sent = {}

    class Resp:
        status_code = 200

    def fake_post(url, json, headers, timeout):
        sent.update(url=url, json=json, headers=headers)
        return Resp()

    monkeypatch.setattr(events.requests, "post", fake_post)
    payload = events.build_payload("interview.completed", {"interview_id": "i1"}, {"email": "a@b.c"})
    events._post(payload)
    assert sent["url"] == "http://n8n.test/webhook/x"
    assert sent["headers"]["X-Webhook-Secret"] == "s3cret"
    assert sent["json"]["user"]["email"] == "a@b.c"
