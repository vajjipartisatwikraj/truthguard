"""Naive RAG vs the TruthGuard chain (retriever -> resolver -> synthesizer -> status -> passport; no critic loop).

Questions: the everyday-wording version of the gold questions (the realistic one).
Scoring is deterministic (no LLM judge): the answer value is compared with the answer key.

  --phase calibrate        dev only, no LLM: choose the 'not covered' confidence threshold from dev scores
  --phase run --split dev  full run on dev
  --phase run --split test full run on test (do this once, last)

Both systems use the same LLM, so differences come from retrieval and resolution, not from the model.
"""
from __future__ import annotations

import argparse
import json
import shutil
import statistics
import time
from collections import Counter, defaultdict
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

from ..baseline import naive
from ..core.llm import LLMClient
from ..audit import AuditLog, verify_chain
from ..answering.chain import TruthGuard
from ..core.values import distinct_values, normalize, same
from ..config import Config
from ..retrieval.search import Retriever

ANSWERED = ("CONSISTENT", "CONFLICT_RESOLVED")


def load_questions(cfg: Config, corpus: Path, split: str) -> list:
    key_dir = corpus / "answer_key"
    truth = json.loads((key_dir / "documents.json").read_text(encoding="utf-8"))
    gold = [json.loads(l) for l in (key_dir / "gold_questions.jsonl").read_text(encoding="utf-8").splitlines()]
    para = json.loads((key_dir / "paraphrases_gemma4.json").read_text(encoding="utf-8"))["paraphrases"]
    import sqlite3
    db = sqlite3.connect(str(cfg.db_path))
    db.row_factory = sqlite3.Row
    f2t = {f["filename"]: d for d in truth for f in d["files"]}
    docid_uid = {f2t[r["filename"]]["doc_id"]: r["doc_uid"] for r in db.execute(
        "SELECT doc_uid, filename FROM documents WHERE near_dup_of IS NULL") if r["filename"] in f2t}
    db.close()
    vals = defaultdict(set)
    for d in truth:
        for c in d["clauses"]:
            vals[c["rule_key"]].add(normalize(c["value"]))
    out = []
    for g in gold:
        if g["split"] != split:
            continue
        base = g["rule_key"]
        cands = set().union(*[v for k, v in vals.items() if k == base or k.startswith(base + ".")] or [set()])
        out.append(dict(
            qid=g["qid"], scenario=g["scenario"], text=para.get(g["qid"], g["question"]), expected_status=g["expected_status"],
            exp=normalize(g["expected_answer_value"]), exp_text=g["expected_answer_value"], cands=cands,
            winners={(docid_uid[w["doc_id"]], w["clause_no"]) for w in g["winning_sources"] if w["doc_id"] in docid_uid}))
    return out


def judge(q: dict, out: dict) -> str:
    if out.get("api_error"):                       # a failed LLM call is not an answer and not an abstention
        return "api_error"
    if q["exp"] is not None:
        if not out["answered"]:
            return "abstained_wrong"
        if out.get("blended"):
            return "blended"
        if same(out["value"], q["exp"]):
            return "correct"
        return "other_version" if out["value"] in (q["cands"] - {q["exp"]}) else "wrong_other"
    return "confident_wrong" if out["answered"] else "correct_abstain"


