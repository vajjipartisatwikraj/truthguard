"""Choose and score the relevance gate (retrieval/relevance.py).

  python -m truthguard.evaluation.eval_relevance --phase features --split dev     # compute signals once, cache them
  python -m truthguard.evaluation.eval_relevance --phase tune                      # choose thresholds on dev only
  python -m truthguard.evaluation.eval_relevance --phase features --split test
  python -m truthguard.evaluation.eval_relevance --phase run                       # score the frozen gate on test, once

Rule written before the results are seen: pick the thresholds that reject the most out-of-scope questions while keeping at
least 98% of the in-scope questions (those whose expected status is not NOT_COVERED) on the dev split.
Out of scope = the gold questions expected to be NOT_COVERED plus the hand-written ones in oos_questions.py.
"""
from __future__ import annotations

import argparse
import itertools
import json
from pathlib import Path

import numpy as np

from ..answering.chain import TruthGuard
from ..config import ROOT, Config
from ..retrieval.relevance import RelevanceGate  # noqa: F401  (features come from the same class the app uses)
from ..retrieval.search import Retriever
from . import oos_questions
from .eval_answering import load_questions

KEEP_AT_LEAST = 0.98


def features(cfg: Config, split: str) -> list:
    R = Retriever(cfg)
    tg = TruthGuard(cfg, R, None, min_score=None)
    gate = RelevanceGate(R, {})
    rows = []
    items = [(q["qid"], q["text"], q["expected_status"]) for q in load_questions(cfg, ROOT / "corpus", split)]
    items += [(f"OOS-{split}-{i}", t, "OUT_OF_SCOPE") for i, t in enumerate(getattr(oos_questions, split.upper()))]
    for qid, text, exp in items:
        prep = tg.prepare(text)
        top, ce = (prep["rules"][0] if prep["rules"] else (None, None))
        f = gate.features(text, top, ce) if top else dict(topic=None, topic_cosine=None, lexical=None, ce=None)
        rows.append(dict(qid=qid, text=text, expected=exp, top_rule=top, **f))
    R.close()
    return rows


SIGNALS = ("topic_cosine", "lexical", "ce")


def vec(row: dict) -> list:
    ce = row.get("ce")
    return [row.get("topic_cosine") or 0.0, row.get("lexical") or 0.0, float(np.clip(ce if ce is not None else -10.0, -10.0, 8.0))]


def fit(rows: list) -> dict:
    """Logistic regression (L2) on the three signals; label 1 = the question should be answered."""
    X = np.array([vec(r) for r in rows])
    y = np.array([0.0 if r["expected"] in ("NOT_COVERED", "OUT_OF_SCOPE") else 1.0 for r in rows])
    mean, std = X.mean(0), X.std(0) + 1e-9
    Z = np.hstack([(X - mean) / std, np.ones((len(X), 1))])
    w = np.zeros(Z.shape[1])
    for _ in range(50):                                   # Newton steps
        p = 1 / (1 + np.exp(-Z @ w))
        g = Z.T @ (p - y) + 1.0 * np.r_[w[:-1], 0]
        H = (Z.T * (p * (1 - p))) @ Z + 1.0 * np.diag([1, 1, 1, 0])
        w -= np.linalg.solve(H, g)
    return dict(mean=mean.tolist(), std=std.tolist(), w=w.tolist())


def prob(model: dict, row: dict) -> float:
    z = (np.array(vec(row)) - model["mean"]) / model["std"]
    return float(1 / (1 + np.exp(-(z @ np.array(model["w"][:-1]) + model["w"][-1]))))


def passes(row: dict, th: dict) -> bool:
    return prob(th["model"], row) >= th["min_prob"]


def score(rows: list, th: dict) -> dict:
    keep = [r for r in rows if r["expected"] not in ("NOT_COVERED", "OUT_OF_SCOPE")]
    rej = [r for r in rows if r["expected"] in ("NOT_COVERED", "OUT_OF_SCOPE")]
    kept = sum(passes(r, th) for r in keep)
    rejected = sum(not passes(r, th) for r in rej)
    return dict(in_scope=len(keep), kept=kept, keep_rate=kept / len(keep), out_of_scope=len(rej), rejected=rejected, reject_rate=rejected / len(rej))


def pick_threshold(model: dict, rows: list) -> float:
    """Highest probability cut that still keeps KEEP_AT_LEAST of the in-scope rows."""
    keep = sorted(prob(model, r) for r in rows if r["expected"] not in ("NOT_COVERED", "OUT_OF_SCOPE"))
    return float(keep[int(np.floor((1 - KEEP_AT_LEAST) * len(keep)))])


def tune(rows: list) -> dict:
    model = fit(rows)
    th = dict(model=model, min_prob=pick_threshold(model, rows))
    # honest estimate: five folds, fit and choose the cut on four, score on the fifth
    folds = []
    for k in range(5):
        tr = [r for i, r in enumerate(rows) if i % 5 != k]
        te = [r for i, r in enumerate(rows) if i % 5 == k]
        m = fit(tr)
        folds.append(score(te, dict(model=m, min_prob=pick_threshold(m, tr))))
    cv = dict(keep_rate=float(np.mean([f["keep_rate"] for f in folds])), reject_rate=float(np.mean([f["reject_rate"] for f in folds])))
    return dict(thresholds=th, dev=score(rows, th), dev_cross_validated=cv, keep_at_least=KEEP_AT_LEAST)

def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--phase", choices=["features", "tune", "run"], required=True)
    ap.add_argument("--split", choices=["dev", "test"], default="dev")
    a = ap.parse_args()
    cfg = Config()
    out = cfg.reports_dir
    if a.phase == "features":
        rows = features(cfg, a.split)
        (out / f"relevance_features_{a.split}.json").write_text(json.dumps(rows, indent=1), encoding="utf-8")
        print(f"{len(rows)} questions cached for {a.split}")
    elif a.phase == "tune":
        rows = json.loads((out / "relevance_features_dev.json").read_text(encoding="utf-8"))
        res = tune(rows)
        if not res:
            print("no threshold keeps 98% of in-scope questions on dev; the gate stays off")
            return
        res["split"] = "dev"
        (out / "relevance_calibration.json").write_text(json.dumps(res, indent=1), encoding="utf-8")
        print(json.dumps(res, indent=1))
    else:
        cal = json.loads((out / "relevance_calibration.json").read_text(encoding="utf-8"))
        rows = json.loads((out / "relevance_features_test.json").read_text(encoding="utf-8"))
        th = cal["thresholds"]
        res = dict(
            test_all=score(rows, th),
            test_gold_questions_only=score([r for r in rows if r["expected"] != "OUT_OF_SCOPE"], th),
            test_in_scope_vs_hand_written_oos=score([r for r in rows if r["expected"] != "NOT_COVERED"], th))
        (out / "relevance_eval_test.json").write_text(json.dumps(res, indent=1), encoding="utf-8")
        print(json.dumps(res, indent=1))


if __name__ == "__main__":
    main()
