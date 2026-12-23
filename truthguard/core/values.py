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


def value_key(text: Optional[str]):
    "What two spellings of one value share: '120 calendar days' and '120d', '$3,500 USD' and 'USD 3500'. Falls back to the lowercase text."
    t = re.sub(r"(\d)\s*d\b", r"\1 days", text or "")
    n = normalize(t)
    return n if n is not None else (text or "").strip().lower()


def n_values(text: Optional[str]) -> int:
    "How many different values a sentence states. The same amount in two currencies ('$3,500 USD (INR 1,00,000)') counts once. A 'reduced from X to Y' or 'increased from X to Y' phrase counts as one value (the new one, Y)."
    from ..ingestion.rules import CURRENCY
    # strip the old baseline from comparative phrases: "reduced from 10 days to 7 calendar days" -> "7 calendar days"
    cleaned = re.sub(r"\b(reduced|increased|changed|cut|raised|lowered|extended)\s+from\s+[\w\s,./$€£₹-]+?\s+to\s+", " ", text or "", flags=re.I)
    vals = set(values_in(cleaned))
    money = [v for v in vals if v[1] in set(CURRENCY.values())]
    per_currency = [sum(1 for v in money if v[1] == cur) for cur in {v[1] for v in money}]
    return len(vals) - len(money) + (max(per_currency) if per_currency else 0)
