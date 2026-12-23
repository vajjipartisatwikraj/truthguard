"""Stage 7: evidence store. One chunk ID everywhere: SQLite, FTS5 (BM25), Qdrant, graph."""
from __future__ import annotations

import json
import shutil
import sqlite3
import uuid
from datetime import datetime, timezone
from typing import Optional

from ..config import Config

SCHEMA = """
CREATE TABLE IF NOT EXISTS documents(
  doc_uid TEXT PRIMARY KEY, sha256 TEXT, filename TEXT, fmt TEXT, doc_id TEXT, doc_id_src TEXT,
  title TEXT, doc_type TEXT, authority INTEGER, status TEXT, version TEXT, issue_date TEXT,
  effective_date TEXT, expiry_date TEXT, meta_json TEXT, parse_method TEXT, parse_conf REAL,
  n_pages INTEGER, content_hash TEXT, near_dup_of TEXT, has_header INTEGER, injection_flag INTEGER,
  text_masked TEXT, ingested_at TEXT);
CREATE TABLE IF NOT EXISTS aliases(
  sha256 TEXT, filename TEXT, doc_uid TEXT, role TEXT, PRIMARY KEY(sha256, filename));
CREATE TABLE IF NOT EXISTS chunks(
  chunk_id TEXT PRIMARY KEY, doc_uid TEXT, kind TEXT, clause_no TEXT, section TEXT, page INTEGER,
  ord INTEGER, text TEXT, rule_key TEXT, topic TEXT, subject TEXT, region TEXT, value_text TEXT,
  value_num REAL, unit TEXT, exception TEXT, withdrawn INTEGER, flags TEXT, value_kind TEXT DEFAULT 'number', conditions TEXT);
CREATE INDEX IF NOT EXISTS idx_chunks_doc ON chunks(doc_uid);
CREATE INDEX IF NOT EXISTS idx_chunks_rule ON chunks(rule_key);
CREATE TABLE IF NOT EXISTS raw_links(
  id INTEGER PRIMARY KEY AUTOINCREMENT, from_uid TEXT, type TEXT, target_id TEXT, target_title TEXT,
  target_version TEXT, clause_to TEXT, clause_from TEXT, source_rule_key TEXT, chunk_id TEXT,
  evidence TEXT);
CREATE TABLE IF NOT EXISTS links(
  link_id INTEGER PRIMARY KEY AUTOINCREMENT, from_uid TEXT, to_uid TEXT, type TEXT, explicit INTEGER,
  confidence REAL, clauses TEXT, evidence TEXT, target_ref TEXT, resolved INTEGER);
CREATE TABLE IF NOT EXISTS review_queue(
  id INTEGER PRIMARY KEY AUTOINCREMENT, doc_uid TEXT, page INTEGER, reason TEXT, detail TEXT, ts TEXT);
CREATE TABLE IF NOT EXISTS pii_vault(doc_uid TEXT, kind TEXT, value_hash TEXT);
CREATE TABLE IF NOT EXISTS ingest_log(
  id INTEGER PRIMARY KEY AUTOINCREMENT, run_id TEXT, doc_uid TEXT, filename TEXT, stage TEXT,
  status TEXT, note TEXT, ts TEXT);
CREATE VIRTUAL TABLE IF NOT EXISTS chunks_fts USING fts5(chunk_id UNINDEXED, text);
"""


def now() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


