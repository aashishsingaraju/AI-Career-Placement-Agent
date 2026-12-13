"""Thin wrapper around the Gemini API (google-genai SDK).

Every agent calls the LLM through this module. If no API key is configured
(or every attempt fails), methods return ``None`` and the agent uses its
rule-based fallback, so the system never crashes because of the LLM.

Resilience:
  * transient errors (429 rate limit, 5xx "high demand", timeouts) are
    retried with a short back-off,
  * if a model keeps failing (or is retired - 404), the next model in
    GEMINI_FALLBACK_MODELS is tried,
  * a failing model is put on a cool-down so later calls skip it straight away
    instead of waiting on it again.
"""
from __future__ import annotations

import json
import logging
import re
import time
from typing import Any, Callable

from .config import settings

log = logging.getLogger(__name__)

TRANSIENT_CODES = {408, 429, 500, 502, 503, 504}
RETIRED_COOLDOWN = 6 * 3600  # model not found -> skip it for a long time


def parse_json(text: str | None) -> Any:
    """Parse JSON from an LLM response, tolerating ```json fences / extra text."""
    if not text:
        return None
    text = text.strip()
    text = re.sub(r"^```(?:json)?\s*", "", text)
    text = re.sub(r"\s*```$", "", text)
    try:
        return json.loads(text)
    except json.JSONDecodeError:
        match = re.search(r"(\{.*\}|\[.*\])", text, re.S)
        if match:
            try:
                return json.loads(match.group(1))
            except json.JSONDecodeError:
                pass
    log.warning("Could not parse JSON from LLM output")
    return None


def error_code(exc: Exception) -> int | None:
    """HTTP status of a google-genai APIError (or parsed from its message)."""
    code = getattr(exc, "code", None)
    if isinstance(code, int):
        return code
    match = re.search(r"\b([45]\d\d)\b", str(exc))
    return int(match.group(1)) if match else None


class GeminiLLM:
    def __init__(self) -> None:
        self.client = None
        self._types = None
        self.last_model: str | None = None
        self._cooldown: dict[str, float] = {}
        if settings.GEMINI_API_KEY:
            try:
                from google import genai
                from google.genai import types

                # A request timeout matters: without it a stalled call blocks forever
                # and the retry / fallback logic never gets a chance to run.
                self.client = genai.Client(
                    api_key=settings.GEMINI_API_KEY,
                    http_options=types.HttpOptions(timeout=int(settings.GEMINI_TIMEOUT * 1000)),
                )
                self._types = types
                log.info("Gemini client ready (models=%s)", self.models)
            except Exception as exc:  # pragma: no cover - depends on env
                log.warning("Gemini SDK unavailable, using rule-based mode: %s", exc)

    @property
    def available(self) -> bool:
        return self.client is not None

    @property
    def mode(self) -> str:
        return "gemini" if self.available else "rules"

    @property
    def models(self) -> list[str]:
        """Primary model followed by fallbacks, without duplicates."""
        names = [settings.GEMINI_MODEL] + [m.strip() for m in settings.GEMINI_FALLBACK_MODELS.split(",")]
        return list(dict.fromkeys(n for n in names if n))

    def _with_fallback(self, models: list[str], call: Callable[[str], Any], what: str) -> Any:
        now = time.time()
        ready = [m for m in models if self._cooldown.get(m, 0) <= now]
        # If every model is cooling down, try them all anyway rather than give up.
        for model in ready or models:
            for attempt in range(settings.GEMINI_MAX_RETRIES + 1):
                try:
                    result = call(model)
                    self._cooldown.pop(model, None)
                    self.last_model = model
                    return result
                except Exception as exc:
                    code = error_code(exc)
                    transient = code is None or code in TRANSIENT_CODES
                    if transient and attempt < settings.GEMINI_MAX_RETRIES:
                        delay = settings.GEMINI_RETRY_DELAY * (attempt + 1)
                        log.info("Gemini %s on %s got %s - retrying in %.1fs", what, model, code or type(exc).__name__, delay)
                        time.sleep(delay)
                        continue
                    if transient or code == 404:
                        wait = RETIRED_COOLDOWN if code == 404 else settings.GEMINI_COOLDOWN_SECONDS
                        self._cooldown[model] = time.time() + wait
                        log.warning("Gemini %s: %s unavailable (%s) - trying next model", what, model, code or type(exc).__name__)
                        break
                    # 400 / 401 / 403 etc.: bad request or bad key - other models won't help.
                    log.warning("Gemini %s failed on %s: %s", what, model, exc)
                    return None
        log.warning("Gemini %s failed on all models %s - using rule-based fallback", what, ready or models)
        return None

    def generate(
        self,
        prompt: str,
        system: str | None = None,
        temperature: float = 0.4,
        json_mode: bool = False,
    ) -> str | None:
        if not self.available:
            return None
        config = self._types.GenerateContentConfig(
            system_instruction=system,
            temperature=temperature,
            response_mime_type="application/json" if json_mode else None,
        )

        def call(model: str) -> str | None:
            return self.client.models.generate_content(model=model, contents=prompt, config=config).text

        return self._with_fallback(self.models, call, "generate")

    def generate_json(
        self, prompt: str, system: str | None = None, temperature: float = 0.2
    ) -> Any:
        return parse_json(self.generate(prompt, system, temperature, json_mode=True))

    def embed(self, texts: list[str]) -> list[list[float]] | None:
        """Return Gemini embeddings, or None so callers can fall back.

        Only the configured embedding model is used (with retries): mixing
        models would put vectors of one index in different spaces.
        """
        if not self.available or not texts:
            return None

        def call(model: str) -> list[list[float]]:
            vectors: list[list[float]] = []
            for start in range(0, len(texts), 50):
                batch = [t[:8000] for t in texts[start : start + 50]]
                response = self.client.models.embed_content(model=model, contents=batch)
                vectors.extend(list(e.values) for e in response.embeddings)
            return vectors

        return self._with_fallback([settings.GEMINI_EMBED_MODEL], call, "embed")


llm = GeminiLLM()
