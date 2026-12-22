"""Build two PDFs (detailed and summary) for the answering experiment: naive RAG proxy vs the TruthGuard chain.

Usage: python -m truthguard.evaluation.reports.answering_report
Inputs : data/reports/answering_eval_{dev,test}_nollm.json, answering_calibration.json, retrieval_eval.json,
         INVALID_answering_dev_llm_quota_failures.json, data/audit/passports_test.jsonl, corpus/answer_key
Outputs: reports/TruthGuard_Answering_Report_Detailed.pdf, reports/TruthGuard_Answering_Report_Summary.pdf,
         reports/answering_report.json
"""
from __future__ import annotations

import json
import sqlite3
from collections import Counter, defaultdict
from datetime import datetime, timezone
from pathlib import Path

from reportlab.graphics.charts.barcharts import HorizontalBarChart
from reportlab.graphics.shapes import Drawing, String
from reportlab.lib import colors
from reportlab.lib.pagesizes import A4
from reportlab.lib.styles import ParagraphStyle
from reportlab.platypus import CondPageBreak, KeepTogether, Paragraph, SimpleDocTemplate

from ...config import Config, ROOT
from .pdf import NAVY, SERIES, Doc, load, pct

CORRECT = ("correct", "correct_abstain")
# Recorded from console output while the LLM runs were attempted (the result file of that run was later overwritten by a probe run).
INVALID_RUN = dict(calls=350, failed=268, model="gemini-3.5-flash-lite")
PROBES = [dict(model="gemini-3.6-flash", questions=12, calls=24, failed=18, mean_latency_s=58.1),
          dict(model="gemini-3-flash-preview", questions=12, calls=24, failed=18, workers=3),
          dict(model="gemini-3-flash-preview", questions=12, calls=24, failed=23, requests_per_minute=10)]
CAT_LABEL = {"correct": "correct value", "correct_abstain": "correctly did not answer", "other_version": "answered with another version's value",
             "wrong_other": "answered with an unrelated value", "abstained_wrong": "did not answer but should have",
             "confident_wrong": "answered when it should not have", "blended": "mixed several values"}
SYSTEMS = (("naive", "Naive RAG (proxy)"), ("truthguard", "TruthGuard"))
DECISIONS = [
    ("A document explicitly replaces, amends, withdraws or temporarily overrides another", "The explicit link wins, whatever the authority"),
    ("A newer FAQ or circular without a link contradicts a policy", "Authority gate: the higher-authority policy wins (configurable to date-first)"),
    ("Two versions of equal authority", "The later effective date wins; the effective date is used, not the issue date"),
    ("Draft, not yet effective, or expired", "Filtered out before any comparison"),
    ("Same date and authority, an unknown date, or documents that supersede each other", "Unresolved: escalated to a person, no answer given"),
    ("Same rule for different regions", "Treated as separate rules; no region in the question gives a clarification request"),
    ("A clause with an exception for a named group", "The exception value is used only if the question names the group"),
    ("Clause withdrawn with no replacement", "Answer is 'no rule in force'"),
]
SCENARIO_NOTE = ("scope_trap", "not_covered")


def mapping_keys(cfg: Config, corpus: Path):
    """true rule key -> set of predicted rule keys, to tell routing errors from decision errors."""
    truth = json.loads((corpus / "answer_key" / "documents.json").read_text(encoding="utf-8"))
    db = sqlite3.connect(str(cfg.db_path))
    db.row_factory = sqlite3.Row
    f2t = {f["filename"]: d for d in truth for f in d["files"]}
    uid_doc = {r["doc_uid"]: f2t[r["filename"]] for r in db.execute("SELECT doc_uid, filename FROM documents WHERE near_dup_of IS NULL") if r["filename"] in f2t}
    true_by = {(d["doc_id"], c["clause_no"]): c["rule_key"] for d in truth for c in d["clauses"]}
    m = defaultdict(set)
    for r in db.execute("SELECT doc_uid, clause_no, rule_key FROM chunks WHERE kind='clause' AND rule_key IS NOT NULL"):
        d = uid_doc.get(r["doc_uid"])
        if d and (d["doc_id"], r["clause_no"]) in true_by:
            m[true_by[(d["doc_id"], r["clause_no"])]].add(r["rule_key"])
    db.close()
    return m


