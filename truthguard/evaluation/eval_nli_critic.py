"""Evaluate the new workflow (Analyze -> Retrieve -> Resolve -> Synthesize -> NLI Critic -> Route -> Finalize).

  python -m truthguard.evaluation.eval_nli_critic --phase nli     --split dev     NLI alone: does it tell different values from equal ones?
  python -m truthguard.evaluation.eval_nli_critic --phase answer  --split dev     the full workflow on the gold questions
  python -m truthguard.evaluation.eval_nli_critic --phase corrupt --split dev     can the Critic catch bad drafts?
  (the same three with --split test, once, after the settings are frozen on dev)

The writer is the rule-based drafter (no LLM quota is needed to run this); the Critic is the same whichever writer produced
the draft. Gemma-written drafts were NOT evaluated here: the key was not available.
"""
from __future__ import annotations

import argparse
import copy
import json
import random
import time
from collections import Counter
from pathlib import Path

from ..answering.chain import TruthGuard
from ..answering.workflow import AnswerWorkflow
from ..config import ROOT, Config
from ..core.values import normalize
from ..nli import get_nli
from ..retrieval.relevance import RelevanceGate
from ..retrieval.search import Retriever
from ..synthesizer.draft import ANSWERED, draft_with_rules, label_sources, render_fact
from .eval_answering import judge, load_questions


def row_from(res: dict) -> dict:
    return dict(answered=res["status"] in ANSWERED, value=normalize(res["final_value"]), blended=False, status=res["status"],
                answer=res["final_value"], rule=res["rule_applied"], api_error=False)


def build(cfg: Config, entail=0.8, contradict=0.8):
    R = Retriever(cfg)
    tg = TruthGuard(cfg, R, None)
    tg.gate = RelevanceGate.from_file(R, cfg.reports_dir / "relevance_calibration.json")
    return R, tg, AnswerWorkflow(tg, get_nli(cfg.nli_model), cfg, entail=entail, contradict=contradict)


# ---------------------------------------------------------------------- A. NLI alone
def eval_nli(cfg: Config, split: str, limit: int, tau: float) -> dict:
    R, tg, wf = build(cfg)
    qs = load_questions(cfg, ROOT / "corpus", split)
    rng = random.Random(7)
    rules_seen, pairs = set(), []
    for q in qs:
        res = tg.prepare(q["text"])["res"]
        rk = res.get("top_rule")
        if not rk or rk in rules_seen:
            continue
        rules_seen.add(rk)
        cl = tg.resolver._clauses(rk)
        for i in range(len(cl)):
            for j in range(len(cl)):
                if i != j and cl[i]["value_text"] and cl[j]["value_text"]:
                    pairs.append((cl[i], cl[j], rk))
    rng.shuffle(pairs)
    pairs = pairs[:limit]
    scores = wf.nli.predict([(a["text"], b["text"]) for a, b, _ in pairs])
    diff = [s for (a, b, _), s in zip(pairs, scores) if normalize(a["value_text"]) != normalize(b["value_text"])]
    same = [s for (a, b, _), s in zip(pairs, scores) if normalize(a["value_text"]) == normalize(b["value_text"])]
    rate = lambda xs, f: round(sum(f(x) for x in xs) / len(xs), 4) if xs else None  # noqa: E731
    out = dict(split=split, threshold=tau, pairs=len(pairs), different_value_pairs=len(diff), same_value_pairs=len(same),
               contradiction_found_when_values_differ=rate(diff, lambda s: s["contradiction"] >= tau),
               contradiction_found_when_values_equal=rate(same, lambda s: s["contradiction"] >= tau),
               entailment_found_when_values_equal=rate(same, lambda s: s["entailment"] >= tau),
               note="premise = one clause of a rule, hypothesis = another clause of the same rule")
    R.close()
    return out


