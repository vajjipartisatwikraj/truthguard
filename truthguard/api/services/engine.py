"""The answering engine behind the API.

Why one thread: the engine holds SQLite connections (not thread-safe) and a local Qdrant client (one per folder).
Every engine call therefore runs on a single dedicated worker thread, in order. Request handlers `await` the result.
Ingestion also runs there; it closes the engine first (to free the vector store), ingests, and boots the engine again.
"""
from __future__ import annotations

import asyncio
import logging
import time
from concurrent.futures import Future, ThreadPoolExecutor
from pathlib import Path
from typing import Callable, Optional

from ...audit import AuditLog
from ...answering.chain import TruthGuard
from ...config import REFERENCE_DATE
from ...ingestion.delete import delete_document
from ...ingestion.pipeline import ingest_paths
from ...resolver import Resolver
from ...answering.workflow import AnswerWorkflow
from ...nli import get_nli
from ...retrieval.relevance import RelevanceGate
from ...retrieval.search import Retriever
from ..core.errors import ApiError
from ..core.settings import Settings
from .tracing import NullTracer, step

log = logging.getLogger("truthguard.engine")
ANSWERED = ("CONSISTENT", "CONFLICT_RESOLVED")


class EngineService:
    def __init__(self, settings: Settings, trust, tracer=None):
        self.settings, self.trust, self.tracer = settings, trust, tracer or NullTracer()
        self.pool = ThreadPoolExecutor(max_workers=1, thread_name_prefix="tg-engine")
        self.audit = AuditLog(settings.passports_path)
        self.generation = 0                      # bumps whenever documents or trust rules change
        self.ready, self.error = False, None
        self._R = self._tg = self._wf = self._nli = self._gate = None
        self._register_cache: tuple = (-1, [])

    # ------------------------------------------------------------------ plumbing
    async def call(self, fn: Callable, *args):
        return await asyncio.get_running_loop().run_in_executor(self.pool, fn, *args)

    def submit(self, fn: Callable, *args) -> Future:
        return self.pool.submit(fn, *args)

    def warm_up(self) -> Future:
        return self.submit(self._ensure)

    def shutdown(self) -> None:
        try:
            self.pool.submit(self._close).result(timeout=20)
        except Exception:
            pass
        self.pool.shutdown(wait=False)

    # ------------------------------------------------------------------ engine thread only
    def _close(self) -> None:
        if self._R is not None:
            self._R.close()
        if self._tg is not None:
            self._tg.resolver.close()
        self._R = self._tg = self._wf = None
        self.ready = False

    def _boot(self) -> None:
        cfg = self.settings.engine
        try:
            self._R = Retriever(cfg)
            self._tg = TruthGuard(cfg, self._R, self.audit, llm_label="none (fixed template answers)")
            self._gate = RelevanceGate.from_file(self._R, cfg.reports_dir / "relevance_calibration.json")
            self._nli = get_nli(cfg.nli_model)
            self._apply_trust()
            self.ready, self.error = True, None
        except Exception as e:          # missing data, corrupt store
            log.exception("engine failed to start")
            self.ready, self.error = False, f"{type(e).__name__}"
            self._R = self._tg = self._wf = None

    def _ensure(self) -> None:
        if self._tg is None:
            self._boot()
        if self._tg is None:
            raise ApiError(503, "engine_unavailable", "The knowledge base is not loaded. Run the ingestion first.")

    def _apply_trust(self) -> None:
        """Rebuild the Resolver and Critic from the current trust rules (cheap: no models are reloaded)."""
        t = self.trust.get()
        c = t["config"]
        old = self._tg.resolver
        self._tg.resolver = Resolver(self.settings.engine, c["policy"], authority_by_type=c["authority"], link_types=tuple(c["link_types"]))
        old.close()
        self._tg.min_score = c.get("min_score")
        self._tg.trust_version = t["version"]
        self._tg.gate = self._gate if c.get("relevance_gate", True) else None
        th = float(c.get("nli_threshold", 0.8))
        self._wf = AnswerWorkflow(self._tg, self._nli, self.settings.engine, writer=c.get("synthesizer", "rules"), critic_on=bool(c.get("critic_enabled", True)),
                                  max_revisions=int(c.get("max_revisions", 2)), entail=th, contradict=th)
        self.generation += 1

    def apply_trust(self) -> None:
        self._ensure()
        self._apply_trust()

    # ---- asking
    def ask(self, text: str, region: Optional[str] = None, subject: Optional[str] = None, facts: Optional[str] = None) -> dict:
        self._ensure()
        q = text
        if facts:
            q = f"{q.rstrip()} {facts.strip()}"
        if subject:
            q = f"{q.rstrip(' ?.')} for {subject}?"
        if region:
            q = f"{q.rstrip(' ?.')} in {region}?"
        out = self._wf.run(q, subject)
        res, ans, prep, review = out["resolution"], out["answer"], out["prep"], out["review"]
        result = dict(
            text=q, asked=text, region=prep["region"], as_of=str(prep["as_of"]), status=res["status"], final_value=res["final_value"],
            answer=ans["text"], rule_applied=res["rule_applied"], reason=res["reason"], resolution_steps=res["steps"],
            matched_rule=self._R.cards.get(res.get("top_rule") or (prep["rules"][0][0] if prep["rules"] else "")), relevance=prep.get("relevance"),
            sources=self._sources(res, out["labels"]), clarification=out["clarification"], outcome=out["outcome"], writer=ans["writer"],
            claims=ans["claims"], rounds=out["rounds"],
            contradictions=[dict(a=c["a"], b=c["b"], contradiction=c["contradiction"], explained=c["explained"], how=c["how"]) for c in (review or {}).get("contradictions", [])],
            checks=dict(nli_model=self._nli.name, nli_pairs=(review or {}).get("nli_pairs"), critic_seconds=(review or {}).get("seconds")),
            error=out["error"], understanding=out.get("understanding"), parts=out.get("parts"), calculation=out.get("calculation"), llm_calls=out.get("llm_calls"), passport_hash=out["passport_hash"], trust_version=self._tg.trust_version,
            timings_ms=dict(retrieval=prep["retrieval_ms"], resolve=prep["resolve_ms"], critic=round(((review or {}).get("seconds") or 0) * 1000, 1)))
        result["_trace"] = out["trace"]
        return result
    @staticmethod
    def _sources(res: dict, labels: dict) -> list:
        by_chunk = {v["chunk_id"]: k for k, v in labels.items()}
        out = []
        for used, items in ((True, res["winners"]), (False, res["others"])):
            for c in items:
                out.append(dict(_source_brief(c), used=used, label=by_chunk.get(c["chunk_id"])))
        return out

    # ---- the conflict register (one row per rule, as of the reference date)
    def register(self) -> list:
        self._ensure()
        if self._register_cache[0] == self.generation:
            return self._register_cache[1]
        rv = self._tg.resolver
        rows = []
        for rk, r in rv.rules.items():
            clauses = rv._clauses(rk)
            res = rv.resolve("", [(rk, None)], REFERENCE_DATE, r["region"])
            values = sorted({c["value_text"] for c in clauses if c["value_text"] is not None})
            rows.append(dict(rule_key=rk, topic=r["topic"], subject=r["subject"], region=r["region"], n_docs=len({c["doc_uid"] for c in clauses}),
                             n_values=len(values), values=values, status=res["status"], decided_by=res["rule_applied"],
                             final_value=res["final_value"], reason=res["reason"]))
        rows.sort(key=lambda x: (x["status"] != "UNRESOLVED", -x["n_values"], x["rule_key"]))
        self._register_cache = (self.generation, rows)
        return rows

    def rule_detail(self, rule_key: str) -> Optional[dict]:
        self._ensure()
        rv = self._tg.resolver
        r = rv.rules.get(rule_key)
        if not r:
            return None
        res = rv.resolve("", [(rule_key, None)], REFERENCE_DATE, r["region"])
        winners = {w["chunk_id"] for w in res["winners"]}
        why = {o["chunk_id"]: o["why"] for o in res["others"]}
        clauses = [_source_brief(rv._brief(c)) for c in sorted(rv._clauses(rule_key), key=lambda c: (c["eff"] is None, c["eff"]))]
        return dict(rule_key=rule_key, topic=r["topic"], subject=r["subject"], region=r["region"], as_of=str(REFERENCE_DATE),
                    status=res["status"], final_value=res["final_value"], rule_applied=res["rule_applied"], reason=res["reason"],
                    resolution_steps=res["steps"],
                    versions=[dict(c, applies=c["chunk_id"] in winners, why="applies" if c["chunk_id"] in winners else why.get(c["chunk_id"], ""))
                              for c in clauses])

    # ---- ingestion
    def ingest(self, folder: Path, ref: str, title: str, sha256: str) -> dict:
        """Runs on the engine thread. Returns a summary; raises on failure (the caller records it)."""
        events, last, t_start = [], time.perf_counter(), time.perf_counter()

        def emit(stage: str, detail: dict) -> None:
            nonlocal last
            now = time.perf_counter()
            events.append(step(stage, _INGEST_TITLES.get(stage, stage), dict(detail), ms=(now - last) * 1000))
            last = now
        status = "ok"
        try:
            self._close()
            summary = ingest_paths([folder], self.settings.engine, reset=False, embed=True, log=lambda *_: None, emit=emit)
            if summary.get("error"):
                status = "fail"
        except Exception as e:
            status = "fail"
            events.append(step("error", "Ingestion stopped", dict(error=type(e).__name__), status="fail"))
            log.exception("ingestion failed")
            raise
        finally:
            self._boot()
            self.tracer.record("ingest", ref, title, events + [step("reload", "Engine reloads the index", dict(
                documents_visible=len(self._tg.resolver.rules) if self._tg else None), ms=(time.perf_counter() - last) * 1000)],
                status=status, summary=dict(total_seconds=round(time.perf_counter() - t_start, 1)))
        return dict(summary, doc_uid=self._doc_uid(sha256))

    def delete_document(self, uid: str, by: str = "admin") -> Optional[dict]:
        """Runs on the engine thread: closes the engine, removes the document and everything made from it, loads the index again."""
        out, status, t_reload = None, "ok", 0.0
        try:
            self._close()
            out = delete_document(self.settings.engine, uid)
            return out
        except Exception as e:
            status = "fail"
            log.exception("deletion failed")
            out = dict(error=type(e).__name__)
            raise
        finally:
            t = time.perf_counter()
            self._boot()
            t_reload = (time.perf_counter() - t) * 1000
            if out is not None:                      # nothing is recorded for a document that did not exist
                self.tracer.record("delete", f"del-{uid}-{time.time():.0f}", f"Delete {out.get('doc_id') or uid}",
                                   _delete_steps(out, by, t_reload), status=status,
                                   summary=None if out.get("error") else dict(document=out.get("doc_id"), rules_removed=out.get("rules_removed"), rules_left=out.get("rules_left")))

    def _doc_uid(self, sha256: str) -> Optional[str]:
        row = self._tg.resolver.db.execute("SELECT doc_uid FROM aliases WHERE sha256=? LIMIT 1", (sha256,)).fetchone() if self._tg else None
        return row["doc_uid"] if row else None