def error_analysis(cfg: Config, corpus: Path, split: str, res: dict) -> dict:
    gold = {json.loads(l)["qid"]: json.loads(l) for l in (corpus / "answer_key" / "gold_questions.jsonl").read_text(encoding="utf-8").splitlines()}
    pass_path = cfg.data_dir / "audit" / f"passports_{split}.jsonl"
    passports = [json.loads(l) for l in pass_path.read_text(encoding="utf-8").splitlines()]
    m = mapping_keys(cfg, corpus)
    kinds, detail = Counter(), []
    for row, p in zip(res["rows"], passports):
        if row["truthguard"]["cat"] in CORRECT:
            continue
        base = gold[row["qid"]]["rule_key"]
        gold_pred = set().union(*[v for k, v in m.items() if k == base or k.startswith(base + ".")] or [set()])
        routed = p["retrieval"]["routed_rules"]
        top = routed[0]["rule_key"] if routed else None
        if not gold_pred:
            kind = "not-covered question (no rule exists to find)"
        elif top not in gold_pred:
            kind = "wrong rule routed"
        else:
            kind = "right rule found, wrong decision"
        kinds[kind] += 1
        d = dict(qid=row["qid"], scenario=row["scenario"], kind=kind, expected=row["expected"], expected_status=row["expected_status"],
                 got=row["truthguard"]["answer"], got_status=row["truthguard"]["status"], rule=row["truthguard"]["rule"])
        if kind == "right rule found, wrong decision" and p["resolution"]["winners"]:
            import sqlite3 as _sq
            db = _sq.connect(str(cfg.db_path))
            ex = db.execute("SELECT exception FROM chunks WHERE chunk_id=?", (p["resolution"]["winners"][0]["chunk_id"],)).fetchone()
            db.close()
            grp = json.loads(ex[0])["group"] if ex and ex[0] else None
            d["exception_group"] = grp
            d["question_names_group"] = bool(grp and grp.lower() in p["question"].lower())
        detail.append(d)
    return dict(counts=dict(kinds), detail=detail)


class Rpt(Doc):
    def hbar(self, cats, series, title, width=500, height=430):
        d = Drawing(width, height)
        bc = HorizontalBarChart()
        bc.x, bc.y, bc.width, bc.height = 150, 28, width - 185, height - 62
        bc.data = list(series.values())
        bc.categoryAxis.categoryNames = cats
        bc.categoryAxis.reverseDirection = 1
        bc.categoryAxis.labels.fontSize = 6.5
        bc.valueAxis.labels.fontSize = 6.5
        bc.valueAxis.valueMin, bc.valueAxis.valueMax = 0, 100
        bc.barLabelFormat = "%.0f"
        bc.barLabels.fontSize = 5.5
        bc.barLabels.nudge = 7
        bc.groupSpacing = 3
        for i in range(len(series)):
            bc.bars[i].fillColor = SERIES[(i + 1) % len(SERIES)] if i else SERIES[0]
        d.add(bc)
        d.add(String(width / 2, height - 12, title, fontSize=8.5, textAnchor="middle", fillColor=NAVY))
        for i, name in enumerate(series):
            d.add(String(width - 150 + i * 75, 10, name, fontSize=7, fillColor=SERIES[(i + 1) % len(SERIES)] if i else SERIES[0]))
        self.story.append(KeepTogether([d]))
        self.sp(4)


def headline(A: dict, W: float, D: Rpt):
    rows = [["Metric", "Naive dev", "TruthGuard dev", "Naive test", "TruthGuard test"]]
    spec = [("Accuracy (all questions)", "accuracy"), ("Correct value, answerable questions", "answerable_accuracy"),
            ("Answered with another version's value (conflict questions)", "stale_or_other_version_rate"),
            ("Winning source cited", "winning_source_cited"), ("Answered when it should abstain *", "confident_wrong_rate_on_unanswerable"),
            ("Abstention precision", "abstention_precision"), ("Abstention recall", "abstention_recall"), ("Status accuracy (5 statuses)", "status_accuracy")]
    for label, key in spec:
        r = [label]
        for s in ("dev", "test"):
            for sysname, _ in SYSTEMS:
                v = A[s]["metrics"][sysname].get(key)
                r.append("n/a" if v is None else pct(v))
        rows.append(r)
    D.table(rows, [W - 4 * 72, 72, 72, 72, 72],
            note="* The naive proxy never abstains by construction, so its 100% here is not a measurement of an LLM. No LLM was used for any number in this report.")


