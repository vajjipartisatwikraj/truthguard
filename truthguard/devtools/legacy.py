"""Show runs recorded before the Retriever was split into steps in the same shape as new runs.

Old runs hold one "retrieve" step. Its record still has the rankings, the chosen rules and the relevance result, so the
first four Retriever steps can be shown from it. The scope check and the fetch were not recorded and are not invented.
Remove this file (and its one call in store.py) once those old runs are gone.
"""
from __future__ import annotations

from .explain import add_explanations


def _items(rows, n=3):
    return [dict(label=r.get("card") or r.get("rule_key"), note=f"#{i + 1}") for i, r in enumerate((rows or [])[:n])]


def _expand(step: dict) -> list:
    d = step["detail"]
    if d.get("skipped"):
        why = d["skipped"]
        return [dict(step, key=k, title=t, detail=dict(skipped=why), duration_ms=0) for k, t in
                (("search_keywords", "Keyword search"), ("search_meaning", "Meaning search"), ("search_merge", "Merge and rerank"), ("relevance", "Relevance check"))]
    rankers, chosen, rel = d.get("rankers") or {}, d.get("routed_rules") or [], d.get("relevance")
    out = []

    def search(key, title, name, did):
        rows = rankers.get(name) or []
        happened = f"The best match is \"{rows[0]['card']}\"." if rows else "No rule card matched."
        out.append(dict(step, key=key, title=title, duration_ms=None, status="ok" if rows else "warn",
                        detail=dict(did=did, happened=happened, passes="The ranked rule cards, to the merge step." if rows else "Nothing from this search.", items=_items(rows))))

    search("search_keywords", "Keyword search", "bm25", "Looked for the question's words in every rule card (BM25).")
    search("search_meaning", "Meaning search", "vector", "Turned the question into a vector and looked for the rule cards closest in meaning (Qdrant).")
    if chosen:
        first = (rankers.get("bm25") or [{}])[0].get("rule_key") == (rankers.get("vector") or [{}])[0].get("rule_key") == chosen[0]["rule_key"]
        agree = "Both searches ranked it first." if first else "The two searches did not agree, so the reranker decided."
        merge = dict(did="Combined the two lists. Then a cross-encoder read the question next to each rule card and scored how well the rule answers it.",
                     happened=f"Best rule: \"{chosen[0]['card']}\". {agree}", passes=f"The {len(chosen)} best rules, with their scores, to the relevance check.",
                     items=[dict(label=r["card"], note="score " + (f"{r['score']:.2f}" if r.get("score") is not None else "n/a")) for r in chosen[:3]])
    else:
        merge = dict(did="Combined the two lists and reranked them.", happened="No rule was found.", passes="Nothing.", items=[])
    out.append(dict(step, key="search_merge", title="Merge and rerank", duration_ms=None, status="ok" if chosen else "warn", detail=merge))

    did = "Took the staff group and region out of the question, then compared what is left with the topic of the best rule."
    if not chosen:
        rd, status = dict(did="Would compare the question's topic with the best rule's topic.", happened="There was no rule to check.", passes="Nothing."), "skipped"
    elif not rel or not rel.get("enabled"):
        rd, status = dict(did="Compares the question's topic with the best rule's topic.", happened="The check was switched off.", passes="The best rule, unchecked."), "skipped"
    else:
        pct = round((rel.get("probability") or 0) * 100)
        ok = bool(rel.get("ok"))
        rd = dict(did=did, topic=rel.get("topic"), match=pct, passed=ok,
                  happened=f"Topic match {pct}% for \"{rel.get('topic')}\". " + ("It is about the same thing." if ok else "Too low: the closest rule is about something else."),
                  passes="The best rule, to the next step." if ok else "Nothing. The answer is Not covered and the question stops here.")
        status = "ok" if ok else "warn"
    out.append(dict(step, key="relevance", title="Relevance check", duration_ms=None, status=status, detail=rd))
    return out


def upgrade_steps(steps: list) -> list:
    """Replace an old one-step retrieval by its parts, number the steps again, and add the plain-language account of every step."""
    if not any(s["key"] == "retrieve" for s in steps):
        return add_explanations(steps)
    out: list = []
    for s in steps:
        out.extend(_expand(s) if s["key"] == "retrieve" else [s])
    return add_explanations([dict(s, idx=i) for i, s in enumerate(out)])
