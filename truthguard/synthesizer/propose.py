"""What the Synthesizer can know BEFORE the Resolver runs, and how the Resolver's decision is compared with the draft afterwards.

  heuristic_resolution   a naive first guess (latest effective date among sources that are not out of date), used by the rule-based
                         drafter as its proposal. The Resolver decides afterwards and may overrule it.
  label_candidates       S1.. for every version found, without saying which one applies
  same_decision          did the draft's proposal turn out to be what the Resolver decided?
  check_rulings          list what in a draft disagrees with the Resolver's decision (used after the Resolver)
"""
from __future__ import annotations

import json
from typing import Optional

from ..core.values import NONE, normalize, value_key, values_in
from .draft import ANSWERED, basis_of


def names_group(question: str, group: str) -> bool:
    """Does the question name this exception group ("staff on probation")? Most of its words must appear, in any order."""
    from ..retrieval.relevance import words
    gw = words(group)
    return bool(gw) and len(gw & words(question)) / len(gw) >= 0.6


def _date_key(c: dict) -> str:
    return c.get("effective_date") or ""


def sort_candidates(cands: list) -> list:
    return sorted(cands, key=_date_key, reverse=True)


def label_candidates(cands: list, stale: dict, limit: int = 6) -> dict:
    """Every version found, newest first, with the Critic's staleness fact (if any) and no verdict."""
    out = {}
    shown = [c for c in sort_candidates(cands) if basis_of(stale.get(c["chunk_id"], "")) != "not_in_force"]    # drafts and not-yet-effective documents stay out
    for i, c in enumerate(shown[:limit], 1):
        out[f"S{i}"] = dict(c, role="position", why=stale.get(c["chunk_id"], ""), label=f"S{i}")
    return out


def heuristic_resolution(cands: list, stale: dict, question: str, top_rule: str) -> Optional[dict]:
    """A proposal shaped like a Resolver result. None when nothing is in force (the Resolver will say so)."""
    live = [c for c in cands if c["chunk_id"] not in stale]
    if not live:
        return None
    set_aside = [dict(c, why=stale[c["chunk_id"]]) for c in cands if c["chunk_id"] in stale]
    all_values = {value_key(c["value"]) for c in cands}
    live_values = {value_key(c["value"]) for c in live}
    linked = any("explicit link" in c["why"] for c in set_aside)
    undated = [c for c in live if not c.get("effective_date")]
    winners, others, status, rule = live, set_aside, None, None
    if len(live_values) > 1:
        if undated:
            return _result("UNRESOLVED", None, "unknown_date", "Sources of the same authority disagree and at least one has no date.",
                           [], set_aside + [dict(c, why="in conflict") for c in live], top_rule)
        latest = max(_date_key(c) for c in live)
        top = [c for c in live if _date_key(c) == latest]
        if len({value_key(c["value"]) for c in top}) > 1:
            return _result("UNRESOLVED", None, "tie", f"Sources of equal authority with the same effective date ({latest}) give different values.",
                           [], set_aside + [dict(c, why="in conflict") for c in top], top_rule)
        winners = top
        others = set_aside + [dict(c, why=f"older version (effective {c['effective_date']})") for c in live if c not in top]
        rule = "explicit_supersession" if linked else "effective_date"
    status = "CONSISTENT" if len(all_values) == 1 else "CONFLICT_RESOLVED"
    rule = rule or ("no_conflict" if status == "CONSISTENT" else ("explicit_supersession" if linked else "not_in_force"))
    value = winners[0]["value"]
    exc = json.loads(winners[0]["exception"]) if winners[0].get("exception") else None
    if exc and exc.get("group") and names_group(question, exc["group"]):
        value = exc["value_text"]
    if winners[0]["value"] == "WITHDRAWN":
        value = NONE
    reason = ("All retrieved sources state the same value." if status == "CONSISTENT" else
              {"explicit_supersession": "A later document explicitly replaces or amends the other version.",
               "effective_date": "Among sources of equal authority the version effective latest applies."}.get(rule, "The other versions are not in force on the as-of date."))
    return _result(status, value, rule, reason, winners, others, top_rule)


def _result(status, value, rule, reason, winners, others, top_rule) -> dict:
    return dict(status=status, final_value=value, rule_applied=rule, reason=reason, winners=list(winners), others=list(others), steps=[],
                policy="first guess", top_rule=top_rule)


def same_decision(a: dict, b: dict) -> bool:
    """Same status, value, winners and the same reason for each source set aside."""
    if a["status"] != b["status"] or a["final_value"] != b["final_value"]:
        return False
    if {w["chunk_id"] for w in a["winners"]} != {w["chunk_id"] for w in b["winners"]}:
        return False
    wa = {o["chunk_id"]: basis_of(o["why"]) for o in a["others"]}
    wb = {o["chunk_id"]: basis_of(o["why"]) for o in b["others"]}
    return wa == wb


def check_rulings(draft: dict, labels: dict, res: dict) -> list:
    """Everything in the draft that disagrees with the Resolver's decision, as sentences a writer can act on."""
    win_ids = {w["chunk_id"] for w in res["winners"]}
    why = {o["chunk_id"]: o["why"] for o in res["others"]}
    applies = {k for k, v in labels.items() if v["chunk_id"] in win_ids and v.get("role") != "condition"}     # a complement in the winning document is not "the value"
    other = set(labels) - applies - {k for k, v in labels.items() if v.get("role") == "condition"}      # a condition source is neither applied nor set aside
    issues = []
    final = normalize(res["final_value"]) if res["status"] in ANSWERED and res["final_value"] != NONE else None
    cond = {k for k, v in labels.items() if v.get("role") == "condition"}
    for c in draft["claims"]:
        if c["kind"] == "ruling" and cond:
            c = dict(c, prevails=[s for s in c.get("prevails", []) if s not in cond], superseded=[s for s in c.get("superseded", []) if s not in cond])
            if not c["superseded"] and not c["prevails"]:
                continue                                  # a ruling only about exception sources: nothing for the trust rules to decide
        if c["kind"] == "ruling" and res["status"] == "CONSISTENT":
            # every source states the same value, so there is no winner to name; only setting a source aside would be wrong
            if set(c.get("superseded", [])) - other:
                issues.append(f"{c['id']}: the trust rules kept a source that this ruling sets aside.")
        elif c["kind"] == "ruling":
            if set(c.get("prevails", [])) != applies:
                issues.append(f"{c['id']}: the trust rules decided that {sorted(applies) or 'no source'} prevails, not {sorted(c.get('prevails', [])) or 'no source'}.")
            if not set(c.get("superseded", [])) <= other:
                issues.append(f"{c['id']}: the trust rules kept a source that this ruling sets aside.")
            expected = {basis_of(why.get(labels[s]["chunk_id"], "")) for s in c.get("superseded", []) if s in labels and labels[s].get("role") != "condition"} or {res["rule_applied"]}
            if res["status"] == "UNRESOLVED":
                expected = {res["rule_applied"]}
            if c.get("basis") not in expected:
                issues.append(f"{c['id']}: the reason given is '{c.get('basis')}'; the trust rules' reason is {sorted(expected)}.")
        elif c["kind"] == "fact":
            cites = [s for s in c.get("cites", []) if s in labels]
            if c.get("role") == "applies" and cites and not set(cites) & applies:
                issues.append(f"{c['id']}: presented as the value that applies, but the trust rules set its source aside.")
            if c.get("role") == "applies" and final is not None and any(normalize(t) != final for t in [c["text"]] if values_in(t)):
                issues.append(f"{c['id']}: states a value other than the one the trust rules chose ({res['final_value']}).")
    return issues
