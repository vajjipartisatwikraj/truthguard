"""Compare answer values the way a person would: '14 days' = '14 calendar days', '$75' = 'USD 75', but '30 business days' is different."""
from __future__ import annotations

import re
from typing import Optional

from ..ingestion.rules import VAL_RE, parse_value

NONE = "NONE_IN_FORCE"


def _norm(text: str) -> str:
    t = text
    t = re.sub(r"\$\s*([\d,]+(?:\.\d+)?)", r"USD \1", t)
    t = re.sub(r"([\d,]+(?:\.\d+)?)\s*(?:USD|usd|dollars)\b", r"USD \1", t)
    t = re.sub(r"(\d+(?:\.\d+)?)\s*(?:percent|per cent)\b", r"\1%", t, flags=re.I)
    t = re.sub(r"USD(?=\d)", "USD ", t)
    return t


def values_in(text: Optional[str]) -> list:
    """All (number, unit) values stated in the text."""
    if not text:
        return []
    out = []
    for m in VAL_RE.finditer(_norm(text)):
        v = parse_value(m.group(0))
        if v[0] is not None:
            out.append(v)
    return out


def normalize(answer: Optional[str]):
    """Return NONE for 'withdrawn', a (number, unit) pair, or None if no value can be read."""
    if not answer:
        return None
    low = answer.lower()
    if "none_in_force" in low or "withdrawn" in low or "no longer" in low:
        return NONE
    vals = values_in(answer)
    return vals[0] if vals else None


def distinct_values(answer: Optional[str]) -> set:
    return set(values_in(answer))


def same(a, b) -> bool:
    return a is not None and b is not None and a == b
