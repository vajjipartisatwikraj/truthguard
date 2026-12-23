"""Retriever: rule-level routing with version expansion on top of hybrid chunk search.

Pipeline (all steps optional, controlled by RetrieverConfig so each can be measured on its own):
  1. analyze_query   strip date expressions from the search text (they are filters, not search terms)
  2. chunk search    vector + BM25 over chunks, fused with weighted Reciprocal Rank Fusion
  3. rule routing    field-aware BM25 and vector search over rule cards, fused, optional cross-encoder
  4. expansion       every clause of the matched rules (all versions and sources) is returned first
"""
from __future__ import annotations

import time

import sqlite3
from collections import defaultdict
from dataclasses import dataclass
from typing import Optional

from ..config import Config
from .query import analyze_query, fts_match


@dataclass
class RetrieverConfig:
    clean_query: bool = False
    chunk_mode: str = "hybrid"            # hybrid | bm25 | vector | hybrid_fields
    field_weights: tuple = (2.0, 2.0, 1.0, 1.0)   # chunk BM25: topic, subject, region, text
    route: bool = False
    rules_k: int = 3
    w_bm25: float = 1.0                    # rule routing: weight of keyword ranking
    w_vec: float = 1.0                     # rule routing: weight of vector ranking
    rule_weights: tuple = (1.0, 1.0, 0.5)  # rule-card BM25: topic, subject, region
    rerank: bool = False                   # cross-encoder over the routed rule cards
    depth: int = 30
    rule_depth: int = 10


def rrf(lists: list, weights: Optional[list] = None, k: int = 60) -> list:
    weights = weights or [1.0] * len(lists)
    score = defaultdict(float)
    for lst, w in zip(lists, weights):
        for rank, key in enumerate(lst, 1):
            score[key] += w / (k + rank)
    return [key for key, _ in sorted(score.items(), key=lambda x: -x[1])]