def _delete_steps(out: dict, by: str, reload_ms: float) -> list:
    """The deletion as Dev Mode steps, from what `ingestion.delete.delete_document` reports."""
    if out.get("error"):
        return [step("request", "Delete requested", dict(by=by)), step("error", "Deletion stopped", out, status="fail"),
                step("reload", "Engine reloads the index", ms=reload_ms)]
    ms = out.get("ms") or {}
    gone = {k: out.get(k, 0) for k in ("chunks", "links", "raw_links", "review_items", "private_data_entries", "ingest_log", "file_hashes", "documents")}
    return [
        step("request", "Delete requested", dict(by=by, document=out.get("doc_id"), title=out.get("title"), copies=out.get("n_documents")), ms=ms.get("find")),
        step("remove_vectors", "Remove from the meaning search", dict(vectors=out.get("vectors")), ms=ms.get("vectors")),
        step("remove_records", "Remove clauses, links and records", gone, ms=ms.get("records")),
        step("remove_files", "Remove the stored files", dict(files=out.get("files")), ms=ms.get("files")),
        step("rebuild", "Rebuild the rule index and graph", dict(rules_removed=out.get("rules_removed"), rules_left=out.get("rules_left"), index=out.get("index")), ms=ms.get("rebuild")),
        step("reload", "Engine reloads the index", ms=reload_ms),
    ]


_INGEST_TITLES = {
    "file": "Pick up the file", "intake": "Check for exact duplicates", "parse": "Read the text (OCR if scanned)",
    "chunk": "Split into clauses", "metadata": "Extract type, dates and status", "mask": "Mask personal data",
    "dedup": "Check for near duplicates", "store": "Save the document and clauses", "links": "Resolve links between documents",
    "index": "Build the search and rule indexes"}


def _source_brief(c: dict) -> dict:
    return dict(chunk_id=c["chunk_id"], doc_uid=c["doc_uid"], doc_id=c["doc_id"], title=c["title"], doc_type=c["doc_type"], clause_no=c["clause_no"],
                text=c["text"], value=c["value"], authority=c["authority"], effective_date=c["effective_date"], expiry_date=c["expiry_date"],
                doc_status=c["status"], why=c.get("why", ""), exception=c.get("exception"))
