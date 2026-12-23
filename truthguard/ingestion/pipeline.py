"""Ingestion orchestrator: intake -> parse -> chunk -> metadata -> mask -> store -> links -> vectors.

Also records performance metrics (per-document and per-stage timings, OCR and Gemma statistics,
memory, environment) to data/reports/run_metrics.json.
"""
from __future__ import annotations

import hashlib
import json
import platform
import re
import shutil
import time
import uuid
from datetime import date, datetime, timezone
from pathlib import Path
from typing import Optional

from ..config import Config
from .chunk import chunk_document
from .canonical import canonicalize
from .classify import refine
from .extract_llm import enrich_rules
from ..retrieval.rules_index import build_rule_index
from .links import extract_raw_links, resolve_links
from .mask import find_names, mask_text, salted_hash
from .metadata import extract_metadata, flat
from .parse import get_gemma, get_reader, parse_file
from .structure import parse_marker, prepare_blocks
from .store import Store, now

SUPPORTED = {".pdf", ".docx", ".txt"}
PACKAGES = ["rapidocr", "onnxruntime", "fastembed", "qdrant-client", "pdfplumber", "pypdfium2",
            "python-docx", "networkx", "numpy", "pillow", "psutil", "rapidfuzz"]


def sha256_file(path: Path) -> str:
    h = hashlib.sha256()
    with open(path, "rb") as fh:
        for chunk in iter(lambda: fh.read(1 << 16), b""):
            h.update(chunk)
    return h.hexdigest()


def collect_files(paths: list, limit: Optional[int] = None) -> list:
    files: list = []
    for p in map(Path, paths):
        if p.is_dir():
            files += [f for f in p.rglob("*") if f.is_file() and f.suffix.lower() in SUPPORTED]
        elif p.is_file() and p.suffix.lower() in SUPPORTED:
            files.append(p)
    files = sorted(set(files), key=lambda f: f.name)
    return files[:limit] if limit else files


def _block_text(b) -> str:
    return " | ".join(" | ".join(r) for r in b.rows) if b.kind == "table" and b.rows else b.text


def _norm(s: str) -> str:
    return re.sub(r"\s+", " ", s.strip().lower())


def chunk_row(ch) -> dict:
    r = ch.rule
    return dict(
        chunk_id=ch.chunk_id, doc_uid=ch.doc_uid, kind=ch.kind, clause_no=ch.clause_no, section=ch.section,
        page=ch.page, ord=ch.order, text=ch.text,
        rule_key=r.rule_key if r else None, topic=r.topic if r else None, subject=r.subject if r else None,
        region=r.region if r else None, value_text=r.value_text if r else None,
        value_num=r.value_num if r else None, unit=r.unit if r else None,
        exception=json.dumps(r.exception) if r and r.exception else None,
        withdrawn=int(r.withdrawn) if r else 0, flags=json.dumps(ch.flags),
        value_kind=r.value_kind if r else "number", conditions=json.dumps(r.conditions) if r and r.conditions else None)


def environment_info() -> dict:
    import importlib.metadata as md
    import os
    info = dict(python=platform.python_version(), platform=platform.platform(),
                processor=platform.processor(), cpu_count=os.cpu_count(), packages={})
    try:
        import psutil
        info["ram_total_gb"] = round(psutil.virtual_memory().total / 1e9, 1)
    except Exception:
        pass
    for p in PACKAGES:
        try:
            info["packages"][p] = md.version(p)
        except Exception:
            pass
    return info


def _noop(stage: str, detail: dict) -> None:
    pass


