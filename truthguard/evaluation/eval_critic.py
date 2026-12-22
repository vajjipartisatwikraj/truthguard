"""Evaluate the Critic: (1) TruthGuard with vs without the Critic, (2) the Critic on corrupted drafts.

  --phase calibrate        dev only. Picks the Critic's margin by the rule below, and checks whether the
                           'insufficient evidence' signal is usable (rule fixed in advance).
  --phase run --split dev  end-to-end with the Critic on dev
  --phase run --split test end-to-end with the Critic on test (once, last)

Selection rule (written before any Critic result was seen): among margins 0..4, choose the one with the highest dev
accuracy of TruthGuard+Critic; ties go to the larger margin (more conservative). The 'insufficient' threshold is used
only if the dev AUC of the agreement signal for telling not-covered questions apart is at least 0.85 (the same rule
as for the Resolver's confidence threshold); otherwise it is off. Scope-exception overlap is fixed at 0.6, not tuned.

Amendment, made on dev evidence before the test split was touched: the ranker-vote alignment check lowered dev accuracy
at every margin (93.1% -> 92.0-92.6%; it fixed 1-3 questions and broke 3-5, always where the cross-encoder was right and the
other rankers were wrong). So the shipped Critic has that check OFF (margin = infinity) and keeps the exception check, which
fixed 1 and broke 0 on dev. This is recorded in critic_calibration.json as 'shipped'.

No LLM is used anywhere: the Resolver and the Critic are deterministic, and answers use the fixed template.
"""
from __future__ import annotations

import argparse
import json
from collections import Counter
from pathlib import Path

from ..critic import Critic
from ..audit import AuditLog, verify_chain
from ..answering.chain import TruthGuard
from ..core.values import NONE, normalize
from ..config import Config
from ..retrieval.search import Retriever
from .eval_answering import ANSWERED, auc_low_is_positive, judge, load_questions, summarize

MARGINS = (0, 1, 2, 3, 4)
GOOD = ("correct", "correct_abstain")


def row_from(res: dict) -> dict:
    return dict(answered=res["status"] in ANSWERED, value=normalize(res["final_value"]), blended=False,
                cited=[(w["doc_uid"], w["clause_no"]) for w in res["winners"]], status=res["status"], answer=res["final_value"],
                rule=res["rule_applied"], api_error=False)


def prepare_all(cfg: Config, corpus: Path, split: str, limit: int = 0):
    R = Retriever(cfg)
    min_score = None
    cal = cfg.reports_dir / "answering_calibration.json"
    if cal.exists():
        min_score = json.loads(cal.read_text(encoding="utf-8"))["threshold_used"]
    tg = TruthGuard(cfg, R, None, min_score=min_score)
    qs = load_questions(cfg, corpus, split)[: limit or None]
    return R, tg, qs, [tg.prepare(q["text"]) for q in qs]


def score_rows(qs, results) -> dict:
    rows = []
    for q, res in zip(qs, results):
        r = row_from(res)
        r["cat"] = judge(q, r)
        rows.append(dict(q=q, critic=r))
    return summarize(rows, "critic")


