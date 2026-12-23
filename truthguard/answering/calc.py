"""Checking a number the person gave against a rule's value, in code.

"Can I book business class on a 7-hour flight?" and "I have 18 unused days, how many can I carry over?" need a comparison or a minimum.
The language model only says HOW the rule's value is meant (a minimum to reach, a maximum not to exceed, a cap on what counts);
the arithmetic and the sentence are made here, so the numbers in the answer cannot be wrong.

The result is a plain sentence added to the answer. It is only produced when the person's number and the rule's value are in the same
unit; otherwise nothing is computed and nothing is said.
"""
from __future__ import annotations

import re
from typing import Optional

from ..ingestion.rules import parse_value


def _read(text: str):
    return parse_value(re.sub(r"(\d)\s*d\b", r"\1 days", text or ""))


def _fmt(n: float) -> str:
    return str(int(n)) if float(n).is_integer() else f"{n:g}"


def calculate(relation: str, facts: list, value_text: str) -> Optional[dict]:
    """{sentence, holds, result} or None. `facts` are the person's stated facts; `value_text` is the rule's value as written."""
    v, unit = _read(value_text)
    if v is None or not unit:
        return None
    mine = [(f, n) for f in facts for n, u in [_read(f["value"])] if n is not None and u == unit]
    if len(mine) != 1:                                     # no number in the same unit, or two that could be meant
        return None
    f, n = mine[0]
    have, limit = f"{_fmt(n)} {unit}", f"{_fmt(v)} {unit}"
    if relation == "at_least":
        holds = n >= v
        return dict(holds=holds, result=None, sentence=f"Your {f['name'].replace('_', ' ')} of {have} {'meets' if holds else 'does not reach'} the minimum of {limit}.")
    if relation == "at_most":
        holds = n <= v
        return dict(holds=holds, result=None, sentence=f"Your {f['name'].replace('_', ' ')} of {have} {'is within' if holds else 'exceeds'} the maximum of {limit}.")
    if relation == "cap":
        allowed = min(n, v)
        return dict(holds=n <= v, result=allowed, sentence=f"You have {have} and the limit is {limit}, so at most {_fmt(allowed)} {unit} count.")
    return None