class Retriever:
    def __init__(self, cfg: Optional[Config] = None):
        from fastembed import TextEmbedding
        from qdrant_client import QdrantClient
        self.cfg = cfg or Config()
        self.db = sqlite3.connect(str(self.cfg.db_path))
        self.db.row_factory = sqlite3.Row
        self.qc = QdrantClient(path=str(self.cfg.qdrant_dir))
        self.model = TextEmbedding(self.cfg.embed_model)
        self.model.embed(["warm-up"])
        self.info = {r["chunk_id"]: (r["doc_uid"], r["clause_no"], r["chunk_id"], r["rule_key"])
                     for r in self.db.execute("SELECT chunk_id, doc_uid, clause_no, rule_key FROM chunks")}
        self.rule_chunks: dict = defaultdict(list)
        for cid, (uid, no, _, rk) in self.info.items():
            if rk and no:
                self.rule_chunks[rk].append((uid, no, cid))
        self.cards = {r["rule_key"]: r["card"] for r in self.db.execute("SELECT rule_key, card FROM rules")}
        try:                                   # the first words of the clause, for rules whose wording has no fixed shape
            self.gloss = {r["rule_key"]: r["gloss"] for r in self.db.execute("SELECT rule_key, gloss FROM rules") if r["gloss"]}
        except sqlite3.OperationalError:
            self.gloss = {}
        self._ce = None

    def card_for_search(self, key: str) -> str:
        return self.cards.get(key, key) + (f". {self.gloss[key]}" if self.gloss.get(key) else "")

    def close(self):
        self.qc.close()
        self.db.close()

    def embed(self, texts: list) -> list:
        return [v.tolist() for v in self.model.query_embed(texts)]

    @staticmethod
    def _dedupe(rows: list) -> list:
        """Collapse a clause and its table-row twin into one result keyed (doc_uid, clause_no)."""
        out, seen = [], set()
        for uid, no, cid in rows:
            key = (uid, no) if no else (uid, cid)
            if key not in seen:
                seen.add(key)
                out.append(key)
        return out

    # ------------------------------------------------------------------ chunk level
    def _chunk_vector(self, vec, depth):
        pts = self.qc.query_points("chunks", query=vec, limit=depth, with_payload=["chunk_id"]).points
        return self._dedupe([self.info[p.payload["chunk_id"]][:3] for p in pts])

    def _chunk_bm25(self, text, depth, fields: bool, fw):
        try:
            if fields:
                rows = self.db.execute(
                    "SELECT chunk_id FROM chunks_fts2 WHERE chunks_fts2 MATCH ? "
                    "ORDER BY bm25(chunks_fts2, 0, ?, ?, ?, ?) LIMIT ?", (fts_match(text), *fw, depth)).fetchall()
            else:
                rows = self.db.execute("SELECT chunk_id FROM chunks_fts WHERE chunks_fts MATCH ? "
                                       "ORDER BY bm25(chunks_fts) LIMIT ?", (fts_match(text), depth)).fetchall()
        except sqlite3.OperationalError:
            return []
        return self._dedupe([self.info[r["chunk_id"]][:3] for r in rows])

    # ------------------------------------------------------------------ rule level
    def _route(self, text, vec, rc: RetrieverConfig) -> list:
        lists, weights = [], []
        self._last_rankings, self._last_ms = {}, {}
        if rc.w_bm25 > 0:
            t0 = time.perf_counter()
            try:
                rows = self.db.execute(
                    "SELECT rule_key FROM rules_fts WHERE rules_fts MATCH ? ORDER BY bm25(rules_fts, 0, ?, ?, ?) LIMIT ?",
                    (fts_match(text), *rc.rule_weights, rc.rule_depth)).fetchall()
                lists.append([r["rule_key"] for r in rows])
                self._last_rankings["bm25"] = list(lists[-1])
                weights.append(rc.w_bm25)
            except sqlite3.OperationalError:
                pass
            self._last_ms["bm25"] = (time.perf_counter() - t0) * 1000
        if rc.w_vec > 0:
            t0 = time.perf_counter()
            pts = self.qc.query_points("rules", query=vec, limit=rc.rule_depth, with_payload=["rule_key"]).points
            lists.append([p.payload["rule_key"] for p in pts])
            self._last_rankings["vector"] = list(lists[-1])
            weights.append(rc.w_vec)
            self._last_ms["vector"] = (time.perf_counter() - t0) * 1000
        t0 = time.perf_counter()
        fused = rrf(lists, weights)[:rc.rule_depth]
        self._last_rankings["fused"] = list(fused)
        self._last_scores = {}
        if rc.rerank and fused:
            scores = list(self._cross_encoder().rerank(text, [self.card_for_search(k) for k in fused]))
            self._last_scores = dict(zip(fused, [float(s) for s in scores]))
            fused = [k for _, k in sorted(zip(scores, fused), key=lambda x: -x[0])]
            self._last_rankings["ce"] = list(fused)
        self._last_ms["merge"] = (time.perf_counter() - t0) * 1000
        return fused

    def fetch(self, key) -> dict:
        """Return the stored clause or paragraph behind a search result key, with its document metadata."""
        uid, second = key[0], key[1]
        if second and ":" in str(second):          # paragraph results are keyed by chunk id
            row = self.db.execute("SELECT * FROM chunks WHERE chunk_id=?", (second,)).fetchone()
        else:
            row = self.db.execute("SELECT * FROM chunks WHERE doc_uid=? AND clause_no=? "
                                  "ORDER BY (kind='clause') DESC LIMIT 1", (uid, second)).fetchone()
        d = self.db.execute("SELECT doc_id, title, doc_type, authority, status, effective_date FROM documents WHERE doc_uid=?", (uid,)).fetchone()
        return dict(chunk_id=row["chunk_id"], doc_uid=uid, clause_no=row["clause_no"], text=row["text"], rule_key=row["rule_key"],
                    doc_id=d["doc_id"], title=d["title"], doc_type=d["doc_type"], authority=d["authority"],
                    status=d["status"], effective_date=d["effective_date"])

    def _cross_encoder(self):
        if self._ce is None:
            from fastembed.rerank.cross_encoder import TextCrossEncoder
            self._ce = TextCrossEncoder(model_name="Xenova/ms-marco-MiniLM-L-6-v2")
        return self._ce

    # ------------------------------------------------------------------ public
    def search(self, question: str, rc: RetrieverConfig, vec=None, text_vec=None, info: Optional[dict] = None) -> list:
        """Return ranked (doc_uid, clause_no) result keys, best first.

        If `info` is given it receives info['rules'] = [(rule_key, cross-encoder score or None), ...] for the routed rules.
        """
        a = analyze_query(question)
        text = a["text"] if rc.clean_query else question
        qvec = text_vec if (rc.clean_query and text_vec is not None) else vec
        if qvec is None:
            qvec = self.embed([text])[0]
        mode = rc.chunk_mode
        lists = []
        if mode in ("hybrid", "hybrid_fields", "vector"):
            lists.append(self._chunk_vector(qvec, rc.depth))
        if mode in ("hybrid", "hybrid_fields", "bm25"):
            lists.append(self._chunk_bm25(text, rc.depth, mode == "hybrid_fields", rc.field_weights))
        chunk_rank = rrf(lists) if len(lists) > 1 else (lists[0] if lists else [])
        if not rc.route:
            return chunk_rank
        pos = {k: i for i, k in enumerate(chunk_rank)}
        out, seen = [], set()
        routed = self._route(text, qvec, rc)[:rc.rules_k]
        if info is not None:
            info["rules"] = [(rk, self._last_scores.get(rk)) for rk in routed]
            info["rankings"] = dict(self._last_rankings)      # independent rankers, used by the Critic
            info["timings_ms"] = {k: round(v, 1) for k, v in self._last_ms.items()}
        for rk in routed:
            members = sorted(self._dedupe(self.rule_chunks.get(rk, [])), key=lambda k: pos.get(k, len(pos)))
            for key in members:
                if key not in seen:
                    seen.add(key)
                    out.append(key)
        for key in chunk_rank:
            if key not in seen:
                seen.add(key)
                out.append(key)
        return out