def summarize(rows: list, system: str) -> dict:
    all_rows = rows
    rows = [r for r in rows if r[system]["cat"] != "api_error"]      # only questions the system actually answered or declined
    n = len(rows)
    cats = Counter(r[system]["cat"] for r in rows)
    ans = [r for r in rows if r["q"]["exp"] is not None]
    unans = [r for r in rows if r["q"]["exp"] is None]
    conf = [r for r in ans if r["q"]["expected_status"] == "CONFLICT_RESOLVED"]
    pred_abstain = [r for r in rows if not r[system]["answered"]]
    tp = sum(r["q"]["exp"] is None for r in pred_abstain)
    win = [r for r in ans if r["q"]["winners"]]
    rate = lambda a, b: round(a / b, 4) if b else None  # noqa: E731
    m = dict(
        questions_total=len(all_rows), api_errors=len(all_rows) - n, questions_scored=n,
        answerable=len(ans), not_answerable=len(unans),
        accuracy=rate(cats["correct"] + cats["correct_abstain"], n),
        answerable_accuracy=rate(cats["correct"], len(ans)),
        conflict_questions=len(conf),
        stale_or_other_version_rate=rate(sum(r[system]["cat"] == "other_version" for r in conf), len(conf)),
        blended_rate=rate(sum(r[system]["cat"] == "blended" for r in conf), len(conf)),
        confident_wrong_rate_on_unanswerable=rate(cats["confident_wrong"], len(unans)),
        abstention_precision=rate(tp, len(pred_abstain)), abstention_recall=rate(tp, len(unans)),
        winning_source_cited=rate(sum(bool(r["q"]["winners"] & set(map(tuple, r[system]["cited"]))) for r in win), len(win)),
        categories=dict(cats))
    if system == "truthguard":
        sc = Counter((r["q"]["expected_status"], r[system]["status"]) for r in rows)
        m["status_accuracy"] = rate(sum(v for (e, p), v in sc.items() if e == p), n)
        m["status_confusion"] = {f"{e} -> {p}": v for (e, p), v in sorted(sc.items())}
    by = defaultdict(list)
    for r in rows:
        by[r["q"]["scenario"]].append(r[system]["cat"] in ("correct", "correct_abstain"))
    m["by_scenario_accuracy"] = {k: dict(n=len(v), accuracy=round(sum(v) / len(v), 4)) for k, v in sorted(by.items())}
    return m


def auc_low_is_positive(pos: list, neg: list):
    if not pos or not neg:
        return None
    return sum((p < x) + 0.5 * (p == x) for p in pos for x in neg) / (len(pos) * len(neg))


def calibrate(cfg: Config, corpus: Path):
    R = Retriever(cfg)
    tg = TruthGuard(cfg, R, None, min_score=None)
    qs = load_questions(cfg, corpus, "dev")
    pos, neg = [], []
    for q in qs:
        p = tg.prepare(q["text"])
        score = p["rules"][0][1] if p["rules"] else None
        if score is None:
            continue
        (pos if q["expected_status"] == "NOT_COVERED" else neg).append(score)
    auc = auc_low_is_positive(pos, neg)
    best = None
    if pos and neg:
        ordered = sorted(set(pos + neg))
        for lo, hi in zip(ordered, ordered[1:]):
            t = (lo + hi) / 2
            bal = (sum(x < t for x in pos) / len(pos) + sum(x >= t for x in neg) / len(neg)) / 2
            if best is None or bal > best[1]:
                best = (t, bal)
    use = bool(best and auc is not None and auc >= 0.85)
    out = dict(split="dev", not_covered_questions=len(pos), other_questions=len(neg), auc=auc,
               best_threshold=best[0] if best else None, balanced_accuracy=best[1] if best else None,
               threshold_used=best[0] if use else None,
               rule="threshold on the top rule's cross-encoder score; used only if dev AUC >= 0.85",
               not_covered_scores=sorted(round(x, 2) for x in pos), other_scores_p05_median=(
                   round(sorted(neg)[int(0.05 * len(neg))], 2), round(statistics.median(neg), 2)))
    (cfg.reports_dir / "answering_calibration.json").write_text(json.dumps(out, indent=1), encoding="utf-8")
    R.close()
    print(json.dumps(out, indent=1))