def calibrate(cfg: Config, corpus: Path):
    R, tg, qs, preps = prepare_all(cfg, corpus, "dev")
    base_cats = [judge(q, row_from(p["res"])) for q, p in zip(qs, preps)]
    base_acc = sum(c in GOOD for c in base_cats) / len(qs)
    grid = []
    for m in MARGINS:
        critic = Critic(tg.resolver, margin=m)
        cats = [judge(q, row_from(critic.review(q["text"], p)["res"])) for q, p in zip(qs, preps)]
        fixed = sum(b not in GOOD and c in GOOD for b, c in zip(base_cats, cats))
        broke = sum(b in GOOD and c not in GOOD for b, c in zip(base_cats, cats))
        grid.append(dict(margin=m, accuracy=round(sum(c in GOOD for c in cats) / len(qs), 4), fixed=fixed, broken=broke))
    best = max(grid, key=lambda g: (g["accuracy"], g["margin"]))
    critic = Critic(tg.resolver, margin=best["margin"])
    pos, neg = [], []
    for q, p in zip(qs, preps):
        a = critic.alignment(p["rankings"], p["res"].get("top_rule")) if p.get("rankings") and p["res"].get("top_rule") else None
        if a and a["agreement"] is not None:
            (pos if q["expected_status"] == "NOT_COVERED" else neg).append(a["agreement"])
    auc = auc_low_is_positive(pos, neg)
    thr = None
    if auc is not None and auc >= 0.85 and pos and neg:
        cand = sorted(set(pos + neg))
        scored = [(sum(x <= t for x in pos) / len(pos) + sum(x > t for x in neg) / len(neg), t) for t in cand]
        thr = max(scored)[1]
    exc_only = Critic(tg.resolver, scope_overlap=0.6)                    # alignment off
    cats = [judge(q, row_from(exc_only.review(q["text"], p)["res"])) for q, p in zip(qs, preps)]
    shipped = dict(alignment_check="off", margin=None, scope_exception_check="on (overlap 0.6)",
                   accuracy=round(sum(c in GOOD for c in cats) / len(qs), 4),
                   fixed=sum(b not in GOOD and c in GOOD for b, c in zip(base_cats, cats)),
                   broken=sum(b in GOOD and c not in GOOD for b, c in zip(base_cats, cats)))
    out = dict(split="dev", questions=len(qs), accuracy_without_critic=round(base_acc, 4), margin_grid=grid, margin_selected_by_rule=best["margin"],
               rule="highest dev accuracy; ties to the larger margin", shipped=shipped,
               why_alignment_is_off="every margin lowered dev accuracy; see the amendment note in eval_critic.py",
               insufficient=dict(not_covered_examples=len(pos), others=len(neg), auc=auc,
               threshold_used=thr, rule="used only if dev AUC >= 0.85"), scope_overlap=0.6)
    (cfg.reports_dir / "critic_calibration.json").write_text(json.dumps(out, indent=1), encoding="utf-8")
    R.close()
    print(json.dumps(out, indent=1))


def fmt_value(num: float, unit: str) -> str:
    n = f"{num:g}"
    return {"usd": f"USD {n}", "percent": f"{n}%", "days": f"{n} calendar days", "business_days": f"{n} business days"}.get(unit, f"{n} {unit}")


def corrupt(tg: TruthGuard, critic: Critic, prep: dict):
    """Build a correct draft and five corrupted ones from a correctly answered question."""
    res = prep["res"]
    wins = [w["chunk_id"] for w in res["winners"]]
    val = res["final_value"]
    out = {"correct": dict(value=val, cited=wins)}
    if val and val != NONE:
        num, unit = normalize(val)
        out["wrong_value"] = dict(value=fmt_value(num * 2, unit), cited=wins)
        other_unit = {"days": "business_days", "business_days": "days", "hours": "minutes", "minutes": "hours",
                      "months": "weeks", "weeks": "months", "kg": "hours", "usd": "percent", "percent": "usd"}.get(unit)
        if other_unit:
            out["wrong_unit"] = dict(value=fmt_value(num, other_unit), cited=wins)
    out["fake_citation"] = dict(value=val, cited=["D-000000000000:c9.9"])
    stale = [o for o in res["others"] if o["value"] != (res["winners"][0]["value"] if res["winners"] else None) and o.get("chunk_id")]
    if stale:
        out["stale_source"] = dict(value=stale[0]["value"], cited=[stale[0]["chunk_id"]])
    top_group = critic._grp(res.get("top_rule"))
    for rk, _ in prep["rules"][1:]:
        if critic._grp(rk) != top_group:
            cl = tg.resolver._clauses(rk)
            if cl:
                out["wrong_rule"] = dict(value=cl[0]["value_text"], cited=[cl[0]["chunk_id"]])
                break
    return out


