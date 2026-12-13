"""Retry / fallback behaviour of the Gemini wrapper, using a fake client (no network)."""
from types import SimpleNamespace

import pytest

from backend import llm as llm_module
from backend.config import settings
from backend.llm import GeminiLLM


class FakeAPIError(Exception):
    def __init__(self, code: int):
        super().__init__(f"{code} error")
        self.code = code


def make_llm(monkeypatch, behaviour: dict[str, list]):
    """behaviour: model -> list of outcomes per call (an int = raise that HTTP code, a str = reply)."""
    calls: list[str] = []

    def generate_content(model, contents, config):
        calls.append(model)
        outcome = behaviour[model].pop(0) if len(behaviour[model]) > 1 else behaviour[model][0]
        if isinstance(outcome, int):
            raise FakeAPIError(outcome)
        return SimpleNamespace(text=outcome)

    monkeypatch.setattr(settings, "GEMINI_MODEL", "primary")
    monkeypatch.setattr(settings, "GEMINI_FALLBACK_MODELS", "backup1,backup2")
    monkeypatch.setattr(settings, "GEMINI_MAX_RETRIES", 1)
    monkeypatch.setattr(llm_module.time, "sleep", lambda s: None)

    obj = GeminiLLM.__new__(GeminiLLM)
    obj.client = SimpleNamespace(models=SimpleNamespace(generate_content=generate_content))
    obj._types = SimpleNamespace(GenerateContentConfig=lambda **kw: kw)
    obj.last_model = None
    obj._cooldown = {}
    return obj, calls


def test_retry_then_succeed_on_same_model(monkeypatch):
    llm, calls = make_llm(monkeypatch, {"primary": [503, "OK"], "backup1": ["B1"], "backup2": ["B2"]})
    assert llm.generate("hi") == "OK"
    assert calls == ["primary", "primary"]


def test_falls_back_when_primary_busy_and_cools_down(monkeypatch):
    llm, calls = make_llm(monkeypatch, {"primary": [503], "backup1": ["B1"], "backup2": ["B2"]})
    assert llm.generate("hi") == "B1"
    assert calls == ["primary", "primary", "backup1"]
    assert llm.last_model == "backup1"
    # Next call skips the cooling-down primary entirely.
    calls.clear()
    assert llm.generate("again") == "B1"
    assert calls == ["backup1"]


def test_retired_model_404_moves_on_without_retry(monkeypatch):
    llm, calls = make_llm(monkeypatch, {"primary": [404], "backup1": [429], "backup2": ["B2"]})
    assert llm.generate("hi") == "B2"
    assert calls == ["primary", "backup1", "backup1", "backup2"]


def test_bad_key_does_not_try_other_models(monkeypatch):
    llm, calls = make_llm(monkeypatch, {"primary": [400], "backup1": ["B1"], "backup2": ["B2"]})
    assert llm.generate("hi") is None
    assert calls == ["primary"]


def test_all_models_down_returns_none(monkeypatch):
    llm, calls = make_llm(monkeypatch, {"primary": [503], "backup1": [503], "backup2": [500]})
    assert llm.generate("hi") is None
    assert len(calls) == 6


@pytest.mark.parametrize("exc,code", [(FakeAPIError(503), 503), (Exception("429 RESOURCE_EXHAUSTED"), 429), (TimeoutError("timed out"), None)])
def test_error_code(exc, code):
    assert llm_module.error_code(exc) == code