def main():
    cfg = Config()
    rd, corpus = cfg.reports_dir, ROOT / "corpus"
    A = {s: load(rd / f"answering_eval_{s}_nollm.json") for s in ("dev", "test")}
    CAL, RET = load(rd / "answering_calibration.json"), load(rd / "retrieval_eval.json")
    EA = {s: error_analysis(cfg, corpus, s, A[s]) for s in ("dev", "test")}
    now = datetime.now(timezone.utc).strftime("%Y-%m-%d %H:%M UTC")
    W = A4[0] - 72
    T, Dv = A["test"]["metrics"], A["dev"]["metrics"]
    chosen = RET["chosen"]["config"]
    ret_test = RET["by_split"]["test"]["paraphrase"]["chosen"]

    # ------------------------------------------------------------------ JSON
    out = ROOT / "reports"
    out.mkdir(exist_ok=True)
    (out / "answering_report.json").write_text(json.dumps(dict(
        generated_at=now, wording="everyday (Gemma-4-paraphrased) questions", llm_used_for_results=False,
        naive_baseline="extractive proxy: value of the top-ranked retrieved clause (no LLM)",
        metrics={s: A[s]["metrics"] for s in ("dev", "test")}, error_analysis=EA, calibration=CAL,
        audit={s: A[s]["audit"] for s in ("dev", "test")}, retrieval_config=chosen,
        timings={s: dict(questions=A[s]["questions"], retrieval_and_resolution_seconds=A[s]["retrieval_resolution_seconds"]) for s in ("dev", "test")},
        invalid_llm_run=dict(calls=INVALID_RUN["calls"], failed=INVALID_RUN["failed"], model=INVALID_RUN["model"],
                             note="recorded from console output; excluded from all results (daily quota exhausted)"),
        llm_probe_runs=PROBES), indent=1), encoding="utf-8")

    def new_doc(title):
        D = Rpt()
        st = D.story
        st.append(Paragraph("TruthGuard", ParagraphStyle("t0", fontSize=12, textColor=colors.HexColor("#666666"))))
        st.append(Paragraph(title, ParagraphStyle("t1", fontSize=22, leading=26, textColor=NAVY, spaceAfter=3)))
        st.append(Paragraph(f"Naive RAG compared with the TruthGuard chain (retriever, resolver, status, passport). Generated {now}. "
                            f"Questions: everyday-wording versions of the {A['dev']['questions'] + A['test']['questions']} gold questions "
                            f"(dev {A['dev']['questions']}, test {A['test']['questions']}).",
                            ParagraphStyle("t2", fontSize=8.5, leading=11, textColor=colors.HexColor("#444444"), spaceAfter=8)))
        return D

    def page_footer(canvas, doc):
        canvas.saveState()
        canvas.setFont("Helvetica", 7)
        canvas.setFillColor(colors.HexColor("#666666"))
        canvas.drawString(36, 22, "TruthGuard - Answering report (naive RAG vs TruthGuard)")
        canvas.drawRightString(A4[0] - 36, 22, f"Page {doc.page}")
        canvas.restoreState()

    def save(D, name):
        SimpleDocTemplate(str(out / name), pagesize=A4, leftMargin=36, rightMargin=36, topMargin=34, bottomMargin=40,
                          title=name, author="TruthGuard").build(D.story, onFirstPage=page_footer, onLaterPages=page_footer)
        print("wrote", out / name)

    findings = [
        f"On the held-out test split TruthGuard answers correctly for {pct(T['truthguard']['accuracy'])} of questions, against {pct(T['naive']['accuracy'])} for the naive proxy "
        f"(dev: {pct(Dv['truthguard']['accuracy'])} vs {pct(Dv['naive']['accuracy'])}).",
        f"When versions of a rule conflict, the naive proxy gives another version's value {pct(T['naive']['stale_or_other_version_rate'], 0)} of the time (test); TruthGuard never did (0%).",
        f"TruthGuard abstains correctly on {pct(T['truthguard']['abstention_recall'], 0)} of questions that should not be answered (precision {pct(T['truthguard']['abstention_precision'], 0)}): ties, unknown dates, "
        "supersession loops and missing regions go to a person instead of being guessed.",
        "Every answer has a status, sources and a reason, and a hash-chained passport; all 545 passports verified and a deliberate edit was detected on both splits.",
    ]
    limits = [
        "The naive baseline is a stand-in without an LLM (it returns the value of the top-ranked clause). A real LLM baseline could not be run because the API key's daily quota ran out; it is likely to score higher than the proxy, so the real gap is probably smaller.",
        "The Synthesizer (LLM wording of the answer) was not tested at scale: answers in these runs used the fixed template. The status, value and sources never depend on the LLM.",
        f"TruthGuard still fails on {A['test']['questions'] - round(T['truthguard']['accuracy'] * A['test']['questions'])} of {A['test']['questions']} test questions, mostly because the retriever picked a similar but wrong rule, and "
        "it cannot yet tell when a question is not covered (confidence signal AUC 0.60).",
        "Scores rest on a synthetic corpus whose wording the extraction patterns were written for. The test split was scored once, after all choices were fixed on dev.",
    ]

    # ================================================================== SUMMARY
    D = new_doc("Answering Results: Summary")
    D.h("Result")
    headline(A, W, D)
    D.chart(["dev", "test"], {"Naive RAG (proxy)": [100 * Dv["naive"]["accuracy"], 100 * T["naive"]["accuracy"]],
                              "TruthGuard": [100 * Dv["truthguard"]["accuracy"], 100 * T["truthguard"]["accuracy"]]}, "Correct answers (%)", height=150)
    D.h("What this shows", 2)
    D.bullets(findings)
    D.h("What to keep in mind", 2)
    D.bullets(limits)
    D.h("Next", 2)
    D.bullets(["Run the real LLM baseline and the Synthesizer when API quota is available (answers are cached, so runs resume).",
               "Fix the main remaining error: choosing a similar but wrong rule. Then add the Critic to catch what the Resolver cannot see.",
               "Rotate the API key that was shared in the conversation."])
    save(D, "TruthGuard_Answering_Report_Summary.pdf")

    # ================================================================== DETAILED
    D = new_doc("Answering Results: Detailed Report")
    D.h("1. Summary")
    headline(A, W, D)
    D.bullets(findings)
    D.chart(["dev", "test"], {"Naive RAG (proxy)": [100 * Dv["naive"]["accuracy"], 100 * T["naive"]["accuracy"]],
                              "TruthGuard": [100 * Dv["truthguard"]["accuracy"], 100 * T["truthguard"]["accuracy"]]}, "Correct answers (%)", height=150)

    D.st = D.story
    D.story.append(CondPageBreak(250))
    D.h("2. What was built")
    D.table([["Component", "What it does", "Uses an LLM?"],
             ["Retriever", f"Date-free query, field-aware keyword search, rule routing over rule cards, version expansion, cross-encoder rerank (routing top {chosen['rules_k']} rules)", "No (bge-small embeddings, small cross-encoder)"],
             ["Resolver", "Filters drafts, expired and not-yet-effective rules; applies explicit links, the authority gate, the effective date; returns unresolved when it cannot decide", "No"],
             ["Synthesizer", "Writes a short cited answer from the resolver's decision; code checks labels and the stated value, else a fixed template is used", "Yes, but not used for these numbers"],
             ["Answer + status", "consistent / conflict resolved / unresolved / not covered / needs clarification, with sources and reason", "No"],
             ["Evidence passport", "One JSON record per answer: retrieved rules, decision steps, sources used and not used, answer; SHA-256 hash chain", "No"],
             ["Naive RAG (baseline)", "Plain hybrid search over chunks, top 5, no checks. Here: a proxy that returns the value in the top-ranked clause", "No (proxy); the LLM version could not be run"]],
            [90, W - 90 - 130, 130])
    D.h("How conflicts are decided", 2)
    D.table([["Situation", "Decision"]] + [list(x) for x in DECISIONS], [W - 270, 270])

    D.h("3. Experimental setup")
    D.bullets([
        "Questions: the 545 gold questions in everyday wording (rewritten by Gemma 4), split by case into dev and test. Each has an answer key: expected status, expected value, winning clause.",
        "Reference date for 'today' is 2025-06-30 (the corpus date); a date in the question overrides it. The resolver policy is 'authority gate'.",
        "Scoring is by code, with no LLM judge. An answer is correct if its value (number and unit; '14 days' = '14 calendar days', '30 business days' is different) equals the key. "
        "For questions that should not be answered (unresolved, not covered, needs clarification), the correct behaviour is to decline.",
        "Protocol: the not-covered confidence threshold was calibrated on dev only (rule fixed in advance: use it only if dev AUC is at least 0.85; it was 0.60, so none is used). "
        "Dev was run first; test was run once, last, with nothing changed in between.",
        f"Cost: retrieval and resolution for both systems took {A['dev']['retrieval_resolution_seconds']:.0f} s for {A['dev']['questions']} dev questions and "
        f"{A['test']['retrieval_resolution_seconds']:.0f} s for {A['test']['questions']} test questions (about {A['test']['retrieval_resolution_seconds'] / A['test']['questions']:.2f} s per question, both systems together)."])
    D.table([["Outcome category", "Meaning"]] + [[k, v] for k, v in CAT_LABEL.items()], [150, W - 150])

    D.story.append(CondPageBreak(300))
    D.h("4. Results")
    D.h("4.1 Outcome counts", 2)
    rows = [["Outcome", "Naive dev", "TruthGuard dev", "Naive test", "TruthGuard test"]]
    for cat, label in CAT_LABEL.items():
        vals = [A[s]["metrics"][sysname]["categories"].get(cat, 0) for s in ("dev", "test") for sysname, _ in SYSTEMS]
        if any(vals):
            rows.append([label] + [str(v) for v in vals])
    rows.append(["questions (answerable / not answerable)"] + [f"{A[s]['metrics']['truthguard']['answerable']} / {A[s]['metrics']['truthguard']['not_answerable']}" for s in ("dev", "test") for _ in SYSTEMS])
    D.table(rows, [W - 4 * 72, 72, 72, 72, 72])

    D.h("4.2 Accuracy by conflict scenario", 2)
    names = list(T["naive"]["by_scenario_accuracy"])
    rows = [["Scenario", "n dev", "Naive dev", "TruthGuard dev", "n test", "Naive test", "TruthGuard test"]]
    for k in names:
        r = [k]
        for s in ("dev", "test"):
            m = A[s]["metrics"]
            r += [str(m["naive"]["by_scenario_accuracy"][k]["n"]), pct(m["naive"]["by_scenario_accuracy"][k]["accuracy"], 0), pct(m["truthguard"]["by_scenario_accuracy"][k]["accuracy"], 0)]
        rows.append(r)
    D.table(rows, [W - 6 * 62, 62, 62, 62, 62, 62, 62], note="Dev has only 3 to 8 questions per scenario, so dev percentages move in large steps; test (8 to 27 per scenario) is the more reliable view.")
    D.hbar([n.replace("_", " ") for n in names], {"Naive RAG (proxy)": [100 * T["naive"]["by_scenario_accuracy"][k]["accuracy"] for k in names],
                                                   "TruthGuard": [100 * T["truthguard"]["by_scenario_accuracy"][k]["accuracy"] for k in names]}, "Test accuracy by scenario (%)")

    D.story.append(CondPageBreak(300))
    D.h("4.3 TruthGuard status accuracy (test)", 2)
    conf = T["truthguard"]["status_confusion"]
    cc = [x for x in EA["test"]["detail"] if x["expected_status"] == "CONFLICT_RESOLVED" and x["got_status"] == "CONSISTENT"]
    cc_wrong = sum(x["kind"] == "wrong rule routed" for x in cc)
    D.table([["Expected -> predicted", "Questions"]] + [[k, v] for k, v in conf.items()], [W - 100, 100],
            note=f"Status accuracy: dev {pct(Dv['truthguard']['status_accuracy'])}, test {pct(T['truthguard']['status_accuracy'])}. "
                 f"Of the {len(cc)} conflict questions where TruthGuard gave a wrong value and called it consistent, {cc_wrong} followed a wrong-rule routing. "
                 "Seven not-covered questions were answered from a similar rule.")

    D.h("5. Why TruthGuard still fails")
    rows = [["Cause of error", "Dev", "Test"]]
    for kind in ("wrong rule routed", "right rule found, wrong decision", "not-covered question (no rule exists to find)"):
        rows.append([kind, EA["dev"]["counts"].get(kind, 0), EA["test"]["counts"].get(kind, 0)])
    rows.append(["total errors", sum(EA["dev"]["counts"].values()), sum(EA["test"]["counts"].values())])
    D.table(rows, [W - 140, 70, 70],
            note="Determined by comparing the first routed rule with the answer key's rule. 'Wrong rule routed': the cross-encoder preferred a similar rule (for example 'refund processing time' for 'how long do I have to ask for a refund'); the resolver then decided correctly on the wrong rule.")
    D.bullets([
        f"Not-covered detection does not work yet: the top rule's cross-encoder score has dev AUC {CAL['auc']:.2f} for telling these questions apart (only {CAL['not_covered_questions']} dev examples), so no threshold is applied and such questions get an answer from a similar rule.",
        "Right-rule errors are few; the listed ones are in section 5.1. They were not fixed after seeing test results.",
        "These causes were not tuned away: changing the router or the threshold after looking at errors would make the test split no longer a clean estimate."])
    D.h("5.1 Right rule found, wrong decision (test)", 2)
    right = [x for x in EA["test"]["detail"] if x["kind"] == "right rule found, wrong decision"]
    exc = [x for x in right if x.get("exception_group")]
    miss = [x for x in exc if not x["question_names_group"]]
    D.p(f"{len(exc)} of these {len(right)} are exception-clause questions. The resolver applies a group's exception only when the question contains the group's name as written in the document. "
        f"In {len(miss)} of the {len(exc)} the question does not contain it (for example the document says '{exc[0]['exception_group']}' and the everyday-wording question paraphrases it), "
        "so the general value was used instead of the exception value." if exc else "No exception-clause cases.", small=True)
    D.table([["Scenario", "Expected", "TruthGuard gave", "Rule used"]] + [[x["scenario"], f"{x['expected']} ({x['expected_status']})", f"{x['got']} ({x['got_status']})", x["rule"]] for x in right[:12]]
            if right else [["none", "", "", ""]], [110, 150, 150, W - 410])

    D.story.append(CondPageBreak(330))
    D.h("6. Example answers (test)")
    rows_t = A["test"]["rows"]

    def pick(scn, cond):
        return next((r for r in rows_t if r["scenario"] == scn and cond(r)), None)
    ex = [("Conflict resolved: a newer version explicitly replaces the old one", pick("explicit_supersession", lambda r: r["naive"]["cat"] == "other_version" and r["truthguard"]["cat"] == "correct")),
          ("Unresolved: two policies of equal authority, same date", pick("same_date_tie", lambda r: r["truthguard"]["cat"] == "correct_abstain")),
          ("Needs clarification: the rule differs by region", pick("scope_trap", lambda r: r["truthguard"]["status"] == "NEEDS_CLARIFICATION" and r["truthguard"]["cat"] == "correct_abstain")),
          ("Rule withdrawn with no replacement", pick("withdrawn_no_replacement", lambda r: r["truthguard"]["cat"] == "correct"))]
    qtext = {}
    for line in (cfg.data_dir / "audit" / "passports_test.jsonl").read_text(encoding="utf-8").splitlines():
        pass
    passports = [json.loads(l) for l in (cfg.data_dir / "audit" / "passports_test.jsonl").read_text(encoding="utf-8").splitlines()]
    for r, p in zip(rows_t, passports):
        qtext[r["qid"]] = p["question"]
    for title, r in ex:
        if r:
            D.table([[title, ""], ["Question", qtext.get(r["qid"], "")], ["Naive RAG (proxy) answered", str(r["naive"]["answer"])],
                     ["TruthGuard status / value", f"{r['truthguard']['status']} / {r['truthguard']['answer']}"], ["TruthGuard answer", r["truthguard"]["text"]]], [140, W - 140])
    D.h("Evidence passport (one record, abridged)", 2)
    sample = next((p for r, p in zip(rows_t, passports) if ex[0][1] and r["qid"] == ex[0][1]["qid"]), passports[0])
    res = sample["resolution"]
    D.table([["Field", "Content"], ["question / as-of date", f"{sample['question']} / {sample['as_of_date']}"],
             ["routed rules (top 3)", "; ".join(f"{r['rule_key'].split('|')[0]} / {r['rule_key'].split('|')[1]} ({r['score']:.2f})" for r in sample["retrieval"]["routed_rules"])],
             ["decision", f"{res['status']}: {res['final_value']} (rule: {res['rule_applied']})"], ["reason", res["reason"]],
             ["steps", " | ".join(res["steps"]) or "none"],
             ["source used", "; ".join(f"{w['doc_id'] or 'document without a readable ID'} clause {w['clause_no']} = {w['value']} (effective {w['effective_date']})" for w in res["winners"])],
             ["sources not used", "; ".join(f"{w['doc_id'] or 'document without a readable ID'} = {w['value']} ({w['why']})" for w in res["not_used"][:4]) or "none"],
             ["hash chain", f"prev {sample['prev_hash'][:16]}...  this {sample['hash'][:16]}..."]], [110, W - 110])
    D.table([["Audit check", "Dev", "Test"], ["Passports written", A["dev"]["audit"]["chain_valid"]["entries"], A["test"]["audit"]["chain_valid"]["entries"]],
             ["Chain verifies", str(A["dev"]["audit"]["chain_valid"]["ok"]), str(A["test"]["audit"]["chain_valid"]["ok"])],
             ["One record edited: change detected", f"{A['dev']['audit']['tamper_test']['detected']} (line {A['dev']['audit']['tamper_test']['reported_first_bad_line']})",
              f"{A['test']['audit']['tamper_test']['detected']} (line {A['test']['audit']['tamper_test']['reported_first_bad_line']})"]], [W - 200, 100, 100])

    D.story.append(CondPageBreak(300))
    D.h("7. LLM usage and what went wrong")
    D.p("None of the numbers above used an LLM: the resolver and scoring are deterministic, and the baseline is a proxy. The LLM parts were built and tried, but could not be run at scale.")
    D.table([["Model", "What happened", "Outcome"],
             ["Gemma 4 (26B and 31B)", "Single calls took about 45 s and spent up to about 3,000 tokens on reasoning (one reply was empty at a 2,048-token limit). With 6 parallel workers, 9 of 12 calls failed ('high demand').", "Not usable for 545 questions"],
             ["Gemini Flash-Lite (first model)", "12 of 12 parallel calls worked (median 4.8 s). A 12-question probe ran end to end: TruthGuard synthesizer checks passed 12 of 12; the naive LLM scored 58% on those 12 (too few to quote as a result).", "Worked, then quota ran out"],
             ["Same model, full dev run", f"{INVALID_RUN['failed']} of {INVALID_RUN['calls']} calls failed ('daily quota exceeded'), so the naive baseline looked like 20% accuracy. The run was excluded from every result.", "Invalid, not reported"],
             ["Other Gemini models", "gemini-3.6-flash: 18 of 24 calls failed, mean 58 s. gemini-3-flash-preview: 18 to 23 of 24 failed, even at 10 requests per minute. Others returned 'high demand' or quota errors.", "None usable now"]],
            [105, W - 105 - 105, 105])
    D.bullets(["A failed LLM call is now reported as a failure, never as an abstention, after the first run showed how that would have made the naive baseline look worse than it is.",
               "Answers are cached on disk, so a run resumes and repeats only failed calls once quota returns."])

    D.h("8. Limits")
    D.bullets(limits + [
        "The naive proxy is deliberately simple. It reads the first clause that states a value among the top 5 retrieved by plain hybrid search; it does not compare dates or authority.",
        f"Retrieval used here is the frozen configuration from the earlier retrieval study; on its own it ranks the correct rule first for {pct(ret_test['rule_hit@1'])} of everyday-wording test questions "
        f"and returns every version in the top 10 for {pct(ret_test['all_versions@10'])}."])
    D.h("9. Next steps")
    D.bullets(["Run the LLM baseline and the Synthesizer when quota is available; report both next to the proxy.",
               "Improve rule routing (the main error source), then add a confidence signal for 'not covered'.",
               "Add the Critic for errors the Resolver cannot see: wrong values or citations in the drafted answer.",
               "Test on documents written with different wording, and on real versioned documents."])
    D.h("Appendix: reproduce", 2)
    D.table([["Step", "Command"],
             ["Calibrate (dev only)", "python -m truthguard.evaluation.eval_answering --phase calibrate"],
             ["Run dev, then test once", "python -m truthguard.evaluation.eval_answering --phase run --split dev --no-llm ; ... --split test --no-llm"],
             ["With an LLM", "set GEMINI_API_KEY ; ... --model <model> --rpm <requests per minute>"],
             ["Build these reports", "python -m truthguard.evaluation.reports.answering_report"],
             ["Files", "data/reports/answering_eval_{dev,test}_nollm.json; data/audit/passports_{dev,test}.jsonl; reports/answering_report.json"]], [120, W - 120])
    save(D, "TruthGuard_Answering_Report_Detailed.pdf")


if __name__ == "__main__":
    main()