# ---------------------------------------------------------------------- B. full workflow
def eval_answer(cfg: Config, split: str, limit: int) -> dict:
    R, tg, wf = build(cfg)
    qs = load_questions(cfg, ROOT / "corpus", split)[: limit or None]
    rows, changes, secs, turned_away = [], [], [], []
    outcomes, routes = Counter(), Counter()
    for q in qs:
        t = time.perf_counter()
        out = wf.run(q["text"])
        secs.append(time.perf_counter() - t)
        # a question turned away by Analyze never reached the Resolver; score what the Resolver alone would have said
        base = row_from(out["prep"].get("res") or tg.prepare(q["text"])["res"])
        if out["resolution"]["rule_applied"] == "unsupported_question":
            turned_away.append(dict(qid=q["qid"], text=q["text"], expected=q["exp_text"], expected_status=q["expected_status"]))
        fin = row_from(out["resolution"])
        b, f = judge(q, dict(base)), judge(q, dict(fin))
        rows.append(dict(qid=q["qid"], scenario=q["scenario"], expected=q["exp_text"], before=b, after=f, outcome=out["outcome"], status=out["answer"]["status"]))
        outcomes[out["outcome"]] += 1
        for r in out["rounds"]:
            routes[r["route"]] += 1
        if b != f:
            changes.append(dict(qid=q["qid"], text=q["text"], scenario=q["scenario"], expected=q["exp_text"], before=b, after=f, outcome=out["outcome"],
                                issues=[i for r in out["rounds"] for i in r["issues"]][:3], final_status=out["answer"]["status"]))
    n = len(rows)
    good = ("correct", "correct_abstain")
    acc = lambda k: round(sum(r[k] in good for r in rows) / n, 4)  # noqa: E731
    secs.sort()
    out = dict(split=split, questions=n, accuracy_resolver_and_gate=acc("before"), accuracy_full_workflow=acc("after"),
               categories_before=dict(Counter(r["before"] for r in rows)), categories_after=dict(Counter(r["after"] for r in rows)),
               outcomes=dict(outcomes), critic_routes=dict(routes), changed=len(changes),
               turned_correct_into_wrong_or_escalated=sum(1 for c in changes if c["before"] in good and c["after"] not in good),
               turned_wrong_into_correct=sum(1 for c in changes if c["before"] not in good and c["after"] in good),
               seconds_per_question=dict(median=round(secs[n // 2], 2), p95=round(secs[int(0.95 * n) - 1], 2)),
               turned_away_as_unsupported=turned_away, changes=changes[:40])
    R.close()
    return out


# ---------------------------------------------------------------------- C. can the Critic catch bad drafts?
def corruptions(draft: dict, labels: dict, rule: dict, res: dict) -> dict:
    out = {}
    facts = [i for i, c in enumerate(draft["claims"]) if c["kind"] == "fact" and c.get("role") == "applies"]
    rulings = [i for i, c in enumerate(draft["claims"]) if c["kind"] == "ruling"]
    others = [k for k, v in labels.items() if v["role"] != "applies"]
    if not facts:
        return out
    f = facts[0]
    if others and labels[others[0]]["value"] != labels["S1"]["value"]:
        d = copy.deepcopy(draft)
        d["claims"][f]["text"] = render_fact(rule, labels[others[0]]["value"])          # states the old value, still cites the new source
        out["wrong_value"] = d
        d = copy.deepcopy(draft)
        d["claims"][f]["cites"] = [others[0]]                                           # says the new value, cites the old source
        out["wrong_source"] = d
        d = copy.deepcopy(draft)
        d["claims"][f]["text"] = render_fact(rule, labels[others[0]]["value"])
        d["claims"][f]["cites"] = [others[0]]                                           # presents the old (set-aside) value as the one that applies
        out["stale_as_current"] = d
        if rulings:
            d = copy.deepcopy(draft)
            d["claims"][rulings[0]]["prevails"], d["claims"][rulings[0]]["superseded"] = [others[0]], ["S1"]
            out["wrong_ruling"] = d
    d = copy.deepcopy(draft)
    d["claims"][f]["cites"] = ["S9"]
    out["fake_citation"] = d
    d = copy.deepcopy(draft)
    d["claims"][f]["cites"] = []
    out["uncited"] = d
    d = copy.deepcopy(draft)
    d["claims"].append(dict(id="C99", kind="fact", role="applies", text=f"The {rule['topic']} for {rule['subject']} also applies to contractors and visitors.", cites=["S1"]))
    out["unsupported_extra_claim"] = d
    if others and labels[others[0]]["value"] != labels["S1"]["value"]:
        d = copy.deepcopy(draft)
        d["claims"][f]["text"] = f"The {rule['topic']} for {rule['subject']} is {labels['S1']['value']} or {labels[others[0]]['value']}."
        out["blended_values"] = d
    return out


def eval_corrupt(cfg: Config, split: str, limit: int) -> dict:
    R, tg, wf = build(cfg)
    qs = load_questions(cfg, ROOT / "corpus", split)
    caught, total, clean_pass, clean_total, secs = Counter(), Counter(), 0, 0, []
    by_check: dict = {}
    misses = []
    for q in qs:
        if limit and clean_total >= limit:
            break
        prep = tg.prepare(q["text"])
        res = prep["res"]
        if res["status"] not in ANSWERED:
            continue
        labels = label_sources(res)
        rule = dict(tg.resolver.rules[res["top_rule"]], rule_key=res["top_rule"])
        draft = draft_with_rules(res, labels, rule)
        clean_total += 1
        t = time.perf_counter()
        clean_pass += wf.verify_draft(q["text"], prep, draft, labels, res)["route"] == "pass"
        secs.append(time.perf_counter() - t)
        for name, bad in corruptions(draft, labels, rule, res).items():
            total[name] += 1
            r = wf.verify_draft(q["text"], prep, bad, labels, res)
            if r["route"] != "pass":
                caught[name] += 1
                codes = {x["code"] for c in r["claims"] for x in c["reasons"]} or {"cross_check/judge"}
                for code in codes:
                    by_check.setdefault(name, Counter())[code] += 1
            elif len(misses) < 12:
                misses.append(dict(kind=name, qid=q["qid"], claim=[c["text"] for c in bad["claims"]][:3]))
    out = dict(split=split, clean_drafts=clean_total, clean_drafts_passed=clean_pass,
               false_rejection_rate=round(1 - clean_pass / clean_total, 4) if clean_total else None,
               detection={k: dict(drafts=total[k], caught=caught[k], rate=round(caught[k] / total[k], 4)) for k in total},
               overall_detection=round(sum(caught.values()) / sum(total.values()), 4) if total else None,
               which_check_flagged={k: dict(v) for k, v in by_check.items()},
               critic_seconds_per_draft=round(sum(secs) / len(secs), 2) if secs else None, missed_examples=misses)
    R.close()
    return out


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--phase", choices=["nli", "answer", "corrupt"], required=True)
    ap.add_argument("--split", choices=["dev", "test"], default="dev")
    ap.add_argument("--limit", type=int, default=0)
    ap.add_argument("--tau", type=float, default=0.8)
    a = ap.parse_args()
    cfg = Config()
    res = {"nli": lambda: eval_nli(cfg, a.split, a.limit or 400, a.tau), "answer": lambda: eval_answer(cfg, a.split, a.limit),
           "corrupt": lambda: eval_corrupt(cfg, a.split, a.limit)}[a.phase]()
    cfg.reports_dir.mkdir(parents=True, exist_ok=True)
    (cfg.reports_dir / f"nli_critic_{a.phase}_{a.split}.json").write_text(json.dumps(res, indent=1), encoding="utf-8")
    print(json.dumps({k: v for k, v in res.items() if k not in ("changes", "missed_examples")}, indent=1))


if __name__ == "__main__":
    main()