def ingest_one(store: Store, path: Path, cfg: Config, reader, gemma, run_id: str, new_chunk_ids: list, emit=_noop):
    """Ingest one file. Returns (status, per-document metrics).

    emit(stage, detail) is called after each stage; it is optional and only observes (used by the Dev Mode tracer).
    """
    t0 = time.perf_counter()
    m = dict(filename=path.name, ext=path.suffix.lower().lstrip("."), bytes=path.stat().st_size)
    sha = sha256_file(path)
    uid = store.uid_for_sha(sha)
    emit("intake", dict(filename=path.name, bytes=m["bytes"], sha256=sha[:16], exact_duplicate=bool(uid)))
    if uid:
        store.add_alias(sha, path.name, uid, "exact_duplicate")
        store.log(run_id, uid, path.name, "intake", "skipped", "exact duplicate (same SHA-256)")
        m.update(status="duplicate", total_s=round(time.perf_counter() - t0, 4))
        return "duplicate", m
    uid = "D-" + sha[:12]
    shutil.copyfile(path, cfg.originals_dir / f"{sha}{path.suffix.lower()}")
    store.add_alias(sha, path.name, uid, "primary")

    t1 = time.perf_counter()
    parsed = parse_file(path, cfg, reader, gemma)
    t2 = time.perf_counter()
    emit("parse", dict(method=parsed.method, pages=parsed.n_pages, confidence=round(parsed.conf, 3),
                       seconds=round(t2 - t1, 2), ocr_notes=len(parsed.notes), low_confidence_pages=list(parsed.low_conf_pages)))
    for page, event, detail in parsed.notes:
        store.log(run_id, uid, path.name, "ocr", event, f"page {page}: {detail}"[:300])
    title, header, chunks = chunk_document(uid, parsed)
    llm_stats = enrich_rules(chunks, title, cfg, emit=emit)                 # clauses worded in the document's own way
    try:                                                                     # the same policy under the library's names
        canon = canonicalize(chunks, store.db, cfg, store._embed, emit=emit)
    except Exception as e:                                                   # never lose a document over this step
        canon = dict(note=f"rule names were not matched ({type(e).__name__})", failed=True)
    non_clause_paras = [b.text for b in prepare_blocks(parsed.blocks)
                        if b.kind == "para" and not parse_marker(b.text.strip())]
    meta = extract_metadata(title, header, non_clause_paras, path.name, cfg)
    try:
        cls = refine(meta, title, header, non_clause_paras, cfg)            # type and authority as the document states them in words
    except Exception as e:
        cls = dict(used=False, changed=None, note=f"not read ({type(e).__name__})")
    t3 = time.perf_counter()
    kinds: dict = {}
    for c in chunks:
        kinds[c.kind] = kinds.get(c.kind, 0) + 1
    emit("chunk", dict(chunks=len(chunks), by_kind=kinds, title=title[:120]))
    emit("metadata", {k: str(v) for k, v in flat(meta).items() if v is not None})

    # privacy masking (after extraction of facts, before anything is stored or embedded)
    all_texts = [_block_text(b) for b in parsed.blocks]
    names = find_names(all_texts)
    vault = []
    for ch in chunks:
        ch.text, found = mask_text(ch.text, names)
        vault += [(k, salted_hash(v, cfg.pii_salt)) for k, v in found]
    text_masked, found_doc = mask_text("\n".join(all_texts), names)
    title_masked, _ = mask_text(title, names)
    vault += [(k, salted_hash(v, cfg.pii_salt)) for k, v in found_doc]
    t4 = time.perf_counter()
    emit("mask", dict(names_found=len(names), pii_entries=len(vault)))

    content_hash = hashlib.sha256(
        ("\n".join(_norm(c.text) for c in chunks if c.kind != "table_row") + _norm(title_masked)).encode()
    ).hexdigest()
    dup_of = store.find_by_content_hash(content_hash) if chunks else None

    flat_meta = flat(meta)
    row = dict(
        doc_uid=uid, sha256=sha, filename=path.name, fmt=path.suffix.lower().lstrip("."),
        doc_id=flat_meta["doc_id"], doc_id_src=meta["doc_id"]["source"], title=title_masked,
        doc_type=flat_meta["doc_type"], authority=flat_meta["authority"], status=flat_meta["status"],
        version=flat_meta["version"], issue_date=flat_meta["issue_date"],
        effective_date=flat_meta["effective_date"], expiry_date=flat_meta["expiry_date"],
        meta_json=json.dumps(meta, default=lambda o: o.isoformat() if isinstance(o, date) else str(o)),
        parse_method=parsed.method, parse_conf=parsed.conf, n_pages=parsed.n_pages,
        content_hash=content_hash, near_dup_of=dup_of, has_header=int(bool(header)),
        injection_flag=int(any("possible_prompt_injection" in c.flags for c in chunks)),
        text_masked=text_masked, ingested_at=now())
    store.add_document(row)
    m.update(parse_method=parsed.method, pages=parsed.n_pages, parse_conf=round(parsed.conf, 4),
             parse_s=round(t2 - t1, 4), chunk_meta_s=round(t3 - t2, 4), mask_s=round(t4 - t3, 4),
             ocr=parsed.stats, chunks=len(chunks), llm_extraction=llm_stats, canonical=canon, classification=cls)

    emit("dedup", dict(near_duplicate_of=dup_of))
    if dup_of:
        store.add_alias(sha, path.name, dup_of, "format_variant")
        store.log(run_id, uid, path.name, "dedup", "near_duplicate", f"same content as {dup_of}")
        m.update(status="near_duplicate", total_s=round(time.perf_counter() - t0, 4))
        return "near_duplicate", m

    store.add_chunks([chunk_row(c) for c in chunks])
    store.add_raw_links(extract_raw_links(uid, chunks))
    store.add_pii(uid, vault)
    new_chunk_ids += [c.chunk_id for c in chunks]

    for page, reason, detail in parsed.warnings:
        store.add_review(uid, page, reason, detail[:200])
    for p in parsed.low_conf_pages:
        store.add_review(uid, p, "low_ocr_confidence", f"page confidence {parsed.page_conf[p - 1]:.2f}")
    if not chunks:
        store.add_review(uid, None, "no_content", "no chunks extracted")
    if llm_stats.get("capped"):
        store.add_review(uid, None, "clauses_not_read", f"{llm_stats['capped']} clauses were not sent to the language model (limit {cfg.llm_extract_max} per document)")
    if llm_stats.get("unextracted"):
        store.add_review(uid, None, "clauses_without_rule",
                         f"{llm_stats['unextracted']} clauses state a value but no rule could be read from them"
                         + (f" ({llm_stats['note']})" if llm_stats.get("note") else ""))
    if canon.get("failed"):
        store.add_review(uid, None, "rule_names_unchecked", canon["note"])
    if cls.get("changed"):
        store.add_review(uid, None, "classification_differs", cls["changed"][:200])
    if flat_meta["effective_date"] is None:
        store.add_review(uid, None, "missing_effective_date", "no effective date found anywhere")
    if flat_meta["doc_type"] is None:
        store.add_review(uid, None, "unknown_doc_type", "document type could not be determined")
    if flat_meta["authority"] is None:
        store.add_review(uid, None, "unknown_authority", "authority could not be determined")
    if row["injection_flag"]:
        store.add_review(uid, None, "possible_prompt_injection", "document text contains instructions aimed at an AI")
    store.log(run_id, uid, path.name, "ingest", "ok", f"{len(chunks)} chunks via {parsed.method}")
    emit("store", dict(doc_uid=uid, chunks=len(chunks), review_items=len(parsed.warnings) + len(parsed.low_conf_pages),
                       injection_flag=bool(row["injection_flag"])))
    m.update(status="ingested", total_s=round(time.perf_counter() - t0, 4))
    return "ingested", m


