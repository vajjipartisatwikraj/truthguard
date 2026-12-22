"""Retrieval evaluation with an enforced protocol.

  --phase explore   dev split ONLY. Ablation plus a small parameter grid, on two question sets, then picks
                    the configuration by the rule below and writes retrieval_dev_ablation.json.
  --phase final     reads that chosen configuration and scores baseline and chosen on dev and test
                    (the test split is touched here and nowhere else). Writes retrieval_eval.json.

Question sets: 'original' = template-generated gold questions (they reuse the indexed rule wording, so they
saturate); 'paraphrase' = the same questions rewritten by Gemma 4 with everyday wording
(make_paraphrases.py). Neither set was used to tune anything except through the rule below.

Selection rule (revised once, after seeing that the original set saturates and before any paraphrase result
or any test result was seen): highest dev rule-level Hit@1 averaged over both question sets; configurations
within 0.5 points are ranked by mean All-versions@5, then by lower latency. The candidate set was extended
once, after the dev ablation showed that a cross-encoder helps, to include the two cross-encoder variants
(dev only; the test split had not been scored).

Relevance: for each question the relevant set is every clause (all documents, all versions) that states
the same rule. 'Rule Hit@k' = any relevant clause in the top k. 'Winner Hit@k' = the gold winning clause in
the top k. 'All versions@k' = every relevant clause in the top k. 'R-precision' = share of the top R results
that are relevant, where R is the number of relevant clauses (noise ahead of the real versions).
"""
from __future__ import annotations

import argparse
import dataclasses
import json
import statistics
import time
from collections import defaultdict
from pathlib import Path

from ..config import Config
from ..retrieval.query import analyze_query
from ..retrieval.search import Retriever, RetrieverConfig

KS = (1, 3, 5, 10)
GRID_RULES_K = (1, 2, 3)
GRID_WEIGHTS = ((1, 1), (2, 1), (1, 2), (1, 0), (0, 1))
GRID_FIELDS = ((1, 1, 1, 1), (2, 2, 1, 1), (3, 3, 1, 1))
VARIANTS = ("original", "paraphrase")


def load_questions(cfg: Config, corpus: Path, splits: tuple, variant: str):
    key_dir = corpus / "answer_key"
    truth = json.loads((key_dir / "documents.json").read_text(encoding="utf-8"))
    gold = [json.loads(l) for l in (key_dir / "gold_questions.jsonl").read_text(encoding="utf-8").splitlines()]
    gold = [g for g in gold if g["split"] in splits]
    para = json.loads((key_dir / "paraphrases_gemma4.json").read_text(encoding="utf-8"))["paraphrases"] if variant == "paraphrase" else {}
    import sqlite3
    db = sqlite3.connect(str(cfg.db_path))
    db.row_factory = sqlite3.Row
    f2t = {f["filename"]: d for d in truth for f in d["files"]}
    docid_uid = {f2t[r["filename"]]["doc_id"]: r["doc_uid"]
                 for r in db.execute("SELECT doc_uid, filename FROM documents WHERE near_dup_of IS NULL")
                 if r["filename"] in f2t}
    db.close()
    rel_by_key = defaultdict(set)
    for d in truth:
        uid = docid_uid.get(d["doc_id"])
        for c in d["clauses"]:
            if uid:
                rel_by_key[c["rule_key"]].add((uid, c["clause_no"]))
    qs = []
    for g in gold:
        base = g["rule_key"]
        rel = set()
        for k, v in rel_by_key.items():
            if k == base or k.startswith(base + "."):
                rel |= v
        win = {(docid_uid[w["doc_id"]], w["clause_no"]) for w in g["winning_sources"] if w["doc_id"] in docid_uid}
        qs.append(dict(qid=g["qid"], split=g["split"], scenario=g["scenario"], text=para.get(g["qid"], g["question"]),
                       relevant=rel, winners=win))
    return qs


def run(R: Retriever, qs: list, rc: RetrieverConfig, raw_vecs, clean_vecs) -> list:
    out = []
    for q, v, cv in zip(qs, raw_vecs, clean_vecs):
        t = time.perf_counter()
        res = R.search(q["text"], rc, vec=v, text_vec=cv)
        out.append((res[:30], (time.perf_counter() - t) * 1000))
    return out


