"""Checks on the final text, made in code, and the text built from verified claims.

The writer's paragraph is fluent but it is the one part of an answer that nothing checks word by word: the Critic verifies the claims,
and the claims are what the system stands behind. So before the paragraph is shown, every quantity in it (a number with its unit) must
appear in a cited passage, in the question, or in the sentence the code computed. If one does not, the paragraph is dropped and the
answer is built from the claims that were verified, each with its source label. The answer never says more than was checked.

Also here: putting the answers to several parts of one question together.
"""
from __future__ import annotations

import re
from typing import Optional

from ..core.values import values_in


def unsupported_values(answer: str, allowed_texts: list) -> list:
    """Quantities stated in the answer that none of the allowed texts states, as (number, unit) pairs."""
    allowed: set = set()
    for t in allowed_texts:
        allowed |= set(values_in(t))
    return sorted({v for v in set(values_in(answer)) if v not in allowed}, key=str)


def assemble(claims: list, extra: Optional[str] = None) -> str:
    """The answer made only of verified claims. A claim counts when the Critic found a cited passage that entails it."""
    parts = []
    for c in claims:
        if c.get("kind") != "fact" or c.get("verdict") != "SUPPORTED" or c.get("role") not in ("applies", "condition"):
            continue
        cites = ", ".join(c.get("cites") or [])
        parts.append(f"{c['text'].rstrip('.')}{f' [{cites}]' if cites else ''}.")
    if extra:
        parts.append(extra)
    return " ".join(parts)


def shift_labels(text: str, offset: int) -> str:
    """[S1], [S1, S2] and [S1], [S2] become [S3], [S3, S4] ... so that the sources of two parts do not share labels."""
    if not offset:
        return text
    return re.sub(r"\[([^\]]*)\]", lambda m: "[" + re.sub(r"S(\d+)", lambda n: f"S{int(n.group(1)) + offset}", m.group(1)) + "]", text or "")


ORDER = ("NEEDS_CLARIFICATION", "UNRESOLVED", "NOT_COVERED")


def overall_status(statuses: list) -> str:
    """All parts answered: CONFLICT_RESOLVED if any part needed a ruling, else CONSISTENT. Otherwise the part that most needs a person."""
    for s in ORDER:
        if s in statuses:
            return s
    return "CONFLICT_RESOLVED" if "CONFLICT_RESOLVED" in statuses else "CONSISTENT"
