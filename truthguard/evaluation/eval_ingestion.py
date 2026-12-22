"""Score every ingestion stage against the corpus answer key, for all / dev / test.

Usage: python -m truthguard.evaluation.eval_ingestion [--corpus corpus] [--data-dir data]
Writes data/reports/ingestion_eval_{all,dev,test}.json
"""
from __future__ import annotations

import argparse
import json
import re
import sqlite3
import statistics
from collections import Counter, defaultdict
from pathlib import Path

from rapidfuzz.distance import Levenshtein

from ..config import Config
from ..ingestion.mask import find_names, mask_text

LINK_TYPES = {"replaces", "amends", "withdraws", "temporarily_overrides"}
FIELDS = ["title", "doc_id", "doc_type", "version", "authority", "status", "issue_date",
          "effective_date", "expiry_date"]
UNRECOVERABLE = {"doc_id", "version", "issue_date"}      # not present anywhere when the header is stripped
META_KEY = {"authority": "authority"}


def toks(s: str) -> Counter:
    return Counter(re.findall(r"[a-z0-9]+", s.lower()))


def tf1(a: Counter, b: Counter) -> float:
    inter = sum((a & b).values())
    if not inter:
        return 0.0
    p, r = inter / sum(a.values()), inter / sum(b.values())
    return 2 * p * r / (p + r)


def prf(tp, fp, fn):
    p = tp / (tp + fp) if tp + fp else 1.0
    r = tp / (tp + fn) if tp + fn else 1.0
    return dict(precision=round(p, 4), recall=round(r, 4),
                f1=round(2 * p * r / (p + r), 4) if p + r else 0.0, tp=tp, fp=fp, fn=fn)


def dist(xs: list) -> dict:
    if not xs:
        return dict(n=0)
    s = sorted(xs)
    return dict(n=len(s), mean=round(statistics.mean(s), 4), median=round(statistics.median(s), 4),
                min=round(s[0], 4), p05=round(s[max(int(0.05 * len(s)) - 1, 0)], 4),
                p95=round(s[min(int(0.95 * len(s)), len(s) - 1)], 4), max=round(s[-1], 4))


def ratio(a, b):
    return round(a / b, 4) if b else None


class Ctx:
    def __init__(self, cfg: Config, corpus: Path):
        key = corpus / "answer_key"
        self.key = key
        self.truth = json.loads((key / "documents.json").read_text(encoding="utf-8"))
        self.gold_links = json.loads((key / "supersession_links.json").read_text(encoding="utf-8"))
        self.dedup = json.loads((key / "dedup_groups.json").read_text(encoding="utf-8"))
        self.by_id = {d["doc_id"]: d for d in self.truth}
        self.file_to_truth = {f["filename"]: d for d in self.truth for f in d["files"]}
        self.file_fmt = {f["filename"]: f["format"] for d in self.truth for f in d["files"]}
        self.cfg = cfg
        self.db = sqlite3.connect(str(cfg.db_path))
        self.db.row_factory = sqlite3.Row
        self.rows = self.db.execute("SELECT * FROM documents").fetchall()
        self.canon = [r for r in self.rows if r["near_dup_of"] is None]
        self.uid_truth = {r["doc_uid"]: self.file_to_truth.get(r["filename"]) for r in self.rows}
        self.uid_docid = {u: (t["doc_id"] if t else None) for u, t in self.uid_truth.items()}
        self.chunks = defaultdict(list)
        for c in self.db.execute("SELECT * FROM chunks"):
            self.chunks[c["doc_uid"]].append(c)
        self.gt_dir = key / "ground_truth_text"