def score(qs: list, results: list) -> dict:
    w_rows = [(q, r) for q, (r, _) in zip(qs, results) if q["winners"]]
    r_rows = [(q, r) for q, (r, _) in zip(qs, results) if q["relevant"]]
    m = dict(questions=len(qs), with_winner=len(w_rows), with_relevant=len(r_rows))
    rate = lambda n, d: round(n / d, 4) if d else None  # noqa: E731  (a subset may have no winners or no relevant set)
    for k in KS:
        m[f"rule_hit@{k}"] = rate(sum(bool(q["relevant"] & set(r[:k])) for q, r in r_rows), len(r_rows))
        m[f"winner_hit@{k}"] = rate(sum(bool(q["winners"] & set(r[:k])) for q, r in w_rows), len(w_rows))
        m[f"all_versions@{k}"] = rate(sum(q["relevant"] <= set(r[:k]) for q, r in r_rows), len(r_rows))
    m["r_precision"] = (round(statistics.mean(len(set(r[:len(q["relevant"])]) & q["relevant"]) / len(q["relevant"]) for q, r in r_rows), 4)
                        if r_rows else None)
    rr = []
    for q, r in r_rows:
        ranks = [i for i, key in enumerate(r[:10], 1) if key in q["relevant"]]
        rr.append(1 / ranks[0] if ranks else 0.0)
    m["mrr_rule@10"] = round(statistics.mean(rr), 4) if rr else None
    lat = sorted(t for _, t in results)
    m["search_ms_mean"] = round(statistics.mean(lat), 2)
    m["search_ms_p95"] = round(lat[min(int(0.95 * len(lat)), len(lat) - 1)], 2)
    return m


def prepare(R: Retriever, qs: list):
    texts = [q["text"] for q in qs]
    cleaned = [analyze_query(t)["text"] for t in texts]
    t = time.perf_counter()
    raw = R.embed(texts)
    embed_ms = (time.perf_counter() - t) * 1000 / len(texts)
    return raw, R.embed(cleaned), embed_ms


def label(rc: RetrieverConfig) -> str:
    parts = [rc.chunk_mode]
    if rc.clean_query:
        parts.append("clean")
    if rc.chunk_mode == "hybrid_fields":
        parts.append("fw=" + "/".join(f"{x:g}" for x in rc.field_weights))
    if rc.route:
        parts.append(f"route(k={rc.rules_k},bm25={rc.w_bm25:g},vec={rc.w_vec:g}{',rerank' if rc.rerank else ''})")
    return " + ".join(parts)


def explore(cfg: Config, corpus: Path):
    R = Retriever(cfg)
    data = {}
    for v in VARIANTS:
        qs = load_questions(cfg, corpus, ("dev",), v)
        raw, clean, embed_ms = prepare(R, qs)
        data[v] = (qs, raw, clean, embed_ms)
    B = RetrieverConfig
    f = dict(clean_query=True, chunk_mode="hybrid_fields", field_weights=(2, 2, 1, 1))
    ablation = [
        ("A0 baseline: hybrid (vector + BM25)", B()),
        ("A1 BM25 only", B(chunk_mode="bm25")),
        ("A2 vector only", B(chunk_mode="vector")),
        ("A3 + date removed from search text", B(clean_query=True)),
        ("A4 + field-aware BM25 (topic/subject/region)", B(**f)),
        ("A5 + rule routing and version expansion", B(**f, route=True)),
        ("A6 + cross-encoder on routed rules", B(**f, route=True, rerank=True)),
    ]
    res = []
    for name, rc in ablation:
        entry = dict(name=name, config=dataclasses.asdict(rc), metrics={})
        for v, (qs, raw, clean, _) in data.items():
            entry["metrics"][v] = score(qs, run(R, qs, rc, raw, clean))
        res.append(entry)
        o, p = entry["metrics"]["original"], entry["metrics"]["paraphrase"]
        print(f"{name:48s} orig rule@1={o['rule_hit@1']:.3f} all@5={o['all_versions@5']:.3f} | "
              f"para rule@1={p['rule_hit@1']:.3f} win@5={p['winner_hit@5']:.3f} all@5={p['all_versions@5']:.3f} "
              f"all@10={p['all_versions@10']:.3f} {p['search_ms_mean']}ms")
    grid = []
    for fw in GRID_FIELDS:
        for rk in GRID_RULES_K:
            for wb, wv in GRID_WEIGHTS:
                rc = B(clean_query=True, chunk_mode="hybrid_fields", field_weights=fw, route=True, rules_k=rk, w_bm25=wb, w_vec=wv)
                ms = {v: score(qs, run(R, qs, rc, raw, clean)) for v, (qs, raw, clean, _) in data.items()}
                mean = lambda key: statistics.mean(ms[v][key] for v in VARIANTS)  # noqa: E731
                grid.append(dict(label=label(rc), config=dataclasses.asdict(rc), metrics=ms,
                                 mean_rule_hit1=round(mean("rule_hit@1"), 4), mean_all_versions5=round(mean("all_versions@5"), 4),
                                 mean_ms=round(mean("search_ms_mean"), 2)))
    for rk in (2, 3):                                  # cross-encoder candidates (added after the dev ablation)
        rc = B(**f, route=True, rules_k=rk, rerank=True)
        ms = {v: score(qs, run(R, qs, rc, raw, clean)) for v, (qs, raw, clean, _) in data.items()}
        mean = lambda key: statistics.mean(ms[v][key] for v in VARIANTS)  # noqa: E731
        grid.append(dict(label=label(rc), config=dataclasses.asdict(rc), metrics=ms,
                         mean_rule_hit1=round(mean("rule_hit@1"), 4), mean_all_versions5=round(mean("all_versions@5"), 4),
                         mean_ms=round(mean("search_ms_mean"), 2)))
    best = max(grid, key=lambda g: (round(g["mean_rule_hit1"] / 0.005), g["mean_all_versions5"], -g["mean_ms"]))
    top5 = sorted(grid, key=lambda g: (-round(g["mean_rule_hit1"] / 0.005), -g["mean_all_versions5"], g["mean_ms"]))[:5]
    print("\ntop 5 on dev (mean of both question sets):")
    for g in top5:
        print(f"  {g['mean_rule_hit1']:.3f} rule@1  {g['mean_all_versions5']:.3f} all@5  {g['mean_ms']:6.2f}ms  {g['label']}")
    print("\nselected:", best["label"])
    R.close()
    out = dict(phase="explore", split="dev", questions={v: len(data[v][0]) for v in VARIANTS},
               query_embedding_ms=round(data["original"][3], 2),
               selection_rule=__doc__.split("Selection rule")[1].split("Relevance")[0].strip(" :\n"),
               ablation=res, grid=grid, top5=[dict(label=g["label"], mean_rule_hit1=g["mean_rule_hit1"],
                                                    mean_all_versions5=g["mean_all_versions5"], mean_ms=g["mean_ms"]) for g in top5],
               selected=dict(label=best["label"], config=best["config"], dev_metrics=best["metrics"]))
    cfg.reports_dir.mkdir(parents=True, exist_ok=True)
    (cfg.reports_dir / "retrieval_dev_ablation.json").write_text(json.dumps(out, indent=1), encoding="utf-8")