def run(cfg: Config, corpus: Path, split: str, workers: int, limit: int, model: str, rpm: float, per_scenario: int, no_llm: bool = False):
    llm = None if no_llm else LLMClient(models=(model,), rpm=rpm)
    calib_path = cfg.reports_dir / "answering_calibration.json"
    min_score = json.loads(calib_path.read_text(encoding="utf-8"))["threshold_used"] if calib_path.exists() else None
    R = Retriever(cfg)
    audit = AuditLog(cfg.data_dir / "audit" / f"passports_{split}.jsonl", reset=True)
    tg = TruthGuard(cfg, R, audit, min_score=min_score, llm_label="none (template answers)" if no_llm else ",".join(llm.models))
    qs = load_questions(cfg, corpus, split)[: limit or None]
    print(f"[{split}] {len(qs)} questions, threshold={min_score}, llm={'none (extractive proxy + template answers)' if no_llm else llm.models[0]}, workers={workers}")
    t0 = time.perf_counter()
    preps = []
    for q in qs:                                   # retrieval + resolution, no LLM (single thread: SQLite / Qdrant)
        preps.append((naive.prepare(q["text"], R), tg.prepare(q["text"])))
    t1 = time.perf_counter()
    print(f"  retrieval and resolution done in {t1 - t0:.0f}s; calling the LLM ...")

    import hashlib
    import threading
    cache_path = cfg.reports_dir / f"llm_cache_{llm.models[0] if llm else 'none'}.jsonl"
    cache, lock = {}, threading.Lock()
    if cache_path.exists():
        for line in cache_path.read_text(encoding="utf-8").splitlines():
            e = json.loads(line)
            cache[e["key"]] = e

    def ask(prompt):
        key = hashlib.sha256((llm.models[0] + prompt).encode()).hexdigest()
        if key in cache:
            e = cache[key]
            return LLMClient.parse(e["text"]), e["text"], dict(e["meta"], cached=True)
        parsed, raw, meta = llm.generate_json(prompt, 4096)
        if raw is not None and meta.get("ok"):
            with lock, open(cache_path, "a", encoding="utf-8") as fh:
                fh.write(json.dumps(dict(key=key, text=raw, meta=meta)) + "\n")
        return parsed, raw, meta

    def work(i):
        nv, tp = preps[i]
        return ask(nv["prompt"]), ask(tp["prompt"])

    results = []
    skipped = ((None, None, dict(ok=False, skipped=True)), (None, None, dict(ok=False, skipped=True)))
    with ThreadPoolExecutor(workers) as ex:
        for k, r in enumerate((skipped for _ in qs) if no_llm else ex.map(work, range(len(qs))), 1):
            results.append(r)
            if k % 50 == 0:
                print(f"  {k}/{len(qs)} answered ({time.perf_counter() - t1:.0f}s)")
    rows = []
    for q, (nv, tp), ((np_, nraw, nmeta), (tpp, traw, tmeta)) in zip(qs, preps, results):
        nout = naive.extractive(nv) if no_llm else naive.finish(nv, np_, nraw, nmeta)
        raw = nout["answer_value"]
        n_row = dict(answered=raw is not None, value=normalize(raw), blended=len(distinct_values(raw)) > 1, cited=nout["cited"],
                     answer=raw, llm_ok=nout["llm_ok"], parsed_ok=nout["parsed_ok"],
                     api_error=(not nout["llm_ok"]) or (not nout["parsed_ok"]))
        fin = tg.finish(tp, tpp, tmeta)
        res = fin["resolution"]
        t_row = dict(answered=res["status"] in ANSWERED, value=normalize(res["final_value"]), blended=False,
                     cited=[(w["doc_uid"], w["clause_no"]) for w in res["winners"]], status=res["status"], answer=res["final_value"],
                     rule=res["rule_applied"], text=fin["answer"]["text"], fallback=fin["answer"]["synthesizer_fallback"],
                     checks=fin["answer"]["checks"], llm_ok=tmeta.get("ok", False))
        n_row["cat"], t_row["cat"] = judge(q, n_row), judge(q, t_row)
        rows.append(dict(q=q, naive=n_row, truthguard=t_row))
    summ = {s: summarize(rows, s) for s in ("naive", "truthguard")}
    tgs = [r["truthguard"] for r in rows]
    ok = [t for t in tgs if t["llm_ok"]] if not no_llm else []
    summ["truthguard"]["synthesizer"] = dict(
        llm_calls_ok=rate_(len(ok), len(tgs)), answers_from_llm=len(ok),
        fallback_rate_among_successful_calls=rate_(sum(t["fallback"] for t in ok), len(ok)),
        labels_exist=rate_(sum(t["checks"]["labels_exist"] for t in ok), len(ok)),
        value_matches=rate_(sum(t["checks"]["value_matches"] for t in ok), len(ok)),
        note="answers whose LLM call failed use a fixed template; the status and value never depend on the LLM")
    summ["naive"]["llm_answer_parsed"] = None if no_llm else rate_(sum(r["naive"]["parsed_ok"] for r in rows), len(rows))
    summ["naive"]["mode"] = "extractive proxy: value of the top-ranked retrieved clause (no LLM)" if no_llm else "LLM reads the top-5 passages"
    chain = verify_chain(audit.path)
    tampered = audit.path.with_suffix(".tampered.jsonl")
    shutil.copyfile(audit.path, tampered)
    lines = tampered.read_text(encoding="utf-8").splitlines()
    mid = len(lines) // 2
    e = json.loads(lines[mid])
    e["resolution"]["final_value"] = "TAMPERED"
    lines[mid] = json.dumps(e)
    tampered.write_text("\n".join(lines) + "\n", encoding="utf-8")
    tamper = verify_chain(tampered)
    tampered.unlink()
    out = dict(split=split, questions=len(qs), wording="everyday (Gemma-4-paraphrased)", llm=None if no_llm else llm.summary(), llm_models=[] if no_llm else list(llm.models),
               retrieval_resolution_seconds=round(t1 - t0, 1), llm_phase_seconds=round(time.perf_counter() - t1, 1),
               not_covered_threshold=min_score, resolver_policy=tg.resolver.policy,
               audit=dict(chain_valid=chain, tamper_test=dict(modified_line=mid + 1, detected=not tamper["ok"], reported_first_bad_line=tamper["first_bad_line"])),
               metrics=summ, rows=[dict(qid=r["q"]["qid"], scenario=r["q"]["scenario"], expected=r["q"]["exp_text"], expected_status=r["q"]["expected_status"],
                                        naive=dict(answer=r["naive"]["answer"], cat=r["naive"]["cat"]),
                                        truthguard=dict(answer=r["truthguard"]["answer"], status=r["truthguard"]["status"], cat=r["truthguard"]["cat"],
                                                        rule=r["truthguard"]["rule"], text=r["truthguard"]["text"])) for r in rows])
    (cfg.reports_dir / f"answering_eval_{split}{'_nollm' if no_llm else ''}.json").write_text(json.dumps(out, indent=1, default=str), encoding="utf-8")
    R.close()
    for s in ("naive", "truthguard"):
        m = summ[s]
        print(f"[{split}] {s:10s} accuracy={m['accuracy']} answerable_acc={m['answerable_accuracy']} stale={m['stale_or_other_version_rate']} "
              f"blended={m['blended_rate']} confident_wrong={m['confident_wrong_rate_on_unanswerable']} abst_P={m['abstention_precision']} abst_R={m['abstention_recall']} "
              f"cited={m['winning_source_cited']}")
    print("  truthguard status accuracy:", summ["truthguard"]["status_accuracy"], "| synthesizer:", summ["truthguard"]["synthesizer"])
    print("  audit chain:", chain, "| tamper detected:", out["audit"]["tamper_test"])
    print("  llm:", out["llm"])


def rate_(a, b):
    return round(a / b, 4) if b else None


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--phase", choices=["calibrate", "run"], required=True)
    ap.add_argument("--split", default="dev", choices=["dev", "test"])
    ap.add_argument("--model", default="gemini-3.6-flash", help="one pinned LLM for every call, both systems")
    ap.add_argument("--rpm", type=float, default=0, help="client-side LLM requests per minute (0 = unlimited)")
    ap.add_argument("--sample-per-scenario", type=int, default=0,
                    help="LLM-based systems run on the first K questions (by id) of each scenario; 0 = all questions")
    ap.add_argument("--no-llm", action="store_true", help="no LLM: extractive naive proxy + template answers")
    ap.add_argument("--workers", type=int, default=4)
    ap.add_argument("--limit", type=int, default=0)
    ap.add_argument("--corpus", default="corpus")
    a = ap.parse_args()
    cfg = Config()
    if a.phase == "calibrate":
        calibrate(cfg, Path(a.corpus))
    else:
        run(cfg, Path(a.corpus), a.split, a.workers, a.limit, a.model, a.rpm, a.sample_per_scenario, a.no_llm)


if __name__ == "__main__":
    main()
