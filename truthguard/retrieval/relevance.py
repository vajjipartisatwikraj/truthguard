"""Relevance gate: does the rule the router found actually match what was asked?

The router always returns its best guess, even when nothing in the library is about the question. Finding: the first
version of this gate compared the question with the whole rule card ("<topic> for <staff group or product>") and was fooled,
because "Engineering staff at Headquarters" matches the card of any rule for that group. So the gate compares the TOPIC only:
the staff groups, products and regions named in the question are removed first.

Signals (the question passes if ANY is strong enough):
  topic_cosine  meaning: question without its subject vs the rule's topic (absolute similarity)
  lexical       words: share of the rule's topic words that appear in the question (light stemming)
  ce            the cross-encoder score the router already computed

Thresholds come from a calibration file chosen on the dev split (`evaluation/eval_relevance.py`); without one the gate is open.
This gate checks the topic. A question about a covered topic for a subject that has no rule (for example a product the
topic is not defined for) is not caught here.
"""
from __future__ import annotations

import json
import re
from pathlib import Path
from typing import Optional

import numpy as np

from .query import STOP, analyze_query

_STEM = re.compile(r"(ing|ed|es|s)$")
SIGNALS = ("topic_cosine", "lexical", "ce")
WORD = {"topic_cosine": "meaning", "lexical": "words", "ce": "reranker"}


def stem(w: str) -> str:
    return _STEM.sub("", w) if len(w) > 4 else w


def words(text: str) -> set:
    return {stem(t) for t in re.findall(r"[a-z0-9]+", (text or "").lower()) if t not in STOP and len(t) > 1}


def _unit(v) -> np.ndarray:
    v = np.array(v, dtype=float)
    return v / (np.linalg.norm(v) or 1.0)


class RelevanceGate:
    def __init__(self, retriever, calibration: Optional[dict] = None):
        self.R = retriever
        self.cal = calibration or {}
        rows = self.R.db.execute("SELECT DISTINCT subject, region, topic FROM rules").fetchall()
        subjects = {r["subject"] for r in rows if r["subject"]}
        # longest first, so "Business Class fares on domestic routes" is removed before "fares"
        self._subjects = re.compile("|".join(re.escape(s) for s in sorted(subjects, key=len, reverse=True)), re.I) if subjects else None
        self._topics = {r["topic"] for r in rows}
        self._topic_vec: dict = {}

    @classmethod
    def from_file(cls, retriever, path: Path) -> "RelevanceGate":
        p = Path(path)
        cal = json.loads(p.read_text(encoding="utf-8")).get("thresholds") if p.exists() else None
        return cls(retriever, cal)

    def _topic(self, topic: str):
        if topic not in self._topic_vec:
            self._topic_vec[topic] = _unit(list(self.R.model.embed([topic]))[0])
        return self._topic_vec[topic]

    def strip_subject(self, text: str) -> str:
        out = self._subjects.sub(" ", text) if self._subjects else text
        return re.sub(r"\s+", " ", out).strip()

    def features(self, question: str, rule_key: str, ce: Optional[float]) -> dict:
        topic = self.R.db.execute("SELECT topic FROM rules WHERE rule_key=?", (rule_key,)).fetchone()["topic"]
        text = self.strip_subject(analyze_query(question)["text"])
        q = _unit(self.R.embed([text or question])[0])
        tw = words(topic)
        return dict(topic=topic, topic_cosine=float(q @ self._topic(topic)), lexical=(len(tw & words(text)) / len(tw)) if tw else 0.0, ce=ce)

    def check(self, question: str, rule_key: Optional[str], ce: Optional[float]) -> dict:
        """ok=True lets the question through. With no calibration the gate is open."""
        if not rule_key or not self.cal:
            return dict(ok=True, enabled=bool(self.cal))
        f = self.features(question, rule_key, ce)
        m = self.cal["model"]
        ce_v = float(np.clip(ce if ce is not None else -10.0, -10.0, 8.0))
        z = (np.array([f["topic_cosine"], f["lexical"], ce_v]) - m["mean"]) / m["std"]
        p = float(1 / (1 + np.exp(-(z @ np.array(m["w"][:-1]) + m["w"][-1]))))
        return dict(ok=p >= self.cal["min_prob"], enabled=True, probability=round(p, 3), **f)