def evaluate(C: Ctx, split: str) -> dict:
    in_split = lambda t: t is not None and (split == "all" or t["split"] == split)  # noqa: E731
    cdocs = [r for r in C.canon if in_split(C.uid_truth[r["doc_uid"]])]
    truth_of = lambda r: C.uid_truth[r["doc_uid"]]  # noqa: E731
    fmt_of = lambda r: C.file_fmt[r["filename"]]  # noqa: E731
    rep: dict = {"split": split}

    # ------------------------------------------------------------------ scope
    rep["scope"] = dict(
        canonical_docs=len(cdocs),
        by_format=dict(Counter(fmt_of(r) for r in cdocs)),
        by_doc_type=dict(Counter(truth_of(r)["doc_type"] for r in cdocs)),
        header_present=sum(truth_of(r)["metadata_header_present"] for r in cdocs),
        header_stripped=sum(not truth_of(r)["metadata_header_present"] for r in cdocs),
        undated=sum(not truth_of(r)["date_known_anywhere"] for r in cdocs),
        with_tables=sum(truth_of(r)["has_table"] for r in cdocs),
        with_injection=sum(truth_of(r)["contains_prompt_injection"] for r in cdocs),
        cases=len({truth_of(r)["case_id"] for r in cdocs}),
        scenarios=len({truth_of(r)["scenario_id"] for r in cdocs}))

    # ------------------------------------------------------------------ parsing / OCR text accuracy
    per_fmt = defaultdict(lambda: defaultdict(list))
    worst, conf_vs_f1 = [], []
    for r in cdocs:
        t = truth_of(r)
        gt = (C.gt_dir / f"{t['doc_id']}.txt").read_text(encoding="utf-8")
        gt_m, _ = mask_text(gt, find_names(gt.splitlines()))
        a, b = re.sub(r"\s+", " ", r["text_masked"]).strip(), re.sub(r"\s+", " ", gt_m).strip()
        f = tf1(toks(a), toks(b))
        cer = Levenshtein.distance(a, b) / max(len(b), 1)
        wer = Levenshtein.distance(a.split(), b.split()) / max(len(b.split()), 1)
        fm = fmt_of(r)
        per_fmt[fm]["f1"].append(f)
        per_fmt[fm]["cer"].append(cer)
        per_fmt[fm]["wer"].append(wer)
        per_fmt[fm]["exact"].append(1.0 if a == b else 0.0)
        worst.append((f, r["filename"], fm, cer))
        if fm == "scan_pdf":
            conf_vs_f1.append((r["parse_conf"], f))
    rep["parse"] = {fm: dict(n=len(v["f1"]), token_f1=dist(v["f1"]), cer=dist(v["cer"]), wer=dist(v["wer"]),
                             exact_match_rate=round(statistics.mean(v["exact"]), 4))
                    for fm, v in per_fmt.items()}
    rep["parse_worst5"] = [dict(token_f1=round(s, 4), cer=round(c, 4), file=f, fmt=m) for s, f, m, c in sorted(worst)[:5]]
    buckets = [("<0.90", 0, 0.90), ("0.90-0.95", 0.90, 0.95), ("0.95-0.98", 0.95, 0.98), (">=0.98", 0.98, 2)]
    rep["ocr_confidence_calibration"] = [
        dict(bucket=n, docs=len(x), mean_token_f1=round(statistics.mean(x), 4) if x else None)
        for n, lo, hi in buckets for x in [[f for c, f in conf_vs_f1 if lo <= c < hi]]]

    # ------------------------------------------------------------------ chunking and clause values
    tot = defaultdict(int)
    by_fmt_c = defaultdict(lambda: defaultdict(int))
    by_scn = defaultdict(lambda: defaultdict(int))
    miss = []
    topic_ok = topic_n = 0
    key_map, pred_to_true = defaultdict(set), defaultdict(set)
    for r in cdocs:
        t = truth_of(r)
        exp = {c["clause_no"]: c for c in t["clauses"]}
        got = {c["clause_no"]: c for c in C.chunks[r["doc_uid"]] if c["kind"] == "clause"}
        tp = len(set(exp) & set(got))
        vok = 0
        for no, e in exp.items():
            g = got.get(no)
            if g is not None and (g["value_text"] or "").strip() == e["value"].strip():
                vok += 1
            elif len(miss) < 10:
                miss.append(dict(file=r["filename"], clause=no, expected=e["value"], got=(g["value_text"] if g else None)))
            if g is not None and g["rule_key"]:
                key_map[e["rule_key"]].add(g["rule_key"])
                pred_to_true[g["rule_key"]].add(e["rule_key"])
                topic_n += 1
                exp_topic = e["topic"].lower()
                got_topic = f"{g['topic']} - {g['subject']}" + (f" ({g['region']})" if g["region"] else "")
                topic_ok += got_topic.lower() == exp_topic
        for d in (tot, by_fmt_c[fmt_of(r)], by_scn[t["scenario"]]):
            d["docs"] += 1
            d["exp"] += len(exp)
            d["got"] += len(got)
            d["tp"] += tp
            d["value_ok"] += vok
        if t["has_table"]:
            tot["tbl_exp"] += len(exp)
            tot["tbl_got"] += sum(1 for c in C.chunks[r["doc_uid"]] if c["kind"] == "table_row")
    kinds = Counter(c["kind"] for r in cdocs for c in C.chunks[r["doc_uid"]])
    lens = [len(c["text"]) for r in cdocs for c in C.chunks[r["doc_uid"]] if c["kind"] == "clause"]
    summarize = lambda d: dict(  # noqa: E731
        docs=d["docs"], clauses_expected=d["exp"], clauses_found=d["got"],
        clause=prf(d["tp"], d["got"] - d["tp"], d["exp"] - d["tp"]), value_accuracy=ratio(d["value_ok"], d["exp"]))
    rep["chunking"] = dict(
        overall=summarize(tot), by_format={k: summarize(v) for k, v in by_fmt_c.items()},
        by_scenario={k: summarize(v) for k, v in sorted(by_scn.items())},
        table_rows=dict(expected=tot["tbl_exp"], found=tot["tbl_got"]),
        chunks_by_kind=dict(kinds), clause_chars=dist(lens), value_misses=miss)
    rep["rule_extraction"] = dict(
        topic_subject_region_accuracy=ratio(topic_ok, topic_n), clauses_with_rule_key=topic_n,
        true_rule_keys=len(key_map), split_keys=sum(1 for v in key_map.values() if len(v) > 1),
        collisions=sum(1 for v in pred_to_true.values() if len(v) > 1),
        unparsed_clauses=sum(1 for r in cdocs for c in C.chunks[r["doc_uid"]] if c["kind"] == "clause" and not c["rule_key"]),
        values_preserved_after_masking=ratio(
            sum(1 for r in cdocs for c in truth_of(r)["clauses"] if c["value"] == "WITHDRAWN" or c["value"] in r["text_masked"]),
            len(sum([truth_of(r)["clauses"] for r in cdocs], []))))

    # ------------------------------------------------------------------ metadata
    acc = {"header": defaultdict(lambda: [0, 0]), "stripped": defaultdict(lambda: [0, 0])}
    by_src = defaultdict(lambda: [0, 0, 0.0])
    calib = defaultdict(lambda: [0, 0])
    unrec_none, unrec_n, wrong = Counter(), Counter(), []
    for r in cdocs:
        t = truth_of(r)
        grp = "header" if t["metadata_header_present"] else "stripped"
        exp = dict(title=t["title"], doc_id=t["doc_id"], doc_type=t["doc_type"], version=t["version"],
                   authority=t["authority_level"], status=t["status"], issue_date=t["issue_date"],
                   effective_date=t["effective_date"], expiry_date=t["expiry_date"])
        mj = json.loads(r["meta_json"])
        for f in FIELDS:
            pred = r[f]
            if grp == "stripped" and f in UNRECOVERABLE:
                unrec_n[f] += 1
                unrec_none[f] += pred is None
                continue
            ok = (pred == exp[f]) or (pred is None and exp[f] is None)
            acc[grp][f][0] += ok
            acc[grp][f][1] += 1
            src, conf = mj[f]["source"], mj[f]["confidence"]
            s = by_src[(f, src)]
            s[0] += ok; s[1] += 1; s[2] += conf
            cb = "conf<0.70" if conf < 0.70 else "0.70<=conf<0.90" if conf < 0.90 else "conf>=0.90"
            calib[cb][0] += ok
            calib[cb][1] += 1
            if not ok and len(wrong) < 10:
                wrong.append(dict(file=r["filename"], field=f, predicted=pred, expected=exp[f]))
    rep["metadata"] = dict(
        accuracy={g: {f: dict(accuracy=ratio(v[0], v[1]), n=v[1]) for f, v in d.items()} for g, d in acc.items()},
        by_source=[dict(field=f, source=s, n=v[1], accuracy=ratio(v[0], v[1]), mean_confidence=round(v[2] / v[1], 3))
                   for (f, s), v in sorted(by_src.items())],
        confidence_calibration=[dict(bucket=b, n=v[1], accuracy=ratio(v[0], v[1])) for b, v in sorted(calib.items())],
        unrecoverable_fields_left_unknown={f: dict(left_unknown=unrec_none[f], total=unrec_n[f]) for f in unrec_n},
        errors=wrong)

    # ------------------------------------------------------------------ supersession links
    gold = {(l["from_doc"], l["to_doc"], l["type"]) for l in C.gold_links if l["type"] in LINK_TYPES}
    gold = {g for g in gold if in_split(C.by_id.get(g[0]))}
    pred, unresolved, confs = set(), 0, []
    for l in C.db.execute("SELECT * FROM links WHERE explicit=1"):
        if not in_split(C.uid_truth.get(l["from_uid"])):
            continue
        if not l["resolved"]:
            unresolved += 1
            continue
        tr = (C.uid_docid[l["from_uid"]], C.uid_docid[l["to_uid"]], l["type"])
        pred.add(tr)
        confs.append((l["confidence"], tr))
    lk = dict(overall=prf(len(gold & pred), len(pred - gold), len(gold - pred)), unresolved=unresolved)
    lk["by_type"] = {}
    for typ in sorted(LINK_TYPES):
        g_t, p_t = {x for x in gold if x[2] == typ}, {x for x in pred if x[2] == typ}
        lk["by_type"][typ] = prf(len(g_t & p_t), len(p_t - g_t), len(g_t - p_t))
    for label, sel in (("target_has_header", True), ("target_header_stripped", False)):
        g_s = {x for x in gold if C.by_id[x[1]]["metadata_header_present"] == sel}
        lk.setdefault("by_target", {})[label] = dict(gold=len(g_s), found=len(g_s & pred), recall=ratio(len(g_s & pred), len(g_s)))
    lk["confidence_calibration"] = []
    for name, lo, hi in (("<0.70", 0, 0.70), ("0.70-0.90", 0.70, 0.90), (">=0.90", 0.90, 2)):
        sel = [tr for c, tr in confs if lo <= c < hi]
        lk["confidence_calibration"].append(dict(bucket=name, links=len(sel), precision=ratio(sum(x in gold for x in sel), len(sel))))
    by_scn_l = defaultdict(lambda: [0, 0])
    for g in gold:
        s = C.by_id[g[0]]["scenario"]
        by_scn_l[s][1] += 1
        by_scn_l[s][0] += g in pred
    lk["by_scenario_recall"] = {s: dict(found=v[0], gold=v[1]) for s, v in sorted(by_scn_l.items())}
    lk["misses"] = [list(x) for x in sorted(gold - pred)[:8]]
    lk["false_positives"] = [list(x) for x in sorted(pred - gold)[:8]]
    lk["inferred_edges_in_store"] = C.db.execute("SELECT COUNT(*) FROM links WHERE explicit=0").fetchone()[0]
    rep["links"] = lk

    # ------------------------------------------------------------------ privacy masking
    leaked, total = Counter(), Counter()
    for r in cdocs:
        t = truth_of(r)
        blob = r["text_masked"] + "\n" + "\n".join(c["text"] for c in C.chunks[r["doc_uid"]])
        for kind, val in t["pii"].items():
            total[kind] += 1
            leaked[kind] += val in blob
    rep["pii"] = {k: dict(values=total[k], leaked=leaked[k], masked_rate=ratio(total[k] - leaked[k], total[k])) for k in total}
    rep["pii"]["vault_entries"] = C.db.execute(
        "SELECT COUNT(*) FROM pii_vault WHERE doc_uid IN (%s)" % ",".join("?" * len(cdocs)),
        [r["doc_uid"] for r in cdocs]).fetchone()[0] if cdocs else 0

    # ------------------------------------------------------------------ review-queue flags vs truth
    flags = defaultdict(set)
    for q in C.db.execute("SELECT doc_uid, reason FROM review_queue WHERE doc_uid IS NOT NULL"):
        flags[q["reason"]].add(q["doc_uid"])
    cset = {r["doc_uid"] for r in cdocs}
    truth_sets = {
        "missing_effective_date": {r["doc_uid"] for r in cdocs if not truth_of(r)["date_known_anywhere"]},
        "possible_prompt_injection": {r["doc_uid"] for r in cdocs if truth_of(r)["contains_prompt_injection"]},
        "supersession_cycle": {r["doc_uid"] for r in cdocs if truth_of(r)["scenario"] == "circular_supersession"}}
    rep["review_flags"] = {k: prf(len(v & flags[k] & cset), len(flags[k] & cset - v), len(v - flags[k])) for k, v in truth_sets.items()}
    rep["review_queue_counts"] = {k: len(v & cset) for k, v in sorted(flags.items())}

    # ------------------------------------------------------------------ per-scenario summary
    scn = {}
    for sc in sorted({truth_of(r)["scenario"] for r in cdocs}):
        sub = [r for r in cdocs if truth_of(r)["scenario"] == sc]
        c = by_scn[sc]
        eff = [((r["effective_date"] == truth_of(r)["effective_date"])) for r in sub]
        typ = [r["doc_type"] == truth_of(r)["doc_type"] for r in sub]
        scn[sc] = dict(sid=truth_of(sub[0])["scenario_id"], docs=len(sub), clause_recall=ratio(c["tp"], c["exp"]),
                       value_accuracy=ratio(c["value_ok"], c["exp"]), effective_date_accuracy=ratio(sum(eff), len(eff)),
                       doc_type_accuracy=ratio(sum(typ), len(typ)),
                       link_recall=(lambda v: ratio(v["found"], v["gold"]) if v else None)(lk["by_scenario_recall"].get(sc)))
    rep["by_scenario"] = scn
    return rep


