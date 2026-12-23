"""Understand: split a question into WHAT is asked about the documents and WHAT the asker says about themselves.

"I live 55 km from the Kolkata office and I am a Band 3 engineer. How many days per week must I be in the office?" is one policy
question ("how many days per week must employees be in the office?") plus facts about the asker (55 km, Kolkata, Band 3). Searching
with the whole sentence lets the personal details pull in the wrong rule, so the search uses only the policy question and the facts
are kept for the steps that decide which version of a rule applies to this person.

One language-model call. Nothing in it is specific to one organisation or subject. A fact is kept only if its quote appears in the
question, so nothing is invented. With no model available the question is passed on unchanged and the result says so.
"""
from __future__ import annotations

import json
import re
from collections import OrderedDict
from datetime import date
from typing import Optional

ANSWER_TYPES = ("value", "yes_no", "compare", "which", "text")

PROMPT = """You prepare a question for a system that answers from an organisation's policy documents.
Today is {today}.

Split the question into:
- "parts": what the person wants to know FROM THE DOCUMENTS, as general questions with every personal detail removed (no 'I', 'me',
  job title, level, location, distance, dates of hire). Keep the policy words the person used. Most questions have ONE part. Make more only for clearly different matters (an amount AND the rule for when it is paid); never restate the
  same question in other words. One part per different thing the person wants to KNOW; a detail they give about their situation ("a 7-hour trip", "18 days left") is a fact, never a part;
  at most {max_parts}. If a part says "it", "that" or "they" for something named in another part, name that thing (the policy subject), but never add details about the person, who must stay out of every part. Each part has "answer": the kind of answer needed:
    "value"   a number, amount, duration or limit
    "yes_no"  whether something is allowed, required, possible or applies
    "compare" the person gives their own number to check against a limit ("my 3-hour journey", "12 remaining units")
    "which"   a category, tier, person or approval ("which tier", "who signs off")
    "text"    anything else that a document states in words
- "facts": what the person says about themselves or their situation, each as {{"name": short label, "value": what they said, "quote": the
  exact words from the question}}. Include numbers they give (distance, hours, days), their role or level, place, division, dates.
- "date": the day the answer must hold on as YYYY-MM-DD, only if the question refers to a particular time ("next week", "in January 2027",
  "at the end of December 2026", a named date). Otherwise null.

Use only what the question says. Return JSON only:
{{"parts": [{{"question": "...", "answer": "value"}}], "facts": [{{"name": "...", "value": "...", "quote": "..."}}], "date": null}}

Question: {question}"""


def _iso(text) -> Optional[date]:
    try:
        return date.fromisoformat(str(text)[:10])
    except (TypeError, ValueError):
        return None


def validate(parsed, question: str, max_parts: int) -> Optional[dict]:
    """The cleaned understanding, or None if the reply has no usable part."""
    if not isinstance(parsed, dict):
        return None
    parts = []
    for p in parsed.get("parts") or []:
        if isinstance(p, dict):
            q = re.sub(r"\s+", " ", str(p.get("question") or "")).strip()
            if 8 <= len(q) <= 300:
                parts.append(dict(question=q, answer=p.get("answer") if p.get("answer") in ANSWER_TYPES else "value"))
    if not parts:
        return None
    low = re.sub(r"\s+", " ", question.lower())
    facts = []
    for f in parsed.get("facts") or []:
        if not isinstance(f, dict):
            continue
        quote = re.sub(r"\s+", " ", str(f.get("quote") or "")).strip()
        name, value = str(f.get("name") or "").strip(), str(f.get("value") or "").strip()
        if name and value and quote and quote.lower() in low:        # a fact the question does not contain is dropped
            facts.append(dict(name=name[:60], value=value[:80], quote=quote[:120]))
    d = _iso(parsed.get("date"))
    return dict(parts=parts[:max_parts], n_parts=len(parts), facts=facts[:12], date=d.isoformat() if d else None)


class Understander:
    def __init__(self, cfg, client=None):
        self.cfg, self._client = cfg, client
        self._seen: OrderedDict = OrderedDict()                  # the same question asked again costs no call

    def _llm(self):
        if self._client is None:
            from ..core.llm import LLMClient
            self._client = LLMClient(models=(self.cfg.synth_model, self.cfg.synth_fallback_model), timeout=self.cfg.gemma_timeout, retries=2)
        return self._client

    def client(self):
        return self._llm()

    def understand(self, question: str, today: date) -> dict:
        key = (question, today.isoformat())
        if key in self._seen:
            self._seen.move_to_end(key)
            return dict(self._seen[key], cached=True)
        out = self._ask(question, today)
        if out["source"] == "language model":
            self._seen[key] = out
            while len(self._seen) > 200:
                self._seen.popitem(last=False)
        return out

    def _ask(self, question: str, today: date) -> dict:
        plain = dict(parts=[dict(question=question, answer="value")], n_parts=1, facts=[], date=None, source="not read")
        try:
            llm = self._llm()
            parsed, _raw, meta = llm.generate_json(PROMPT.format(today=today.isoformat(), max_parts=self.cfg.max_parts, question=question), 1024)
        except RuntimeError:
            return dict(plain, note="no GEMINI_API_KEY, so the question was searched as written")
        u = validate(parsed, question, self.cfg.max_parts)
        if u is None:
            return dict(plain, note=f"the language model gave no usable reading ({meta.get('error') or 'unreadable reply'}), so the question was searched as written")
        return dict(u, source="language model", model=meta.get("model"))