def run(cfg: Config, corpus: Path, split: str):
    cal = json.loads((cfg.reports_dir / "critic_calibration.json").read_text(encoding="utf-8"))
    R, tg, qs, preps = prepare_all(cfg, corpus, split)
    critic = Critic(tg.resolver, insufficient_threshold=cal["insufficient"]["threshold_used"], scope_overlap=cal["scope_overlap"])   # alignment off
    audit = AuditLog(cfg.data_dir / "audit" / f"passports_{split}_critic.jsonl", reset=True)
    tgc = TruthGuard(cfg, R, audit, min_score=tg.min_score, llm_label="none (template answers)")
    base_rows, crit_rows, verdicts, changes = [], [], Counter(), []
    for q, p in zip(qs, preps):
        b = row_from(p["res"])
        b["cat"] = judge(q, b)
        rv = critic.review(q["text"], p)
        c = row_from(rv["res"])
        c["cat"] = judge(q, c)
        tgc.finish(tgc.apply_review(p, rv), None, dict(ok=False, skipped=True))
        base_rows.append(dict(q=q, truthguard=b))
        crit_rows.append(dict(q=q, truthguard_critic=c))
        for t in rv["trace"]:
            verdicts[t["verdict"]] += 1
        if b["cat"] != c["cat"]:
            changes.append(dict(qid=q["qid"], scenario=q["scenario"], expected=q["exp_text"], before=b["answer"], after=c["answer"],
                                before_cat=b["cat"], after_cat=c["cat"], verdicts=[t["verdict"] for t in rv["trace"]]))
    rows = [dict(q=a["q"], truthguard=a["truthguard"], truthguard_critic=b["truthguard_critic"]) for a, b in zip(base_rows, crit_rows)]
    m0, m1 = summarize(rows, "truthguard"), summarize(rows, "truthguard_critic")
    for m in (m0, m1):                                      # status accuracy for both, computed the same way
        sysname = "truthguard" if m is m0 else "truthguard_critic"
        m["status_accuracy"] = round(sum(r["q"]["expected_status"] == r[sysname]["status"] for r in rows) / len(rows), 4)
    fixed = [c for c in changes if c["before_cat"] not in GOOD and c["after_cat"] in GOOD]
    broke = [c for c in changes if c["before_cat"] in GOOD and c["after_cat"] not in GOOD]
    # corrupted drafts
    stats = {}
    for q, p, r in zip(qs, preps, base_rows):
        if r["truthguard"]["cat"] != "correct" or not p["res"]["winners"]:
            continue
        for kind, draft in corrupt(tg, critic, p).items():
            d = critic.check_draft(q["text"], p, draft)
            s = stats.setdefault(kind, dict(n=0, rejected=0, issues=Counter()))
            s["n"] += 1
            s["rejected"] += d["verdict"] == "REJECTED"
            s["issues"].update(d["issues"])
    draft_test = {k: dict(n=v["n"], flagged=v["rejected"], rate=round(v["rejected"] / v["n"], 4), issues=dict(v["issues"])) for k, v in stats.items()}
    chain = verify_chain(audit.path)
    out = dict(split=split, questions=len(qs), llm_used=False, critic=dict(alignment_check="off", insufficient_threshold=critic.insufficient_threshold,
               scope_overlap=critic.scope_overlap, max_rounds=critic.max_rounds), verdict_counts=dict(verdicts),
               without_critic=m0, with_critic=m1, fixed=fixed, broken=broke, corrupted_draft_test=draft_test, audit_chain=chain)
    (cfg.reports_dir / f"critic_eval_{split}.json").write_text(json.dumps(out, indent=1, default=str), encoding="utf-8")
    R.close()
    for name, m in (("without critic", m0), ("with critic", m1)):
        print(f"[{split}] {name:15s} accuracy={m['accuracy']} answerable={m['answerable_accuracy']} stale={m['stale_or_other_version_rate']} "
              f"confident_wrong={m['confident_wrong_rate_on_unanswerable']} abst_P={m['abstention_precision']} abst_R={m['abstention_recall']} status_acc={m.get('status_accuracy')}")
    print(f"  fixed {len(fixed)} | broken {len(broke)} | verdicts {dict(verdicts)}")
    print("  corrupted drafts flagged:", {k: f"{v['flagged']}/{v['n']}" for k, v in draft_test.items()})
    print("  audit chain:", chain)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--phase", choices=["calibrate", "run"], required=True)
    ap.add_argument("--split", default="dev", choices=["dev", "test"])
    ap.add_argument("--corpus", default="corpus")
    a = ap.parse_args()
    cfg = Config()
    (calibrate if a.phase == "calibrate" else lambda c, p: run(c, p, a.split))(cfg, Path(a.corpus))


if __name__ == "__main__":
    main()
