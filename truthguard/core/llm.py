"""LLM client (Gemini API). The key comes from GEMINI_API_KEY / GOOGLE_API_KEY and is sent in a header only.

Default model for the answering experiments: gemini-3.5-flash-lite (the model the 'gemini-flash-lite-latest' alias
resolved to), pinned with no fallback so every call in a run uses the same model. Gemma 4 (gemma-4-26b-a4b-it)
works through the same client but took ~45 s per call and returned 503 'high demand' under parallel load during
testing, so it is not used for the 545-question runs.
"""
from __future__ import annotations

import contextlib
import contextvars
import json
import os
import re
import threading
import time
import urllib.error
import urllib.request

DEFAULT_MODELS = ("gemini-3.5-flash-lite",)    # one pinned model for every call (no fallback), so both systems use the same LLM



# ---- limits on how many calls one question may make (a counter, so nothing can loop without end)
_BUDGET: contextvars.ContextVar = contextvars.ContextVar("llm_budget", default=None)
_QUOTA_OFF_UNTIL = 0.0          # after a "daily quota exhausted" reply, no call is made until this time (seconds since the epoch)
QUOTA_PAUSE_S = 600


class CallBudget:
    """How many model calls one question may make. Calls past the limit are refused, not queued."""

    def __init__(self, limit: int):
        self.limit, self.used, self.refused = int(limit), 0, 0

    def take(self) -> bool:
        if self.used >= self.limit:
            self.refused += 1
            return False
        self.used += 1
        return True


@contextlib.contextmanager
def call_budget(limit: int):
    b = CallBudget(limit)
    token = _BUDGET.set(b)
    try:
        yield b
    finally:
        _BUDGET.reset(token)


class LLMClient:
    def __init__(self, models=DEFAULT_MODELS, timeout: int = 90, retries: int = 6, rpm: float = 0):
        self._key = os.environ.get("GEMINI_API_KEY") or os.environ.get("GOOGLE_API_KEY")
        if not self._key:
            raise RuntimeError("set GEMINI_API_KEY first")
        self.models, self.timeout, self.retries = tuple(models), timeout, retries
        self.calls: list = []
        self._lock = threading.Lock()
        self._gap = 60.0 / rpm if rpm else 0.0          # client-side rate limit (requests per minute)
        self._next = 0.0
        self._rl = threading.Lock()

    def _wait_turn(self):
        if not self._gap:
            return
        with self._rl:
            now = time.monotonic()
            start = max(now, self._next)
            self._next = start + self._gap
        if start > now:
            time.sleep(start - now)

    def _once(self, model: str, prompt: str, max_tokens: int):
        self._wait_turn()
        body = {"contents": [{"parts": [{"text": prompt}]}],
                "generationConfig": {"temperature": 0, "maxOutputTokens": max_tokens}}
        req = urllib.request.Request(
            f"https://generativelanguage.googleapis.com/v1beta/models/{model}:generateContent",
            data=json.dumps(body).encode(), headers={"Content-Type": "application/json", "x-goog-api-key": self._key})
        with urllib.request.urlopen(req, timeout=self.timeout) as r:
            d = json.loads(r.read().decode())
        parts = d["candidates"][0]["content"]["parts"]
        text = "".join(p.get("text", "") for p in parts if not p.get("thought")).strip()   # drop any reasoning part
        return text, d.get("usageMetadata", {}), d.get("modelVersion")

    def generate(self, prompt: str, max_tokens: int = 4096) -> tuple:
        """Return (text or None, meta). Retries transient errors, then tries the fallback model."""
        t0 = time.perf_counter()
        err = None
        b = _BUDGET.get()
        if b is not None and not b.take():
            return None, dict(model=None, seconds=0.0, ok=False, error="call budget for this question reached")
        if time.time() < _QUOTA_OFF_UNTIL:
            return None, dict(model=None, seconds=0.0, ok=False, error="daily quota exhausted")
        for model in self.models:
            if time.time() < _QUOTA_OFF_UNTIL:
                break
            for attempt in range(self.retries):
                try:
                    text, usage, version = self._once(model, prompt, max_tokens)
                    if text:
                        meta = dict(model=model, model_version=version, seconds=round(time.perf_counter() - t0, 2), ok=True,
                                    attempts=attempt + 1, prompt_tokens=usage.get("promptTokenCount"),
                                    thought_tokens=usage.get("thoughtsTokenCount"), output_tokens=usage.get("candidatesTokenCount"))
                        with self._lock:
                            self.calls.append(meta)
                        return text, meta
                    err = "empty"
                except urllib.error.HTTPError as e:
                    err = f"HTTP {e.code}"
                    if e.code == 429 and "PerDay" in e.read().decode(errors="ignore"):
                        err = "daily quota exhausted"
                        globals()["_QUOTA_OFF_UNTIL"] = time.time() + QUOTA_PAUSE_S
                        break
                    if e.code not in (429, 500, 502, 503, 504):
                        break
                except Exception as e:  # timeouts, resets
                    err = type(e).__name__
                time.sleep(3 * (attempt + 1))
        meta = dict(model=None, seconds=round(time.perf_counter() - t0, 2), ok=False, error=err)
        with self._lock:
            self.calls.append(meta)
        return None, meta

    @staticmethod
    def parse(text):
        m = re.search(r"\{.*\}", text or "", re.S)
        try:
            return json.loads(m.group(0)) if m else None
        except json.JSONDecodeError:
            return None

    def generate_json(self, prompt: str, max_tokens: int = 4096) -> tuple:
        """Return (parsed dict or None, raw text, meta)."""
        text, meta = self.generate(prompt, max_tokens)
        if text is None:
            return None, None, meta
        return self.parse(text), text, meta

    def summary(self) -> dict:
        ok = [c for c in self.calls if c["ok"]]
        lat = sorted(c["seconds"] for c in ok)
        return dict(calls=len(self.calls), failed=len(self.calls) - len(ok),
                    model_versions=sorted({c.get("model_version") or c["model"] for c in ok}),
                    latency_s=dict(mean=round(sum(lat) / len(lat), 2), p95=lat[max(int(0.95 * len(lat)) - 1, 0)]) if lat else None,
                    thought_tokens=sum(c.get("thought_tokens") or 0 for c in ok), output_tokens=sum(c.get("output_tokens") or 0 for c in ok),
                    prompt_tokens=sum(c.get("prompt_tokens") or 0 for c in ok))
