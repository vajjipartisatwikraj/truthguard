"""Query analysis: separate the temporal part of a question from the part that identifies the rule."""
from __future__ import annotations

import re

from ..ingestion.metadata import DATE_ANY, parse_date

# generic question-filler words; BM25 inverse document frequency does the rest
STOP = set("what is the for a an of in on at to and can you tell me current i need know that applies it was will be "
           "are does do how".split())
_DATE_RE = re.compile(DATE_ANY, re.I)


def analyze_query(q: str) -> dict:
    """Return the question text without date expressions, and the as-of date if one was stated.

    The date is a filter for the resolver, not a search term: leaving it in the query pulls in
    paragraphs that merely mention dates.
    """
    m = _DATE_RE.search(q)
    as_of = parse_date(m.group(0)) if m else None
    text = re.sub(r"\s+", " ", _DATE_RE.sub(" ", q)).strip(" ?.")
    return dict(text=text, as_of=as_of)


def terms(text: str) -> list:
    return [t for t in re.findall(r"[a-z0-9]+", text.lower()) if t not in STOP]


def fts_match(text: str) -> str:
    return " OR ".join(f'"{t}"' for t in terms(text)) or '"x"'