def global_checks(C: Ctx) -> dict:
    """Checks that do not depend on the split: dedup and store consistency."""
    cfg, db = C.cfg, C.db
    out: dict = {}
    n_exact = db.execute("SELECT COUNT(*) FROM aliases WHERE role='exact_duplicate'").fetchone()[0]
    n_near = sum(r["near_dup_of"] is not None for r in C.rows)
    out["dedup"] = dict(
        exact_duplicates_expected=len(C.dedup["exact_duplicate_groups"]), exact_duplicates_found=n_exact,
        format_variants_expected=len(C.dedup["format_variant_groups"]), format_variants_found=n_near,
        truth_docs=len(C.truth), canonical_docs_ingested=len(C.canon))
    n_chunks = db.execute("SELECT COUNT(*) FROM chunks").fetchone()[0]
    n_fts = db.execute("SELECT COUNT(*) FROM chunks_fts").fetchone()[0]
    sql_ids = {r[0] for r in db.execute("SELECT chunk_id FROM chunks")}
    q_ids, n_vec = set(), None
    if cfg.qdrant_dir.exists():
        from qdrant_client import QdrantClient
        qc = QdrantClient(path=str(cfg.qdrant_dir))
        if qc.collection_exists("chunks"):
            n_vec = qc.count("chunks", exact=True).count
            off = None
            while True:
                pts, off = qc.scroll("chunks", limit=500, offset=off, with_payload=["chunk_id"])
                q_ids |= {p.payload["chunk_id"] for p in pts}
                if off is None:
                    break
        qc.close()
    graph = json.loads(cfg.graph_path.read_text(encoding="utf-8")) if cfg.graph_path.exists() else {"nodes": []}
    out["store_consistency"] = dict(
        sqlite_chunks=n_chunks, fts_rows=n_fts, qdrant_points=n_vec,
        chunk_ids_identical_sqlite_vs_qdrant=(sql_ids == q_ids), graph_nodes=len(graph["nodes"]),
        canonical_docs=len(C.canon))
    out["review_queue_total"] = {r[0]: r[1] for r in db.execute("SELECT reason, COUNT(*) FROM review_queue GROUP BY reason")}
    out["ocr_events"] = {r[0]: r[1] for r in db.execute("SELECT status, COUNT(*) FROM ingest_log WHERE stage='ocr' GROUP BY status")}
    return out


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--corpus", default="corpus")
    ap.add_argument("--data-dir", default=None)
    a = ap.parse_args()
    cfg = Config()
    if a.data_dir:
        cfg.data_dir = Path(a.data_dir)
    C = Ctx(cfg, Path(a.corpus))
    cfg.reports_dir.mkdir(parents=True, exist_ok=True)
    g = global_checks(C)
    for split in ("all", "dev", "test"):
        rep = evaluate(C, split)
        rep.update(g)
        (cfg.reports_dir / f"ingestion_eval_{split}.json").write_text(json.dumps(rep, indent=1), encoding="utf-8")
        ch = rep["chunking"]["overall"]
        print(f"[{split}] docs={rep['scope']['canonical_docs']} clause_recall={ch['clause']['recall']} "
              f"value_acc={ch['value_accuracy']} link_f1={rep['links']['overall']['f1']} "
              f"scan_f1={rep['parse'].get('scan_pdf', {}).get('token_f1', {}).get('mean')}")


if __name__ == "__main__":
    main()