def _dir_size(p: Path) -> int:
    return sum(f.stat().st_size for f in p.rglob("*") if f.is_file()) if p.exists() else 0


def ingest_paths(paths: list, cfg: Optional[Config] = None, reset: bool = False, embed: bool = True,
                 limit: Optional[int] = None, log=print, emit=_noop) -> dict:
    cfg = cfg or Config()
    started = datetime.now(timezone.utc)
    t_start = time.perf_counter()
    store = Store(cfg, reset=reset)
    reader = get_reader(cfg)
    gemma = get_gemma(cfg)
    if not gemma.available:
        log("  note: Gemma fallback is off (set GEMINI_API_KEY to enable it)")
    run_id = uuid.uuid4().hex[:8]
    files = collect_files(paths, limit)
    counts = {"ingested": 0, "duplicate": 0, "near_duplicate": 0, "error": 0}
    new_chunk_ids: list = []
    per_doc: list = []
    t0 = time.perf_counter()
    for i, f in enumerate(files, 1):
        try:
            emit("file", dict(filename=f.name, index=i, total=len(files)))
            status, m = ingest_one(store, f, cfg, reader, gemma, run_id, new_chunk_ids, emit)
            counts[status] += 1
            per_doc.append(m)
        except Exception as e:  # keep going; the failure is recorded for review
            counts["error"] += 1
            per_doc.append(dict(filename=f.name, status="error", error=repr(e)[:200]))
            store.log(run_id, None, f.name, "ingest", "error", repr(e)[:300])
            store.add_review(None, None, "ingest_error", f"{f.name}: {e!r}"[:300])
        if i % 25 == 0:
            store.commit()
            log(f"  parsed {i}/{len(files)} files ({time.time() - t0:.0f}s)")
    store.commit()
    t1 = time.perf_counter()
    link_stats = resolve_links(store)
    t2 = time.perf_counter()
    emit("links", dict(link_stats))
    n_vec, embed_load_s, embed_s = 0, None, 0.0
    if embed and new_chunk_ids:
        log(f"  embedding {len(new_chunk_ids)} chunks with {cfg.embed_model} ...")
        embed_load_s = store.load_embedder()
        te = time.perf_counter()
        n_vec = store.index_vectors(new_chunk_ids)
        embed_s = time.perf_counter() - te
    rule_index = build_rule_index(store, embed=embed) if counts["ingested"] else {}
    t3 = time.perf_counter()
    emit("index", dict(vectors=n_vec, embed_seconds=round(embed_s, 2), rule_index=rule_index))
    graph = store.write_graph()
    t4 = time.perf_counter()
    q = lambda sql, *a: store.db.execute(sql, a).fetchone()[0]  # noqa: E731
    peak_mb = None
    try:
        import psutil
        peak_mb = round(psutil.Process().memory_info().peak_wset / 1e6, 1)
    except Exception:
        pass
    summary = dict(
        run_id=run_id, files=len(files), **counts, chunks=q("SELECT COUNT(*) FROM chunks"),
        chunks_by_kind={r[0]: r[1] for r in store.db.execute("SELECT kind, COUNT(*) FROM chunks GROUP BY kind")},
        fts_rows=q("SELECT COUNT(*) FROM chunks_fts"), vectors=n_vec,
        links=link_stats, graph_nodes=graph.number_of_nodes(), graph_edges=graph.number_of_edges(),
        review_queue={r[0]: r[1] for r in store.db.execute("SELECT reason, COUNT(*) FROM review_queue GROUP BY reason")},
        ocr_events={r[0]: r[1] for r in store.db.execute(
            "SELECT status, COUNT(*) FROM ingest_log WHERE run_id=? AND stage='ocr' GROUP BY status", (run_id,))},
        gemma_calls=gemma.calls,
        seconds=dict(parse_chunk_meta=round(t1 - t0, 1), links=round(t2 - t1, 1), embed=round(t3 - t2, 1)))
    store.close()

    metrics = dict(
        run_id=run_id, started_at=started.isoformat(timespec="seconds"),
        finished_at=datetime.now(timezone.utc).isoformat(timespec="seconds"),
        config=dict(embed_model=cfg.embed_model, embed_dim=cfg.embed_dim, vision_backend=cfg.vision_backend,
                    ocr_scale=cfg.ocr_scale, low_conf_line=cfg.low_conf_line, low_conf_page=cfg.low_conf_page,
                    gemma_fallback=cfg.gemma_fallback, gemma_model=cfg.gemma_model,
                    gemma_fallback_model=cfg.gemma_fallback_model, gemma_max_pages=cfg.gemma_max_pages),
        environment=environment_info(), summary=summary,
        stage_seconds=dict(
            parse_chunk_metadata_mask_store=round(t1 - t0, 2), link_resolution=round(t2 - t1, 3),
            embed_model_load=round(embed_load_s or 0.0, 2), embedding_and_vector_index=round(embed_s, 2),
            graph_write=round(t4 - t3, 3), total_wall=round(time.perf_counter() - t_start, 2)),
        rule_index=rule_index,
        embedding=dict(chunks=n_vec, seconds=round(embed_s, 2),
                       chunks_per_second=round(n_vec / embed_s, 1) if embed_s else None),
        gemma=dict(calls_accepted=gemma.calls, attempts=gemma.attempts, enabled=bool(gemma._key)),
        peak_memory_mb=peak_mb,
        storage_bytes=dict(sqlite=cfg.db_path.stat().st_size, qdrant=_dir_size(cfg.qdrant_dir),
                           originals=_dir_size(cfg.originals_dir),
                           graph_json=cfg.graph_path.stat().st_size if cfg.graph_path.exists() else 0),
        per_document=per_doc)
    cfg.reports_dir.mkdir(parents=True, exist_ok=True)
    # a re-run that ingests nothing new must not overwrite the metrics of the full run
    name = "run_metrics.json" if counts["ingested"] else "run_metrics_incremental.json"
    (cfg.reports_dir / name).write_text(json.dumps(metrics, indent=1), encoding="utf-8")
    return summary
