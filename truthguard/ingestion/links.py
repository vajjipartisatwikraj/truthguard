"""Stage 5: supersession detection and link resolution.

Detection finds statements such as 'replaces', 'amends clause X of', 'withdrawn', 'temporarily
overrides'. Resolution maps the referenced document to a stored document. When the target has
no readable ID (stripped metadata), it is matched by shared rules, title, version and date.
Ambiguous links stay unresolved and go to the review queue.
"""
from __future__ import annotations

import json
import re
from collections import defaultdict

import networkx as nx

from .rules import norm

ID = r"(?P<tid>[A-Z]{2,6}(?:-[A-Z0-9]{2,8}){1,3})"
PATTERNS = [
    ("replaces", re.compile(rf"\breplaces {ID}(?: \((?P<title>.+?), version (?P<ver>[\w.\-]+)\))?")),
    ("replaces", re.compile(rf"{ID} is hereby superseded by this")),
    ("replaces", re.compile(rf"{ID} is withdrawn and replaced by")),
    ("replaces", re.compile(rf"\bsupersedes {ID}(?: \((?P<title>.+?)\))?")),
    ("amends", re.compile(rf"\bmodifies {ID}")),
    ("amends", re.compile(rf"Clause (?P<no>\d+\.\d+) of {ID} is amended")),
    ("withdraws", re.compile(rf"Clause (?P<no>\d+\.\d+) of {ID} .*?is withdrawn")),
    ("temporarily_overrides", re.compile(rf"temporarily overrides clause (?P<no>\d+\.\d+) of {ID}")),
]


def extract_raw_links(doc_uid: str, chunks: list) -> list:
    out = []
    for ch in chunks:
        if ch.kind == "table_row":
            continue
        for typ, rx in PATTERNS:
            for m in rx.finditer(ch.text):
                gd = m.groupdict()
                out.append(dict(
                    from_uid=doc_uid, type=typ, target_id=gd["tid"], target_title=gd.get("title"),
                    target_version=gd.get("ver"), clause_to=gd.get("no"), clause_from=ch.clause_no,
                    source_rule_key=ch.rule.rule_key if ch.rule else None, chunk_id=ch.chunk_id,
                    evidence=ch.text[:240]))
    return out


def _load_docs(db) -> dict:
    docs = {}
    for r in db.execute("SELECT doc_uid, doc_id, title, doc_type, version, effective_date FROM documents "
                        "WHERE near_dup_of IS NULL"):
        docs[r["doc_uid"]] = dict(uid=r["doc_uid"], doc_id=r["doc_id"], title=r["title"], doc_type=r["doc_type"],
                                  version=r["version"], eff=r["effective_date"], rule_keys=set(), clauses={})
    for r in db.execute("SELECT doc_uid, clause_no, rule_key FROM chunks WHERE kind='clause' AND rule_key IS NOT NULL"):
        d = docs.get(r["doc_uid"])
        if d:
            d["rule_keys"].add(r["rule_key"])
            d["clauses"][r["clause_no"]] = r["rule_key"]
    return docs


def _score(src: dict, cand: dict, grp: dict) -> float:
    keys = {grp["source_rule_key"]} if grp.get("source_rule_key") else src["rule_keys"]
    shared = keys & cand["rule_keys"]
    if not shared:
        return float("-inf")
    s = 3.0 * len(shared)
    if grp.get("clause_to") and cand["clauses"].get(grp["clause_to"]) in shared:
        s += 2
    if grp.get("target_title"):
        s += 3 if norm(cand["title"]) == norm(grp["target_title"]) else -3
    if norm(cand["title"]) == norm(src["title"]):
        s += 1
    if grp["type"] == "replaces" and cand["doc_type"] and cand["doc_type"] == src["doc_type"]:
        s += 1
    if grp.get("target_version") and cand["version"]:
        s += 2 if cand["version"] == grp["target_version"] else -5
    if src["eff"] and cand["eff"]:
        s += 1 if cand["eff"] <= src["eff"] else -1
    return s


