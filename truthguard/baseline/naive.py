"""Naive RAG baseline: plain hybrid chunk retrieval, top-5 passages, one LLM call, no checks."""
from __future__ import annotations

import re

from ..retrieval.search import RetrieverConfig

K = 5
PROMPT = """You are a company policy assistant. Answer the question using only the passages below.
If the passages do not contain the answer, set "answer" to null.
If the passages show that the rule was withdrawn, set "answer" to "WITHDRAWN".
Reply with JSON only: {{"answer": "<the value exactly as stated, for example 14 calendar days or USD 75, or null>", "explanation": "<one sentence>", "sources": ["S1"]}}

Passages:
{passages}

Question: {question}"""


def prepare(question: str, retriever) -> dict:
    keys = retriever.search(question, RetrieverConfig())[:K]
    passages = [retriever.fetch(k) for k in keys]
    text = "\n".join(f"[S{i}] {p['title']}, {('clause ' + p['clause_no']) if p['clause_no'] else 'paragraph'}: {p['text']}"
                     for i, p in enumerate(passages, 1))
    return dict(question=question, passages=passages, keys=keys, prompt=PROMPT.format(passages=text, question=question))


def extractive(prep: dict) -> dict:
    """LLM-free stand-in for naive RAG: answer with the value stated by the highest-ranked retrieved clause.

    It models a reader that trusts the top passage. It is NOT the real LLM baseline; it exists so the comparison
    can run while the LLM quota is unavailable, and it is labelled as a proxy wherever it is reported.
    """
    from ..core.values import NONE, values_in
    ans, cited = None, []
    for p, key in zip(prep["passages"], prep["keys"]):
        if not p["clause_no"]:
            continue                                   # skip paragraphs; only clauses state values
        if "withdrawn" in p["text"].lower():
            ans, cited = NONE, [tuple(key[:2])]
            break
        vals = values_in(p["text"])
        if vals:
            num, unit = vals[0]
            ans, cited = f"{num:g} {unit}", [tuple(key[:2])]
            break
    return dict(system="naive_extractive_proxy", answer_value=ans, answer_text=None, cited=cited, llm_ok=True, parsed_ok=True,
                retrieved=[dict(chunk_id=p["chunk_id"], doc_id=p["doc_id"], clause_no=p["clause_no"]) for p in prep["passages"]])


def finish(prep: dict, parsed, raw, meta) -> dict:
    ans = parsed.get("answer") if isinstance(parsed, dict) else None
    ans = None if ans in (None, "", "null", "None") else str(ans)
    labels = parsed.get("sources", []) if isinstance(parsed, dict) else []
    cited = set()
    for lab in labels:
        m = re.search(r"\d+", str(lab))
        if m and 1 <= int(m.group()) <= len(prep["keys"]):
            cited.add(tuple(prep["keys"][int(m.group()) - 1][:2]))
    return dict(system="naive_rag", answer_value=ans, answer_text=(parsed or {}).get("explanation") if isinstance(parsed, dict) else None,
                cited=sorted(cited, key=str), llm_ok=bool(meta.get("ok")), parsed_ok=isinstance(parsed, dict),
                retrieved=[dict(chunk_id=p["chunk_id"], doc_id=p["doc_id"], clause_no=p["clause_no"]) for p in prep["passages"]])
