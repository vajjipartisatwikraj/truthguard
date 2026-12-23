"""Plain-language account of each recorded step: what it did, what happened, what it passed on.

Added when a run is read (never when it is recorded), so it also covers runs recorded earlier. It only rewords what the
step already stored; it decides nothing. Steps that already carry `did` and `happened` (the Retriever's) are left alone.
"""
from __future__ import annotations

import re

RULE_WORD = {
    "effective_date": "the version effective latest",
    "explicit_supersession": "a document that explicitly replaces or amends the other",
    "authority_gate": "the source with the higher authority",
    "no_conflict": "all sources state the same value",
    "tie": "a tie between sources of equal authority and date",
    "unknown_date": "a source with no date",
    "not_in_force": "the other versions are not in force",
}


def _plain(text: str) -> str:
    """"['S1', 'S2']" -> "S1, S2" """
    return re.sub(r"\[([^\]]*)\]", lambda m: m.group(1).replace("'", ""), text or "")


def _n(n: int, one: str, many: str) -> str:
    return f"{n} {one if n == 1 else many}"


def _doc(p: dict) -> str:
    return f"{p.get('doc_id') or 'a document'} (clause {p.get('clause_no') or '-'})"


def _explain(step: dict, before: list) -> dict | None:
    k, d = step["key"], step.get("detail") or {}
    if d.get("did") and d.get("happened"):
        return None

    if k == "analyze":
        date = "named in the question" if d.get("date_in_question") else "the reference date, because the question names none"
        happened = f"As-of date {d.get('as_of')} ({date}). Region: {d.get('region') or 'not named'}. The question asks for: {d.get('asks_for')}."
        if d.get("supported") is False:
            return dict(did="Read the question for its date, its region and the kind of answer it wants.", happened=happened + " That kind of question is not supported.", passes="Nothing. The answer is Not covered.")
        if d.get("parts"):
            what = "; ".join(f"{p['question']} ({p['answer']})" for p in d["parts"])
            who = ", ".join(f"{f['name']}: {f['value']}" for f in (d.get("facts") or [])) or "none"
            happened += f" The language model separated what is asked from what the person says about themselves. Asked: {what}. About the person: {who}."
        return dict(did="Read the question for its date, its region, the policy question it asks and the facts the person states about themselves.", happened=happened, passes="The policy question (without the personal details), the date and the region, to the Retriever.")

    if k == "synthesize":
        if d.get("skipped"):
            return dict(did="Would write the first draft from the passages.", happened=d["skipped"], passes="Nothing.")
        if d.get("error"):
            return dict(did="Asked the language model to write a cited answer from the passages.", happened=f"No answer was written: {d['error']}", passes="Nothing. The answer is shown as unavailable, with no value, and no substitute text is used.")
        claims = d.get("claims") or []
        redo = bool(d.get("fixing"))
        return dict(
            did=f"{d.get('writer')} read every version of the rule and wrote an answer made of claims, each citing a source, plus a ruling on which source should win."
                + (" This is a rewrite: it was told what was wrong with the previous draft." if redo else " No trust rule had decided yet, so this ruling is only a proposal."),
            happened=f"Wrote {_n(len(claims), 'claim', 'claims')}. The draft says: {str(d.get('answer') or '')[:260]}",
            passes="The draft and its claims, to the Critic for checking.",
            items=[dict(label=c["text"], note=f"{c['id']} · {c['kind']}") for c in claims[:6]])

    if k == "critic_citation_check":
        probs = d.get("problems") or []
        return dict(did="Checked that every source the draft cites exists, and that each value it states appears in the passage it cites.",
                    happened=("All %d claims cite real sources, and every value appears in them." % d.get("claims_checked", 0)) if not probs else f"{_n(len(probs), 'problem', 'problems')} found.",
                    passes="The claims, to the cross-check." if not probs else "The problems, to the Judge.",
                    items=[dict(label=p["message"], note=p["claim"]) for p in probs[:6]])

    if k == "critic_cross_check":
        cons = d.get("contradictions") or []
        live = d.get("for_the_resolver") or 0
        return dict(did="Used NLI to compare the retrieved passages that are about the same rule, looking for two that contradict each other.",
                    happened=(f"{d.get('passages')} passages were retrieved and {_n(d.get('related_pairs', 0), 'pair was', 'pairs were')} compared. "
                              + (f"{_n(len(cons), 'pair contradicts', 'pairs contradict')} each other (NLI confidence at or above {round((d.get('nli_threshold') or 0.8) * 100)}%)." if cons else "No two contradict each other.")),
                    passes=("The conflict between sources that are both in force, to the Resolver, which decides which one applies." if live else
                            ("The passages, to the next check. The conflict involves a source that is not in force, so the trust rules will set it aside." if cons else "The passages, to the next check. Nothing to resolve.")),
                    items=[dict(label=f"{_doc(c['a'])} and {_doc(c['b'])}", note=f"{round(c['contradiction'] * 100)}%") for c in cons[:4]])

    if k == "critic_split_claims":
        claims = d.get("claims") or []
        return dict(did="Checked that each claim states one fact, so each can be checked on its own.",
                    happened=f"Read {_n(len(claims), 'claim', 'claims')}.", passes="The claims, to the pro and con check.",
                    items=[dict(label=c["text"], note=f"{c['id']} · {c['kind']}") for c in claims[:6]])

    if k == "critic_argue_claims":
        cl = d.get("claims") or []
        return dict(did="For each claim, asked NLI whether each passage supports it or contradicts it. It looked at the cited passages, the other versions and a fresh search of the corpus.",
                    happened=" ".join(f"{c['id']}: {c['checked']} passages checked, {c['supporting']} support it, {c['contradicting']} contradict it." for c in cl) or "There were no factual claims to check.",
                    passes="The evidence for and against each claim, to the date and scope check.")

    if k == "critic_date_scope":
        stale = d.get("out_of_date") or {}
        notes = d.get("notes") or []
        return dict(did="Checked that each cited source is in force on the as-of date, and that the rule's region and any group named in the question fit.",
                    happened=(("Out of date: " + "; ".join(f"{a} ({b})" for a, b in stale.items()) + ". ") if stale else "Every cited source is in force. ") + (" ".join(notes) if notes else "Nothing about region or group needed attention."),
                    passes="Which claims rest on a source in force, to the Judge.")

    if k == "critic_judge":
        route, issues, v = d.get("route"), d.get("issues") or [], d.get("verdicts") or {}
        counts = ", ".join(f"{n} {w.lower()}" for w, n in v.items())
        if route == "pass":
            pass_on = d.get("passed_on") or {}
            return dict(did="Gave each claim a verdict (supported, unsupported or stale) from the evidence, and decided whether the draft can go on.",
                        happened=f"Verdicts: {counts or 'none'}. The draft holds up against the sources.",
                        passes=f"The draft, with what the Critic found ({_n(pass_on.get('conflicts_between_current_versions', 0), 'conflict', 'conflicts')} between current versions), to the Resolver.")
        return dict(did="Gave each claim a verdict from the evidence, and decided whether the draft can go on.", happened=f"Verdicts: {counts or 'none'}. The draft has problems.",
                    passes="The draft, with the problems, back to the Synthesizer.", items=[dict(label=_plain(i)) for i in issues[:6]])

    if k == "resolve":
        if d.get("note"):
            return dict(did="Applied the trust rules before any draft was needed.", happened=_plain(d.get("reason") or ""), passes="Nothing to word. This is the answer.")
        rule = RULE_WORD.get(d.get("rule_applied"), d.get("rule_applied") or "none")
        return dict(did="Applied the trust rules to the sources the Critic passed on: drop drafts and out-of-date versions, follow replace and amend links, then compare authority, then effective date.",
                    happened=f"Status {str(d.get('status')).replace('_', ' ').lower()}, value {d.get('final_value') or 'none'}. Decided by: {rule}. {d.get('reason') or ''}".strip(),
                    passes="The decision (value, and which sources win and why), to the Route step.",
                    items=[dict(label=_plain(t)) for t in (d.get("steps") or [])[:6]])

    if k == "route":
        res = next((b["detail"] for b in reversed(before) if b["key"] == "resolve"), {})
        said = f"The Resolver decided {res.get('final_value') or 'no value'} ({RULE_WORD.get(res.get('rule_applied'), res.get('rule_applied') or 'no rule')}). " if res else ""
        issues = [_plain(i) for i in d.get("issues") or []]
        if not d.get("note"):                              # the Critic sending the draft back
            return dict(did="The Critic found problems in the draft, so it sent the draft back instead of passing it on.",
                        happened=f"{_n(len(issues), 'problem', 'problems')} found.", passes="The draft and the problems, back to the Synthesizer.", items=[dict(label=i) for i in issues[:6]])
        if d.get("route") == "pass":
            return dict(did="Compared the draft's ruling (which sources win, and why) with the Resolver's decision.", happened=said + "The draft agrees with the decision.", passes="The draft, to Finalize.")
        return dict(did="Compared the draft's ruling (which sources win, and why) with the Resolver's decision.",
                    happened=said + "The draft's ruling disagrees with it. " + (res.get("rule_applied") == "no_conflict" and "All the sources state the same value, so the Resolver sees no winner and no loser, but the draft named one. " or "") + "The Resolver's decision always wins, so the draft has to be rewritten to match.",
                    passes="The draft goes back to the Synthesizer together with the decision, for another round. What differed is listed below.",
                    items=[dict(label=i) for i in issues[:6]])

    if k == "finalize":
        return dict(did="Fixed the status, the value and the sources shown to the user.",
                    happened=f"Status {str(d.get('status')).replace('_', ' ').lower()}. Outcome: {d.get('outcome')}. {_n(d.get('cited', 0), 'source', 'sources')} cited."
                             + (" Escalated to a person." if d.get("escalated") else ""),
                    passes="The answer, to the user, and the record, to the Passport.")

    if k == "passport":
        return dict(did="Wrote the question, the sources, the claim verdicts and the decision into the hash-chained audit log.",
                    happened=f"Record {str(d.get('hash') or '')[:12]}… written under trust rules v{d.get('trust_config_version')}.", passes="Nothing. This is the end of the run.")
    return None


def add_explanations(steps: list) -> list:
    out: list = []
    for s in steps:
        extra = _explain(s, out)
        out.append(dict(s, detail=dict(s.get("detail") or {}, **extra)) if extra else s)
    return out
