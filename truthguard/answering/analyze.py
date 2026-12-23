"""Analyze: the first step of the workflow. Reads the question before anything is searched.

  as-of date    a date named in the question, else the reference date
  region        a region named in the question
  intent        what kind of answer is wanted: a value (how much, how long ...), or something this system cannot give
                (a list, a person, a reason, a procedure)
  subject       checked after retrieval (needs the matched topic): does the question say WHICH staff group or product?

Rule-based and fast. A question the system cannot answer is turned away here with the reason, instead of being matched to
the nearest rule and answered with an unrelated value.
"""
from __future__ import annotations

import re
from typing import Optional

from ..config import REFERENCE_DATE
from ..retrieval.query import analyze_query

# (pattern, what the person is asking for). Only clear cases; anything else is treated as a value lookup.
UNSUPPORTED = [
    (r"\b(what|which)\s+(regions?|countries|offices|locations|staff|groups?|products?|fares|routes|documents?|policies|rules)\b.*\b(allowed|eligible|covered|apply|applies|included|offered)\b", "a list"),
    (r"\b(what|which)\s+(regions?|countries|offices|locations)\b", "a list"),
    (r"^\s*(list|name|show me)\b", "a list"),
    (r"^\s*who\b", "a person"),            # only at the start: "... staff who are part-time" is not a question about a person
    (r"^\s*why\b", "a reason"),
    (r"^\s*how\s+(do|can|should|would)\s+(i|we|you)\b", "a procedure"),
    (r"\bwhat\s+(are|is)\s+the\s+(steps|process|procedure)\b", "a procedure"),
]
VALUE_WORDS = re.compile(r"\b(how much|how many|how long|how soon|how often|how far|what is|what's|what was|what are|what's the|what deposit|what fee|when|by when|deadline)\b", re.I)


def analyze_question(question: str, resolver) -> dict:
    a = analyze_query(question)
    region = resolver.detect_region(question)
    asks: Optional[str] = None
    for pat, what in UNSUPPORTED:
        if re.search(pat, question, re.I):
            asks = what
            break
    return dict(
        question=question, search_text=a["text"], as_of=a["as_of"] or REFERENCE_DATE, date_in_question=a["as_of"] is not None,
        region=region, asks_for=asks or "a value", supported=asks is None,
        unsupported_reason=None if asks is None else
        f"This system looks up the value a rule states (how much, how long, how many). It cannot give {asks}.")


_SMALL = {"at", "on", "in", "of", "the", "for", "and", "a", "an"}


def _tok(w: str) -> str:
    return w[:5]                                  # "booking" and "bookings" both become "booki": tolerant of plural and tense changes


def _named(subject: str, question_tokens: set) -> bool:
    """Does the question name this staff group or product (every content word of it, allowing small spelling changes)?"""
    need = {_tok(w) for w in re.findall(r"[a-z0-9]+", subject.lower()) if w not in _SMALL}
    return bool(need) and need <= question_tokens


def subject_options(resolver, top_rule: str, question: str) -> Optional[dict]:
    """If several staff groups or products have this rule and the question names none of them, ask which one."""
    rules = resolver.rules
    top = rules.get(top_rule)
    if not top:
        return None
    live = {x[0] for x in resolver.db.execute("SELECT DISTINCT c.rule_key FROM chunks c JOIN documents d ON d.doc_uid=c.doc_uid WHERE d.status != 'DRAFT' AND c.rule_key IS NOT NULL")}   # a group that only a draft mentions is not an answer
    siblings = sorted({r["subject"] for k, r in rules.items() if r["topic"] == top["topic"] and r["subject"] and k in live})
    if len(siblings) < 2:
        return None
    qt = {_tok(w) for w in re.findall(r"[a-z0-9]+", question.lower())}
    if any(_named(s, qt) for s in siblings):
        return None
    return dict(field="subject", topic=top["topic"], options=siblings)