def final(cfg: Config, corpus: Path):
    ex = json.loads((cfg.reports_dir / "retrieval_dev_ablation.json").read_text(encoding="utf-8"))
    chosen = RetrieverConfig(**{k: (tuple(v) if isinstance(v, list) else v) for k, v in ex["selected"]["config"].items()})
    base = RetrieverConfig()
    R = Retriever(cfg)
    out = dict(phase="final", chosen=dict(label=label(chosen), config=dataclasses.asdict(chosen)),
               baseline=dict(label=label(base), config=dataclasses.asdict(base)),
               index=dict(model=cfg.embed_model, dim=cfg.embed_dim, depth=base.depth,
                          fusion="weighted Reciprocal Rank Fusion, k=60", keyword="SQLite FTS5 bm25()"),
               by_split={}, by_scenario={})
    runs, allqs = {}, {}
    for v in VARIANTS:
        qs = load_questions(cfg, corpus, ("dev", "test"), v)
        raw, clean, embed_ms = prepare(R, qs)
        out.setdefault("query_embedding_ms", {})[v] = round(embed_ms, 2)
        allqs[v] = qs
        runs[v] = {name: run(R, qs, rc, raw, clean) for name, rc in
                   (("baseline", base), ("chosen", chosen), ("bm25_only", RetrieverConfig(chunk_mode="bm25")))}
    for split in ("dev", "test", "all"):
        out["by_split"][split] = {}
        for v in VARIANTS:
            idx = [i for i, q in enumerate(allqs[v]) if split == "all" or q["split"] == split]
            sub = [allqs[v][i] for i in idx]
            out["by_split"][split][v] = {name: score(sub, [runs[v][name][i] for i in idx]) for name in runs[v]}
    for sc in sorted({q["scenario"] for q in allqs["original"]}):
        out["by_scenario"][sc] = {}
        for v in VARIANTS:
            idx = [i for i, q in enumerate(allqs[v]) if q["scenario"] == sc]
            sub = [allqs[v][i] for i in idx]
            if any(q["relevant"] for q in sub):
                out["by_scenario"][sc][v] = {name: score(sub, [runs[v][name][i] for i in idx])["rule_hit@1"] for name in ("baseline", "chosen")}
    R.close()
    (cfg.reports_dir / "retrieval_eval.json").write_text(json.dumps(out, indent=1), encoding="utf-8")
    for split in ("dev", "test"):
        for v in VARIANTS:
            for name in ("baseline", "chosen"):
                m = out["by_split"][split][v][name]
                print(f"[{split:4s}|{v:10s}] {name:8s} rule@1={m['rule_hit@1']:.3f} winner@3={m['winner_hit@3']:.3f} winner@5={m['winner_hit@5']:.3f} "
                      f"all@5={m['all_versions@5']:.3f} all@10={m['all_versions@10']:.3f} rprec={m['r_precision']:.3f} {m['search_ms_mean']}ms")


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--phase", choices=["explore", "final"], required=True)
    ap.add_argument("--corpus", default="corpus")
    ap.add_argument("--data-dir", default=None)
    a = ap.parse_args()
    cfg = Config()
    if a.data_dir:
        cfg.data_dir = Path(a.data_dir)
    (explore if a.phase == "explore" else final)(cfg, Path(a.corpus))


if __name__ == "__main__":
    main()