def resolve_links(store) -> dict:
    """Rebuild explicit links from raw links. Idempotent."""
    db = store.db
    docs = _load_docs(db)
    by_id: dict = defaultdict(list)
    for d in docs.values():
        if d["doc_id"]:
            by_id[d["doc_id"]].append(d)
    db.execute("DELETE FROM links")
    db.execute("DELETE FROM review_queue WHERE reason IN ('unresolved_link','supersession_cycle','ambiguous_link')")

    groups: dict = {}
    for r in db.execute("SELECT * FROM raw_links ORDER BY id"):
        k = (r["from_uid"], r["type"], r["target_id"])
        g = groups.setdefault(k, dict(from_uid=r["from_uid"], type=r["type"], target_id=r["target_id"],
                                      target_title=None, target_version=None, clause_to=None,
                                      source_rule_key=None, pairs=[], evidence=r["evidence"]))
        g["target_title"] = g["target_title"] or r["target_title"]
        g["target_version"] = g["target_version"] or r["target_version"]
        if r["clause_to"]:
            g["clause_to"] = g["clause_to"] or r["clause_to"]
            g["source_rule_key"] = g["source_rule_key"] or r["source_rule_key"]
            g["pairs"].append([r["clause_from"], r["clause_to"]])

    stats = dict(resolved=0, unresolved=0, ambiguous=0)
    merged: dict = {}
    for g in groups.values():
        src = docs.get(g["from_uid"])
        if src is None:
            continue
        target, conf = None, 0.0
        exact = [d for d in by_id.get(g["target_id"], []) if d["uid"] != src["uid"]]
        if exact:
            target, conf = exact[0], 0.98
        else:
            scored = sorted(((_score(src, c, g), c) for c in docs.values() if c["uid"] != src["uid"]),
                            key=lambda x: -x[0])
            scored = [x for x in scored if x[0] > float("-inf")]
            if scored:
                top = [c for s, c in scored if s == scored[0][0]]
                if len(top) > 1:
                    earlier = [c for c in top if c["eff"] and src["eff"] and c["eff"] <= src["eff"]]
                    earlier.sort(key=lambda c: c["eff"], reverse=True)
                    if earlier and (len(earlier) == 1 or earlier[0]["eff"] != earlier[1]["eff"]):
                        target, conf = earlier[0], 0.65
                else:
                    target, conf = top[0], 0.85 if scored[0][0] >= 6 else 0.7
        if target is None:
            store.add_review(src["uid"], None, "unresolved_link",
                             f"{g['type']} {g['target_id']}: target not found or ambiguous")
            db.execute("INSERT INTO links(from_uid,to_uid,type,explicit,confidence,clauses,evidence,target_ref,resolved) "
                       "VALUES (?,?,?,?,?,?,?,?,0)",
                       (src["uid"], None, g["type"], 1, 0.0, json.dumps(g["pairs"]), g["evidence"], g["target_id"]))
            stats["unresolved"] += 1
            continue
        key = (src["uid"], target["uid"], g["type"])
        m = merged.setdefault(key, dict(conf=conf, pairs=[], evidence=g["evidence"], ref=g["target_id"]))
        m["conf"] = max(m["conf"], conf)
        m["pairs"] += g["pairs"]
    for (f, t, typ), m in merged.items():
        db.execute("INSERT INTO links(from_uid,to_uid,type,explicit,confidence,clauses,evidence,target_ref,resolved) "
                   "VALUES (?,?,?,?,?,?,?,?,1)",
                   (f, t, typ, 1, m["conf"], json.dumps(m["pairs"]), m["evidence"], m["ref"]))
        stats["resolved"] += 1

    # cycles in the replaces graph
    g = nx.DiGraph()
    for r in db.execute("SELECT from_uid, to_uid FROM links WHERE resolved=1 AND type='replaces'"):
        g.add_edge(r["from_uid"], r["to_uid"])
    stats["cycles"] = 0
    for cyc in nx.simple_cycles(g):
        stats["cycles"] += 1
        for uid in cyc:
            store.add_review(uid, None, "supersession_cycle", " -> ".join(cyc))

    # inferred (non-explicit) version chain: same rule, same doc type and title, ordered by effective date
    explicit_pairs = {(r["from_uid"], r["to_uid"]) for r in db.execute("SELECT from_uid,to_uid FROM links WHERE resolved=1")}
    fam: dict = defaultdict(list)
    for d in docs.values():
        if d["eff"]:
            for k in d["rule_keys"]:
                fam[(k, d["doc_type"], norm(d["title"]))].append(d)
    inferred = set()
    for members in fam.values():
        members.sort(key=lambda d: d["eff"])
        for a, b in zip(members, members[1:]):
            if a["eff"] == b["eff"] or (b["uid"], a["uid"]) in explicit_pairs or (a["uid"], b["uid"]) in explicit_pairs:
                continue
            inferred.add((b["uid"], a["uid"]))
    for f, t in inferred:
        db.execute("INSERT INTO links(from_uid,to_uid,type,explicit,confidence,clauses,evidence,target_ref,resolved) "
                   "VALUES (?,?,?,?,?,?,?,?,1)", (f, t, "inferred_next_version", 0, 0.5, "[]", "", None))
    stats["inferred"] = len(inferred)
    db.commit()
    return stats
