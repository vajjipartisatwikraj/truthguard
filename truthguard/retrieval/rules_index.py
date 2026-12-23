"""Rule index: one 'rule card' per extracted rule key, searchable by field-aware BM25 and by vector.

A card is built only from fields the ingestion already extracted (topic, subject, region), so the
index works for any document set whose clauses were parsed into rules. Chunks whose rule could not
be extracted stay reachable through the plain chunk-level search.
"""
from __future__ import annotations

import re
import time

GLOSS_CHARS = 200

DDL = """
CREATE TABLE IF NOT EXISTS rules(rule_key TEXT PRIMARY KEY, topic TEXT, subject TEXT, region TEXT,
  n_chunks INTEGER, n_docs INTEGER, card TEXT, gloss TEXT);
CREATE VIRTUAL TABLE IF NOT EXISTS rules_fts USING fts5(rule_key UNINDEXED, topic, subject, region);
CREATE VIRTUAL TABLE IF NOT EXISTS chunks_fts2 USING fts5(chunk_id UNINDEXED, topic, subject, region, text);
"""


def card_text(topic: str, subject: str, region) -> str:
    return f"{topic} for {subject}" + (f" in {region}" if region else "")


def build_rule_index(store, embed: bool = True) -> dict:
    """(Re)build rule cards, their keyword index, the field-aware chunk index and card vectors."""
    t0 = time.perf_counter()
    db = store.db
    db.executescript(DDL)
    if "gloss" not in {r[1] for r in db.execute("PRAGMA table_info(rules)")}:
        db.execute("ALTER TABLE rules ADD COLUMN gloss TEXT")                 # an index built before glosses existed
    db.execute("DELETE FROM rules")
    db.execute("DELETE FROM rules_fts")
    db.execute("DELETE FROM chunks_fts2")
    rows = db.execute(
        "SELECT rule_key, MIN(topic) topic, MIN(subject) subject, MIN(region) region, COUNT(*) n_chunks, "
        "COUNT(DISTINCT doc_uid) n_docs FROM chunks WHERE rule_key IS NOT NULL AND topic IS NOT NULL "
        "AND subject IS NOT NULL GROUP BY rule_key").fetchall()
    glosses: dict = {}
    for r in rows:
        # a rule read by the language model has no fixed sentence shape, so its card also carries the first words of the clause: a
        # question says "come into the office" where the rule is named "on-site work requirement"
        g = db.execute("SELECT section, text FROM chunks WHERE rule_key=? AND flags LIKE '%read_by_model%' ORDER BY ord LIMIT 1", (r["rule_key"],)).fetchone()
        head = re.sub(r"\s+", " ", (g["section"] or "").split("›")[-1]).strip() if g else ""          # the heading the clause sits under names its topic too
        glosses[r["rule_key"]] = re.sub(r"\s+", " ", ((head + ". ") if head and head.lower() != "preamble" else "") + g["text"]).strip()[:GLOSS_CHARS] if g else ""
        db.execute("INSERT INTO rules VALUES (?,?,?,?,?,?,?,?)",
                   (r["rule_key"], r["topic"], r["subject"], r["region"], r["n_chunks"], r["n_docs"],
                    card_text(r["topic"], r["subject"], r["region"]), glosses[r["rule_key"]]))
        db.execute("INSERT INTO rules_fts(rule_key, topic, subject, region) VALUES (?,?,?,?)",
                   (r["rule_key"], r["topic"], r["subject"], r["region"] or ""))
    db.execute("INSERT INTO chunks_fts2(chunk_id, topic, subject, region, text) "
               "SELECT chunk_id, COALESCE(topic,''), COALESCE(subject,''), COALESCE(region,''), text FROM chunks")
    db.commit()
    t1 = time.perf_counter()
    n_vec = 0
    if embed:                                      # the collection must exist even when there are no rules yet (an empty corpus)
        import uuid
        from qdrant_client.models import Distance, PointStruct, VectorParams
        client = store._client()
        if client.collection_exists("rules"):
            client.delete_collection("rules")
        client.create_collection("rules", vectors_config=VectorParams(size=store.cfg.embed_dim, distance=Distance.COSINE))
        if rows:
            cards = [card_text(r["topic"], r["subject"], r["region"]) + (f". {glosses[r['rule_key']]}" if glosses[r["rule_key"]] else "") for r in rows]
            vecs = store._embed(cards)
            client.upsert("rules", points=[
                PointStruct(id=str(uuid.uuid5(uuid.NAMESPACE_URL, "rule:" + r["rule_key"])), vector=v,
                            payload={"rule_key": r["rule_key"]}) for r, v in zip(rows, vecs)])
            n_vec = len(rows)
    return dict(rules=len(rows), rule_vectors=n_vec, sql_seconds=round(t1 - t0, 3),
                total_seconds=round(time.perf_counter() - t0, 3))
