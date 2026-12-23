"""Removing one document, and everything that was made from it, from the library.

What goes: the document row and its format variants (files with the same content), every clause and paragraph, their search entries
(keyword index and vector index), the links to and from it, its review items, its private-data vault entries, its ingest log, the
hashes that told "this file was uploaded before" (so the same file can be added again), and the stored copies of the file.
Then the rule index (the rule cards and their vectors) and the document graph are rebuilt, so no rule that only this document
stated stays behind.

What stays, on purpose: the signed audit trail of past answers (it is hash-chained and records what was true when the answer was
given) and the answer cache of the language model, which is keyed by clause text and never holds a document.

The caller must hold the engine (Retriever and Resolver closed): this opens the stores itself.
"""
from __future__ import annotations

import time
from pathlib import Path
from typing import Optional

from ..config import Config
from ..retrieval.rules_index import build_rule_index
from .store import Store


def delete_document(cfg: Config, uid: str, embed: bool = True) -> Optional[dict]:
    """Delete `uid`. Returns what was removed, or None if there is no such document."""
    store = Store(cfg)
    ms, t = {}, time.perf_counter()

    def lap(name: str) -> None:                     # how long each phase took, for the Dev Mode trace
        nonlocal t
        now = time.perf_counter()
        ms[name] = round((now - t) * 1000, 1)
        t = now

    try:
        db = store.db
        row = db.execute("SELECT doc_uid, doc_id, title, sha256, near_dup_of FROM documents WHERE doc_uid=?", (uid,)).fetchone()
        if not row:
            return None
        # a file that is the first copy of a content takes its format variants with it; a variant is removed alone
        uids = [uid] + ([] if row["near_dup_of"] else [r[0] for r in db.execute("SELECT doc_uid FROM documents WHERE near_dup_of=?", (uid,))])
        marks = ",".join("?" * len(uids))
        chunk_ids = [r[0] for r in db.execute(f"SELECT chunk_id FROM chunks WHERE doc_uid IN ({marks})", uids)]
        shas = {r[0] for r in db.execute(f"SELECT sha256 FROM documents WHERE doc_uid IN ({marks})", uids) if r[0]}
        shas |= {r[0] for r in db.execute(f"SELECT sha256 FROM aliases WHERE doc_uid IN ({marks})", uids) if r[0]} if not row["near_dup_of"] else set()
        review_ids = [r[0] for r in db.execute(f"SELECT id FROM review_queue WHERE doc_uid IN ({marks})", uids)]
        rules_before = db.execute("SELECT COUNT(DISTINCT rule_key) FROM chunks WHERE rule_key IS NOT NULL").fetchone()[0]
        lap("find")

        # ---- vectors first: they are the one store that is not in the SQL database
        n_vectors = 0
        if chunk_ids:
            client = store._client()
            if client.collection_exists("chunks"):
                from qdrant_client.models import PointIdsList
                for i in range(0, len(chunk_ids), 256):
                    client.delete("chunks", points_selector=PointIdsList(points=[store.point_id(c) for c in chunk_ids[i:i + 256]]))
                n_vectors = len(chunk_ids)
        lap("vectors")

        counts = {}
        for i in range(0, len(chunk_ids), 500):
            part = chunk_ids[i:i + 500]
            db.execute(f"DELETE FROM chunks_fts WHERE chunk_id IN ({','.join('?' * len(part))})", part)
        for name, sql, args in (
            ("chunks", f"DELETE FROM chunks WHERE doc_uid IN ({marks})", uids),
            ("raw_links", f"DELETE FROM raw_links WHERE from_uid IN ({marks})", uids),
            ("links", f"DELETE FROM links WHERE from_uid IN ({marks}) OR to_uid IN ({marks})", uids + uids),
            ("review_items", f"DELETE FROM review_queue WHERE doc_uid IN ({marks})", uids),
            ("private_data_entries", f"DELETE FROM pii_vault WHERE doc_uid IN ({marks})", uids),
            ("ingest_log", f"DELETE FROM ingest_log WHERE doc_uid IN ({marks})", uids),
            ("file_hashes", f"DELETE FROM aliases WHERE doc_uid IN ({marks}) OR sha256 IN ({','.join('?' * len(shas)) or 'NULL'})", uids + sorted(shas)),
            ("documents", f"DELETE FROM documents WHERE doc_uid IN ({marks})", uids),
        ):
            counts[name] = db.execute(sql, args).rowcount
        db.commit()
        lap("records")

        # ---- stored copies of the files
        removed_files = 0
        for sha in shas:
            for f in Path(cfg.originals_dir).glob(f"{sha}*"):
                f.unlink(missing_ok=True)
                removed_files += 1
        lap("files")

        # ---- what was derived from all documents together
        index = build_rule_index(store, embed=embed)
        store.write_graph()
        rules_after = db.execute("SELECT COUNT(DISTINCT rule_key) FROM chunks WHERE rule_key IS NOT NULL").fetchone()[0]
        db.commit()
        lap("rebuild")
        return dict(doc_uid=uid, doc_id=row["doc_id"], title=row["title"], n_documents=len(uids), vectors=n_vectors, files=removed_files,
                    rules_removed=max(0, rules_before - rules_after), rules_left=rules_after, sha256=sorted(shas), review_ids=review_ids,
                    index=index, ms=ms, **counts)
    finally:
        store.close()
