"""Synthesizer: the LLM phrases the resolver's decision as a short cited answer; code verifies it.

The LLM never decides the value. It receives the resolved value and the labelled sources. Code then checks
that every cited label exists and that the stated value matches the resolver's; if not, a fixed template is used.
"""
from __future__ import annotations

import re

from ..core.values import NONE, normalize, values_in

PROMPT = """You write the final reply of a policy assistant. Use only the facts below and add nothing.

Question: {question}
Status: {status}
Final value: {final}
Rule applied: {rule}. Reason: {reason}

Sources (cite them as [S1], [S2]):
{sources}

Write 1 to 3 sentences.
- CONSISTENT or CONFLICT_RESOLVED: state the final value exactly as given and cite the source that applies. If CONFLICT_RESOLVED, say briefly which other source differs and why it was not used.
- If the final value is NONE_IN_FORCE: say the rule was withdrawn and no replacement applies.
- UNRESOLVED: say the sources conflict and cannot be resolved, name them, and say the question is escalated to a person.
- NOT_COVERED: say no document in the knowledge base covers this question.
- NEEDS_CLARIFICATION: ask which region is meant.
Reply as JSON only: {{"answer": "..."}}"""


def _label_sources(res: dict) -> list:
    out = []
    for c in res["winners"]:
        out.append(("APPLIES", c))
    for c in res["others"][:4]:
        out.append(("NOT USED: " + c["why"], c))
    return out


def build(question: str, res: dict) -> dict:
    labelled = _label_sources(res)
    lines, labels = [], {}
    for i, (tag, c) in enumerate(labelled, 1):
        lab = f"S{i}"
        labels[lab] = dict(chunk_id=c["chunk_id"], doc_uid=c["doc_uid"], doc_id=c["doc_id"], clause_no=c["clause_no"], role=tag)
        lines.append(f"[{lab}] {tag} | {c['doc_type'] or 'document'} \"{c['title']}\" clause {c['clause_no']}, effective "
                     f"{c['effective_date'] or 'unknown'}, authority level {'unknown' if c['authority'] is None else c['authority']}: {c['text']}")
    prompt = PROMPT.format(question=question, status=res["status"], final=res["final_value"] or "none",
                           rule=res["rule_applied"] or "n/a", reason=res["reason"], sources="\n".join(lines) or "(none)")
    return dict(prompt=prompt, labels=labels)


def template(res: dict) -> str:
    s, v = res["status"], res["final_value"]
    if s in ("CONSISTENT", "CONFLICT_RESOLVED"):
        if v == NONE:
            return f"This rule was withdrawn and no replacement applies. [S1] {res['reason']}"
        return f"{v} [S1]. {res['reason']}"
    return {"UNRESOLVED": "The sources conflict and this cannot be resolved automatically; it is escalated to a person. " + res["reason"],
            "NOT_COVERED": "No document in the knowledge base covers this question. " + res["reason"],
            "NEEDS_CLARIFICATION": res["reason"] + " Which region do you mean?"}[s]


def verify(answer: str, res: dict, labels: dict) -> dict:
    cited = set(re.findall(r"\[(S\d+)\]", answer or ""))
    labels_ok = cited <= set(labels)
    if res["status"] in ("CONSISTENT", "CONFLICT_RESOLVED"):
        if res["final_value"] == NONE:
            value_ok = "withdrawn" in (answer or "").lower() or "no longer" in (answer or "").lower()
        else:
            value_ok = normalize(res["final_value"]) in values_in(answer)
        cites_ok = bool(cited)
    else:
        value_ok, cites_ok = True, True
    non_empty = bool((answer or "").strip())
    return dict(labels_exist=labels_ok, value_matches=value_ok, cites_a_source=cites_ok, non_empty=non_empty,
                passed=non_empty and labels_ok and value_ok and cites_ok, cited=sorted(cited))


def finish(res: dict, labels: dict, parsed) -> dict:
    answer = parsed.get("answer") if isinstance(parsed, dict) else None
    checks = verify(answer, res, labels)
    fallback = not checks["passed"]
    return dict(text=template(res) if fallback else answer, fallback=fallback, checks=checks, llm_text=answer)
