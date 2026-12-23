"""Draft = an answer paragraph plus its CLAIMS, so the Critic can check each claim on its own.

    {"answer": "...[S1]...",
     "claims": [
        {"id": "C1", "kind": "fact",   "role": "applies" | "not_used" | "conflicting", "text": "<one statement a passage makes>", "cites": ["S1"]},
        {"id": "C2", "kind": "ruling", "text": "...", "prevails": ["S1"], "superseded": ["S2"], "basis": "effective_date"}]}

A fact claim states only what a source states (no document ids, no dates): that is what NLI compares with the cited passage.
A ruling claim says which source prevails and why: the Critic compares it with the Resolver's decision.

`draft_with_rules` writes a draft from the Resolver's facts (no language model). `gemma.py` asks Gemma for the same structure.
"""
from __future__ import annotations

import json
from typing import Optional

from ..core.values import NONE, value_key

ANSWERED = ("CONSISTENT", "CONFLICT_RESOLVED")
DRAFTED = ANSWERED + ("UNRESOLVED",)


def label_sources(res: dict, limit: int = 5) -> dict:
    """S1.. for the sources that apply first, then the ones that were set aside (or are in conflict)."""
    out, n = {}, 0
    first = value_key(res["winners"][0]["value"]) if res["winners"] else None
    for role, items in (("applies", res["winners"]), ("other", res["others"])):
        for c in items:
            if role == "other" and basis_of(c.get("why")) == "not_in_force":
                continue                   # a draft or a document not yet in force is not part of the answer
            if n >= limit:
                break
            n += 1
            kind = "condition" if role == "applies" and value_key(c["value"]) != first else role     # a complement in the same document
            out[f"S{n}"] = dict(c, role=kind, label=f"S{n}")
    return out


def basis_of(why: str) -> str:
    """The Resolver's reason a source was set aside, as a short code the Critic can compare."""
    w = (why or "").lower()
    if w.startswith("draft") or "not yet effective" in w or w.startswith("expired"):
        return "not_in_force"
    if "superseded by an explicit link" in w:
        return "explicit_supersession"
    if "lower authority" in w:
        return "authority_gate"
    if "older version" in w:
        return "effective_date"
    if "supersession loop" in w:
        return "supersession_loop"
    if "in conflict" in w:
        return "conflict"
    return "other"


def why_phrase(why: str) -> str:
    w = (why or "").lower()
    return {
        "not_in_force": "is not in force on the date asked about (" + (why or "") + ")",
        "explicit_supersession": "has been replaced or amended by a later document",
        "authority_gate": "comes from a lower-authority document, which cannot override a higher one",
        "effective_date": "is an older version",
        "supersession_loop": "is in a loop of documents that replace each other",
        "conflict": "disagrees with it and the rules cannot order the two",
    }.get(basis_of(why), w)


def render_fact(rule: Optional[dict], value: Optional[str], group: Optional[str] = None) -> str:
    """One neutral statement of a rule's value, worded the way the clauses are."""
    topic = rule["topic"] if rule else "rule"
    subject = rule["subject"] if rule else ""
    region = f" in {rule['region']}" if rule and rule.get("region") else ""
    who = f" for {subject}" if subject else ""
    if value in (None, "WITHDRAWN", NONE):
        return f"The rule on {topic}{who}{region} is withdrawn with no replacement."   # wording chosen on dev: an NLI model entails it from "Clause X ... is withdrawn"
    if group:       # the clause says "X is 30 days, except for <group>, for whom it is 90 days"
        return f"For {group}, the {topic}{who}{region} is {value}."
    return f"The {topic}{who}{region} is {value}."


_MONTHS = ("Jan", "Feb", "Mar", "Apr", "May", "Jun", "Jul", "Aug", "Sep", "Oct", "Nov", "Dec")


def fmt_date(iso: Optional[str]) -> str:
    try:
        y, m, d = str(iso)[:10].split("-")
        return f"{int(d)} {_MONTHS[int(m) - 1]} {y}"
    except (ValueError, IndexError):
        return str(iso)


def _doc(c: dict, start: bool = False) -> str:
    when = f"effective {fmt_date(c['effective_date'])}" if c.get("effective_date") else "no effective date"
    name = c.get("doc_id") or ("An undated document without an id" if start else "a document without an id")
    return f"{name} ({(c.get('doc_type') or 'document').lower()}, {when})"

def draft_with_rules(res: dict, labels: dict, rule: Optional[dict]) -> Optional[dict]:
    """A draft written from the Resolver's facts. Returns None for statuses that have nothing to verify."""
    status = res["status"]
    if status not in DRAFTED or not labels:
        return None
    claims, sentences = [], []
    n = 0

    def add(kind, **kw):
        nonlocal n
        n += 1
        claims.append(dict(id=f"C{n}", kind=kind, **kw))

    if status in ANSWERED:
        win = [k for k, c in labels.items() if c["role"] == "applies"]
        exc = json.loads(res["winners"][0]["exception"]) if res["winners"] and res["winners"][0].get("exception") else None
        group = exc["group"] if exc and exc.get("group") and res["final_value"] == exc.get("value_text") else None
        fact = render_fact(rule, res["final_value"] if res["final_value"] != NONE else None, group)
        add("fact", role="applies", text=fact, cites=win[:1])
        sentences.append(f"{fact[:-1]} [{win[0]}].")
        for k, c in labels.items():
            if c["role"] == "applies":
                continue
            other = render_fact(rule, c["value"])
            add("fact", role="not_used", text=other, cites=[k])
            b = basis_of(c["why"])
            add("ruling", text=f"{k} does not apply: it {why_phrase(c['why'])}.", prevails=win, superseded=[k], basis=b)
            sentences.append(f"{_doc(c, True)} says {c['value']} [{k}], but it {why_phrase(c['why'])}.")
        if status == "CONFLICT_RESOLVED" and res["rule_applied"] == "effective_date":
            sentences.append("Among sources of equal authority the version effective latest applies.")
    else:  # UNRESOLVED: lay out the positions, say why they cannot be ordered
        for k, c in labels.items():
            add("fact", role="conflicting", text=render_fact(rule, c["value"]), cites=[k])
            sentences.append(f"{_doc(c, True)} says {c['value']} [{k}].")
        add("ruling", text=res["reason"], prevails=[], superseded=[], basis=res["rule_applied"])
        sentences.append(res["reason"] + " This has been escalated to a person.")
    return dict(answer=" ".join(sentences), claims=claims, writer="rule-based drafter")