class Store:
    def __init__(self, cfg: Config, reset: bool = False):
        self.cfg = cfg
        if reset and cfg.data_dir.exists():
            for p in (cfg.db_path, cfg.graph_path):
                if p.exists():
                    p.unlink()
            for d in (cfg.qdrant_dir, cfg.originals_dir):
                if d.exists():
                    shutil.rmtree(d)
        cfg.data_dir.mkdir(parents=True, exist_ok=True)
        cfg.originals_dir.mkdir(parents=True, exist_ok=True)
        self.db = sqlite3.connect(str(cfg.db_path))
        self.db.row_factory = sqlite3.Row
        self.db.executescript(SCHEMA)
        have = {r["name"] for r in self.db.execute("PRAGMA table_info(chunks)")}
        for col, ddl in (("value_kind", "TEXT DEFAULT 'number'"), ("conditions", "TEXT")):      # databases made before the rule model had them
            if col not in have:
                self.db.execute(f"ALTER TABLE chunks ADD COLUMN {col} {ddl}")
        self._qdrant = None
        self._embedder = None

    # ------------------------------------------------------------------ basics
    def close(self):
        self.db.commit()
        self.db.close()
        if self._qdrant is not None:
            self._qdrant.close()
            self._qdrant = None

    def commit(self):
        self.db.commit()

    def uid_for_sha(self, sha: str) -> Optional[str]:
        r = self.db.execute("SELECT doc_uid FROM aliases WHERE sha256=? LIMIT 1", (sha,)).fetchone()
        return r["doc_uid"] if r else None

    def add_alias(self, sha: str, filename: str, uid: str, role: str):
        self.db.execute("INSERT OR IGNORE INTO aliases VALUES (?,?,?,?)", (sha, filename, uid, role))

    def find_by_content_hash(self, h: str) -> Optional[str]:
        r = self.db.execute(
            "SELECT doc_uid FROM documents WHERE content_hash=? AND near_dup_of IS NULL LIMIT 1", (h,)).fetchone()
        return r["doc_uid"] if r else None

    def add_document(self, row: dict):
        cols = ",".join(row)
        self.db.execute(f"INSERT OR REPLACE INTO documents({cols}) VALUES ({','.join('?' * len(row))})",
                        list(row.values()))

    def add_chunks(self, rows: list):
        for r in rows:
            cols = ",".join(r)
            self.db.execute(f"INSERT OR REPLACE INTO chunks({cols}) VALUES ({','.join('?' * len(r))})",
                            list(r.values()))
            self.db.execute("DELETE FROM chunks_fts WHERE chunk_id=?", (r["chunk_id"],))
            self.db.execute("INSERT INTO chunks_fts(chunk_id, text) VALUES (?,?)", (r["chunk_id"], r["text"]))

    def add_raw_links(self, rows: list):
        for r in rows:
            cols = ",".join(r)
            self.db.execute(f"INSERT INTO raw_links({cols}) VALUES ({','.join('?' * len(r))})", list(r.values()))

    def add_review(self, uid: Optional[str], page: Optional[int], reason: str, detail: str = ""):
        self.db.execute("INSERT INTO review_queue(doc_uid,page,reason,detail,ts) VALUES (?,?,?,?,?)",
                        (uid, page, reason, detail, now()))

    def add_pii(self, uid: str, entries: list):
        for kind, h in entries:
            self.db.execute("INSERT INTO pii_vault VALUES (?,?,?)", (uid, kind, h))

    def log(self, run_id: str, uid: Optional[str], filename: str, stage: str, status: str, note: str = ""):
        self.db.execute("INSERT INTO ingest_log(run_id,doc_uid,filename,stage,status,note,ts) VALUES (?,?,?,?,?,?,?)",
                        (run_id, uid, filename, stage, status, note, now()))

    # ------------------------------------------------------------------ vectors
    def _client(self):
        if self._qdrant is None:
            from qdrant_client import QdrantClient
            from qdrant_client.models import Distance, VectorParams
            self.cfg.qdrant_dir.mkdir(parents=True, exist_ok=True)
            self._qdrant = QdrantClient(path=str(self.cfg.qdrant_dir))
            if not self._qdrant.collection_exists("chunks"):
                self._qdrant.create_collection(
                    "chunks", vectors_config=VectorParams(size=self.cfg.embed_dim, distance=Distance.COSINE))
        return self._qdrant

    def _embed(self, texts: list):
        if self._embedder is None:
            from fastembed import TextEmbedding
            self._embedder = TextEmbedding(self.cfg.embed_model)
        return [v.tolist() for v in self._embedder.embed(texts, batch_size=64)]

    @staticmethod
    def point_id(chunk_id: str) -> str:
        return str(uuid.uuid5(uuid.NAMESPACE_URL, chunk_id))

    def index_vectors(self, chunk_ids: list, batch: int = 128) -> int:
        from qdrant_client.models import PointStruct
        client = self._client()
        n = 0
        for i in range(0, len(chunk_ids), batch):
            ids = chunk_ids[i:i + batch]
            q = ",".join("?" * len(ids))
            rows = self.db.execute(
                f"SELECT c.*, d.doc_id, d.title, d.doc_type, d.authority, d.status, d.effective_date, "
                f"d.expiry_date FROM chunks c JOIN documents d ON c.doc_uid=d.doc_uid "
                f"WHERE c.chunk_id IN ({q})", ids).fetchall()
            vecs = self._embed([r["text"] for r in rows])
            pts = []
            for r, v in zip(rows, vecs):
                payload = {k: r[k] for k in ("chunk_id", "doc_uid", "doc_id", "title", "doc_type", "kind",
                                              "clause_no", "rule_key", "region", "authority", "status",
                                              "effective_date", "expiry_date", "page")}
                pts.append(PointStruct(id=self.point_id(r["chunk_id"]), vector=v, payload=payload))
            client.upsert("chunks", points=pts)
            n += len(pts)
        return n

    def load_embedder(self) -> float:
        """Load the embedding model now and return the load time in seconds."""
        import time
        t = time.perf_counter()
        self._embed(["warm-up"])
        return time.perf_counter() - t

    def vector_count(self) -> int:
        return self._client().count("chunks", exact=True).count

    # ------------------------------------------------------------------ graph
    def write_graph(self):
        import networkx as nx
        g = nx.DiGraph()
        for r in self.db.execute("SELECT doc_uid, doc_id, title, doc_type, effective_date, authority, status "
                                 "FROM documents WHERE near_dup_of IS NULL"):
            g.add_node(r["doc_uid"], doc_id=r["doc_id"], title=r["title"], doc_type=r["doc_type"],
                       effective_date=r["effective_date"], authority=r["authority"], status=r["status"])
        for r in self.db.execute("SELECT * FROM links WHERE resolved=1"):
            if r["from_uid"] in g and r["to_uid"] in g:
                g.add_edge(r["from_uid"], r["to_uid"], type=r["type"], explicit=bool(r["explicit"]),
                           confidence=r["confidence"], clauses=r["clauses"])
        data = nx.node_link_data(g, edges="edges")
        self.cfg.graph_path.write_text(json.dumps(data, indent=1), encoding="utf-8")
        return g
