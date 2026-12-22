"""Read-only view of how documents relate, built from the evidence store (not from a cached file).

Nodes   one per document (near-duplicates folded into their original), with the rules it states.
Edges   1. links the ingestion found in the documents' own text: replaces, amends, withdraws, temporarily_overrides, and
           inferred_next_version (a guess from the titles), each with the sentence that states it, the clauses it touches, its confidence
        2. conflicts_with: two documents state different values for the same rule and NO link orders them. Computed here from the
           clauses; these are the conflicts the trust rules (or a person) still have to settle.
"""
from __future__ import annotations

import sqlite3
from collections import Counter, defaultdict
from pathlib import Path


class GraphReader:
    def __init__(self, db_path: Path):
        self.path = Path(db_path)
        self._cache: tuple = (None, None)

    def get(self) -> dict:
        if not self.path.exists():
            return dict(nodes=[], edges=[], stats=dict(nodes=0, edges=0))
        mtime = self.path.stat().st_mtime
        if self._cache[0] != mtime:
            self._cache = (mtime, self._build())
        return self._cache[1]

    def _build(self) -> dict:
        c = sqlite3.connect(f"file:{self.path.as_posix()}?mode=ro", uri=True, timeout=10)
        c.row_factory = sqlite3.Row
        try:
            docs = {r["doc_uid"]: dict(r) for r in c.execute(
                "SELECT doc_uid, doc_id, title, doc_type, authority, status, version, effective_date, expiry_date "
                "FROM documents WHERE near_dup_of IS NULL")}
            rules_of: dict = defaultdict(list)
            by_rule: dict = defaultdict(dict)
            for r in c.execute("SELECT c.doc_uid, c.rule_key, c.topic, c.subject, c.region, c.value_text FROM chunks c "
                               "JOIN documents d ON d.doc_uid=c.doc_uid WHERE c.kind='clause' AND c.rule_key IS NOT NULL AND d.near_dup_of IS NULL"):
                label = f"{r['topic']} for {r['subject']}" + (f" in {r['region']}" if r["region"] else "")
                rules_of[r["doc_uid"]].append(label)
                by_rule[r["rule_key"]].setdefault(r["doc_uid"], (r["value_text"], label))
            links = [dict(r) for r in c.execute(
                "SELECT from_uid, to_uid, type, explicit, confidence, clauses, evidence FROM links WHERE resolved=1")]
        finally:
            c.close()

        edges, linked = [], set()
        for l in links:
            if l["from_uid"] in docs and l["to_uid"] in docs:
                edges.append(dict(source=l["from_uid"], target=l["to_uid"], type=l["type"], explicit=bool(l["explicit"]), confidence=l["confidence"],
                                  clauses=l["clauses"], evidence=l["evidence"], rules=[]))
                linked.add(frozenset((l["from_uid"], l["to_uid"])))

        pair_rules: dict = defaultdict(list)
        for rule_key, per_doc in by_rule.items():
            uids = list(per_doc)
            for i, a in enumerate(uids):
                for b in uids[i + 1:]:
                    if per_doc[a][0] != per_doc[b][0] and frozenset((a, b)) not in linked:
                        pair_rules[tuple(sorted((a, b)))].append(dict(rule=per_doc[a][1], values={a: per_doc[a][0], b: per_doc[b][0]}))
        for (a, b), hits in pair_rules.items():
            edges.append(dict(source=a, target=b, type="conflicts_with", explicit=False, confidence=None, clauses=None, evidence=None, rules=hits[:4]))

        degree = Counter()
        for e in edges:
            degree[e["source"]] += 1
            degree[e["target"]] += 1
        nodes = [dict(id=u, doc_id=d["doc_id"], title=d["title"], doc_type=d["doc_type"], effective_date=d["effective_date"], expiry_date=d["expiry_date"],
                      authority=d["authority"], status=d["status"], version=d["version"], degree=degree[u], n_rules=len(rules_of[u]), rules=sorted(set(rules_of[u]))[:5])
                 for u, d in docs.items()]
        types = Counter(e["type"] for e in edges)
        return dict(nodes=nodes, edges=edges, stats=dict(
            nodes=len(nodes), edges=len(edges), linked_documents=sum(1 for n in nodes if n["degree"]), isolated_documents=sum(1 for n in nodes if not n["degree"]),
            edge_types=dict(types), doc_types=dict(Counter(n["doc_type"] for n in nodes))))
