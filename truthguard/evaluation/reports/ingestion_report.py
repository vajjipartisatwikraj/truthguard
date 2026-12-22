"""Build the consolidated ingestion and retrieval report (JSON + PDF) from the stored results.

Usage: python -m truthguard.evaluation.reports.ingestion_report
Inputs : data/reports/{run_metrics,run_metrics_incremental,ingestion_eval_*,retrieval_dev_ablation,retrieval_eval,retrieval_latency}.json
Outputs: reports/ingestion_report.json (everything, incl. per-document timings), reports/TruthGuard_Ingestion_Report.pdf (summary)
"""
from __future__ import annotations

import json
import statistics
from datetime import datetime, timezone
from xml.sax.saxutils import escape as esc

from reportlab.lib import colors
from reportlab.lib.pagesizes import A4
from reportlab.lib.styles import ParagraphStyle
from reportlab.platypus import (CondPageBreak, Paragraph, SimpleDocTemplate)

from ...config import Config, ROOT
from .pdf import GREY, LINE, NAVY, SERIES, Doc, footer, load, pct  # noqa: F401


# Recorded from console output while the pipeline was being built (dev split).
HISTORY = [("Run 1", "First full run", "99.3%", "96.5%", "94.3%", "98.4%"),
           ("Run 2", "Colon line-break, OCR spacing, title once", "99.3%", "99.3%", "97.2%", "98.4%"),
           ("Run 3", "OCR retry at larger scale, gap detection, review queue", "99.7%", "99.3%", "98.7%", "100%"),
           ("Run 4", "Box height from left edge, spacing repairs", "99.7%", "99.7%", "99.1%", "100%"),
           ("Run 5", "Line-crop re-read, Gemma 4 second pass", "100%", "100%", "100%", "100%")]
ISSUES = [
    ("Clause split in two", "A wrapped line ending in ':' was treated as a sentence end, so the value became a separate paragraph.",
     "A colon no longer ends a paragraph."),
    ("OCR spacing", "First OCR package joined words; the newer one still joins numbers and units ('USD100', '4calendar days').",
     "Switched to RapidOCR 3.x (PP-OCRv6) and added narrow spacing repairs."),
    ("Garbled OCR lines", "Some lines came back as noise at confidence about 0.6 although the image is sharp. The same line re-read as a crop is exact. "
     "Contrast, threshold and larger-scale tricks did not help.", "Re-read each low-confidence line as its own crop (12 lines in this run)."),
    ("Clause lost on a noisy scan", "One page stayed unreadable for OCR even after the above.",
     "Gemma 4 transcribes the page; accepted only if it contains 95% of the words OCR was sure of."),
    ("Wrong rule at rank 1", "21.6% of hybrid searches ranked a different subject's rule first (diagnosis on dev, section 4).",
     "Rule-level routing with version expansion and a cross-encoder (section 4)."),
]
OPTIMISATIONS = [
    ("Digital vs scanned pages", "Every PDF could be OCR'd", "Read the text layer when it exists; OCR only pages without one",
     "0.06 s per digital document vs 9.7 s per scanned one (about 160x). 192 digital PDFs took 12.5 s in total; OCR would have taken roughly 31 min (estimate)."),
    ("Gemma 4 use", "Gemma reads every scanned page (design alternative, not run)", "Gemma only for pages that still fail after OCR repairs",
     "1 of 43 scanned pages, 33 s. Reading all 43 would take roughly 23 min (estimate from the one measured call)."),
    ("OCR repair", "Retry whole pages", "Re-read only low-confidence lines as crops; larger-scale retry only if a page still looks wrong",
     "12 lines re-read, 1 page retried. Scan accuracy (token F1) 94.3% to 99.94%. Parse stage 315 s to 432 s (+37%): the cost of the extra accuracy."),
    ("Re-ingesting documents", "Full run 542.5 s", "Skip files already stored (SHA-256); near-duplicates not indexed twice",
     "Unchanged corpus of 440 files: 1.75 s (about 300x faster). The 10 exact duplicates cost no parsing; the 10 format variants are parsed but never embedded or indexed twice."),
    ("Finding every version of a rule", "Hybrid chunk search: all versions in top 5 for 86% of questions (test, paraphrased)",
     "Rule routing returns every clause of the matched rule together", "All versions in top 5: 86.2% to 99.7%."),
    ("Cross-encoder rerank", "Routing alone: rule Hit@1 91.9% (dev, paraphrased)", "Rerank the routed rule cards with a small cross-encoder",
     "Rule Hit@1 95.4% (+3.5 points) for about +160 ms per query. Optional where latency matters more than the last points."),
]
DIAGNOSIS = [("Top result is the winning clause", "67.3%", "46.9%"),
             ("Top result is another version of the same rule (harmless)", "28.4%", "31.5%"),
             ("Top result is the same topic for a different subject (real error)", "4.3%", "21.6%")]
LIMITS = [
    "Rule, link and metadata extraction use patterns that match this corpus's wording (the corpus generator and the patterns share an author). Treat those scores as upper bounds for real documents.",
    "Dev and test share templates. Ingestion fixes were tuned on dev failures, one diagnostic listed all documents, and the ingestion test split was scored twice. "
    "For retrieval the test split was scored once on a configuration frozen on dev (a first attempt crashed after computing results in memory; no setting changed before the re-run).",
    "Retrieval routing depends on correct rule extraction, which is perfect on this corpus. Where extraction fails, the system falls back to plain chunk search.",
    "Paraphrases were written by Gemma 4 from the same questions: a robustness test, not independent human wording. The corpus is small (3,370 chunks, 645 rules).",
    "Scans are synthetic (clean font, light noise, up to 1.2 degrees rotation). Handwriting, stamps, photographs and charts are untested.",
    "Latency was measured on one busy laptop; run-to-run variation is large, so medians are shown.",
]
GLOSSARY = [
    ("Token F1 / CER", "Word overlap with / character error rate against the clean reference text."),
    ("Clause recall, value accuracy", "Share of expected clauses found; share whose extracted value equals the answer key."),
    ("Rule Hit@k", "Any clause that states the correct rule (any version or source) is in the top k."),
    ("Winner Hit@k", "The gold winning clause is in the top k. Order among versions of one rule is the Resolver's job, so Winner Hit@1 is not a relevance measure."),
    ("All versions@k", "Every clause stating the rule is in the top k (what version comparison needs)."),
    ("R-precision", "Share of the top R results that are relevant, where R = number of relevant clauses (noise ahead of the real versions)."),
]


def agg_meta(e, group):
    d = e["metadata"]["accuracy"][group]
    n = sum(v["n"] for v in d.values())
    return sum((v["accuracy"] or 0) * v["n"] for v in d.values()) / n if n else None


def digital_f1(e):
    xs = [(v["n"], v["token_f1"]["mean"]) for k, v in e["parse"].items() if k != "scan_pdf"]
    return sum(a * b for a, b in xs) / sum(a for a, _ in xs)


def main():
    cfg = Config()
    rd = cfg.reports_dir
    M, INC = load(rd / "run_metrics.json"), load(rd / "run_metrics_incremental.json")
    E = {s: load(rd / f"ingestion_eval_{s}.json") for s in ("dev", "test", "all")}
    R, X, LAT = load(rd / "retrieval_eval.json"), load(rd / "retrieval_dev_ablation.json"), load(rd / "retrieval_latency.json")
    manifest, cstats = load(ROOT / "corpus" / "manifest.json"), load(ROOT / "corpus" / "answer_key" / "stats.json")
    now = datetime.now(timezone.utc).strftime("%Y-%m-%d %H:%M UTC")
    S, ss = M["summary"], M["stage_seconds"]
    import sqlite3
    _db = sqlite3.connect(str(cfg.db_path))
    n_rules = _db.execute("SELECT COUNT(*) FROM rules").fetchone()[0]
    _db.close()
    per = [d for d in M["per_document"] if "parse_s" in d and d.get("status") != "duplicate"]
    by_method = {}
    for d in per:
        by_method.setdefault(d["parse_method"], []).append(d["parse_s"])
    ocr_docs = [d for d in per if d["parse_method"] == "pdf_ocr"]
    ocr = dict(docs=len(ocr_docs), pages=sum(d["ocr"]["ocr_pages"] for d in ocr_docs),
               seconds=sum(d["ocr"]["ocr_seconds"] for d in ocr_docs), lines_reread=sum(d["ocr"]["lines_reread"] for d in ocr_docs),
               gemma_pages=sum(d["ocr"]["gemma_pages"] for d in ocr_docs))
    bs = R["by_split"]
    chosen_m = {s: {v: bs[s][v]["chosen"] for v in ("original", "paraphrase")} for s in ("dev", "test")}
    base_m = {s: {v: bs[s][v]["baseline"] for v in ("original", "paraphrase")} for s in ("dev", "test")}

    # ------------------------------------------------------------------ JSON
    report = dict(
        meta=dict(title="TruthGuard ingestion and retrieval report", generated_at=now, run_id=M["run_id"],
                  corpus=dict(version=manifest["corpus_version"], seed=manifest["seed"], documents=cstats["documents"],
                              files=cstats["files"], cases=cstats["cases"], questions=cstats["questions"])),
        environment=M["environment"], config=M["config"], run_summary=S, stage_seconds=ss,
        performance=dict(parse_seconds_by_method={k: dict(docs=len(v), mean=round(statistics.mean(v), 4), max=round(max(v), 2), total=round(sum(v), 1)) for k, v in by_method.items()},
                         ocr=ocr, embedding=M["embedding"], rule_index=M.get("rule_index"), gemma=M["gemma"], peak_memory_mb=M["peak_memory_mb"],
                         storage_bytes=M["storage_bytes"], incremental_rerun=dict(wall_seconds=INC["stage_seconds"]["total_wall"], files=INC["summary"]["files"],
                                                                                    ingested=INC["summary"]["ingested"]),
                         retrieval_latency_ms=LAT, per_document=M["per_document"]),
        optimisations=[dict(area=o[0], before=o[1], change=o[2], outcome=o[3]) for o in OPTIMISATIONS],
        ingestion_accuracy={s: E[s] for s in ("dev", "test", "all")},
        retrieval=dict(diagnosis_dev=[dict(rank1_is=d[0], bm25=d[1], hybrid=d[2]) for d in DIAGNOSIS], dev_ablation=X["ablation"], dev_top5=X["top5"],
                       selection_rule=X["selection_rule"], selected=X["selected"], final=R),
        history=[dict(run=h[0], change=h[1], clause_recall=h[2], value_accuracy=h[3], scan_token_f1=h[4], link_f1=h[5]) for h in HISTORY],
        issues=[dict(issue=i[0], cause=i[1], fix=i[2]) for i in ISSUES], limitations=LIMITS)
    out = ROOT / "reports"
    out.mkdir(exist_ok=True)
    (out / "ingestion_report.json").write_text(json.dumps(report, indent=1), encoding="utf-8")

    # ------------------------------------------------------------------ PDF
    D = Doc()
    st = D.story
    W = A4[0] - 72
    st.append(Paragraph("TruthGuard", ParagraphStyle("t0", fontSize=12, textColor=colors.HexColor("#666666"))))
    st.append(Paragraph("Ingestion and Retrieval Report", ParagraphStyle("t1", fontSize=23, leading=27, textColor=NAVY, spaceAfter=3)))
    st.append(Paragraph(esc(f"Generated {now}. Run {M['run_id']}. Corpus v{manifest['corpus_version']}: {cstats['documents']} documents, "
                            f"{cstats['questions']} gold questions, split by case into dev ({E['dev']['scope']['canonical_docs']} docs) and test ({E['test']['scope']['canonical_docs']} docs)."),
                        ParagraphStyle("t2", fontSize=8.5, leading=11, textColor=colors.HexColor("#444444"), spaceAfter=8)))

    D.h("1. Summary")
    hl = [["", "Dev", "Test"]]
    hl += [["Ingestion: clause recall / value accuracy"] + [f"{pct(E[s]['chunking']['overall']['clause']['recall'])} / {pct(E[s]['chunking']['overall']['value_accuracy'])}" for s in ("dev", "test")],
           ["Ingestion: scan text accuracy (token F1)"] + [pct(E[s]["parse"]["scan_pdf"]["token_f1"]["mean"], 2) for s in ("dev", "test")],
           ["Ingestion: supersession links (precision / recall)"] + [f"{pct(E[s]['links']['overall']['precision'])} / {pct(E[s]['links']['overall']['recall'])}" for s in ("dev", "test")],
           ["Retrieval, everyday wording: correct rule ranked first"] + [f"{pct(base_m[s]['paraphrase']['rule_hit@1'])} to {pct(chosen_m[s]['paraphrase']['rule_hit@1'])}" for s in ("dev", "test")],
           ["Retrieval, everyday wording: all versions in top 5"] + [f"{pct(base_m[s]['paraphrase']['all_versions@5'])} to {pct(chosen_m[s]['paraphrase']['all_versions@5'])}" for s in ("dev", "test")],
           ["Full ingestion / re-run of unchanged corpus", f"{ss['total_wall']:.0f} s / {INC['stage_seconds']['total_wall']:.2f} s", ""]]
    D.table(hl, [W - 260, 130, 130], note="Retrieval cells show baseline to new retriever.")
    D.bullets([
        f"Ingestion handled {S['files']} files without errors: {S['ingested']} unique documents, {S['duplicate']} exact duplicates and {S['near_duplicate']} format variants skipped, "
        f"{S['chunks']:,} chunks stored with one ID across SQLite, keyword index, vector index and version graph.",
        "Structured extraction is at the ceiling on this corpus, but it uses patterns written for this corpus's wording, so it is an upper bound (section 5).",
        f"Scans needed three layers: OCR, re-reading {ocr['lines_reread']} bad lines as crops, and one Gemma 4 page. Scan text accuracy on dev rose from 94.3% (first run) to "
        f"{pct(E['dev']['parse']['scan_pdf']['token_f1']['mean'], 1)}; on test it is {pct(E['test']['parse']['scan_pdf']['token_f1']['mean'], 2)}.",
        "Retrieval relevance was genuinely weak (the first result was a different subject's rule in 21.6% of dev searches). "
        "A rule-level router with version expansion and a cross-encoder fixed it, and the gain held on the unseen test split with paraphrased questions.",
        f"The cross-encoder adds latency (median {LAT['rule routing + expansion + cross-encoder']['median_ms']:.0f} ms per query against "
        f"{LAT['baseline hybrid (vector + BM25)']['median_ms']:.0f} ms for the baseline); it is optional."])

    D.h("2. What was built and how it was tested")
    D.table([["Stage", "What it does", "Technology"],
             ["Intake", "Hash, store original, skip duplicates", "SHA-256, text hash"],
             ["Parse", "Text layer read directly; scans OCR'd, repaired, then Gemma 4 if still wrong", "pdfplumber, python-docx, RapidOCR, Gemma 4"],
             ["Chunk + extract", "One clause per chunk; topic, subject, region, value, unit", "Patterns"],
             ["Metadata", "Type, authority, status, version, dates with source and confidence; unknown stays unknown", "Fallback chain"],
             ["Links", "Replaces / amends / withdraws / overrides; cycles flagged", "Patterns, shared-rule matching"],
             ["Masking", "Names, emails and phones masked before indexing", "Regex, context rules"],
             ["Store + index", "Same chunk ID in all stores; one rule card per rule", "SQLite FTS5, Qdrant (bge-small-en-v1.5), NetworkX"],
             ["Retrieval", "Route question to rule, return all versions, rerank", "BM25 + vectors + cross-encoder"]],
            [70, W - 70 - 190, 190])
    D.bullets([
        "Corpus: 22 conflict scenarios, 10 cases each; split by case into dev (about 30%) and test (about 70%) so versions of one rule never straddle the split.",
        "The pipeline never reads the answer key; separate evaluators score each stage. Duplicates are excluded from scoring.",
        "Retrieval protocol: all design choices on dev only, selection rule written in the evaluator before looking at results, test scored once on the frozen configuration. "
        "Each configuration is also scored on a second question set, the same questions rewritten by Gemma 4 in everyday wording."])

    D.h("3. Ingestion results")
    rows = [["Stage / measure", "Dev", "Test"],
            ["Text accuracy, digital PDF/DOCX/TXT (token F1)"] + [pct(digital_f1(E[s]), 2) for s in ("dev", "test")],
            ["Text accuracy, scans (token F1 / character error rate)"] + [f"{pct(E[s]['parse']['scan_pdf']['token_f1']['mean'], 2)} / {pct(E[s]['parse']['scan_pdf']['cer']['mean'], 2)}" for s in ("dev", "test")],
            ["Clauses: precision / recall"] + [f"{pct(E[s]['chunking']['overall']['clause']['precision'])} / {pct(E[s]['chunking']['overall']['clause']['recall'])}" for s in ("dev", "test")],
            ["Clause value accuracy; table rows found"] + [f"{pct(E[s]['chunking']['overall']['value_accuracy'])}; {E[s]['chunking']['table_rows']['found']}/{E[s]['chunking']['table_rows']['expected']}" for s in ("dev", "test")],
            ["Rule grouping errors (split keys / collisions)"] + [f"{E[s]['rule_extraction']['split_keys']} / {E[s]['rule_extraction']['collisions']}" for s in ("dev", "test")],
            ["Metadata accuracy: header present / header stripped"] + [f"{pct(agg_meta(E[s], 'header'), 2)} / {pct(agg_meta(E[s], 'stripped'), 2)}" for s in ("dev", "test")],
            ["Supersession links: precision / recall"] + [f"{pct(E[s]['links']['overall']['precision'])} / {pct(E[s]['links']['overall']['recall'])}" for s in ("dev", "test")],
            ["Personal data masked (name / email / phone)"] + ["/".join(pct(E[s]["pii"][k]["masked_rate"], 0) for k in ("name", "email", "phone")) for s in ("dev", "test")],
            ["Review flags F1 (undated / injection / cycle)"] + ["/".join(pct(E[s]["review_flags"][k]["f1"], 0) for k in ("missing_effective_date", "possible_prompt_injection", "supersession_cycle")) for s in ("dev", "test")]]
    D.table(rows, [W - 260, 130, 130],
            note="With the header stripped, document ID, version and issue date exist nowhere in the file; the pipeline left all of them unknown (94 of 94 in the test split) instead of guessing. "
                 "Duplicates: 10 of 10 exact copies and 10 of 10 format variants found. Store check: identical chunk IDs in SQLite, FTS5 and Qdrant.")
    D.h("What went wrong and how it was fixed", 2)
    D.table([["Issue", "Cause", "Fix"]] + [list(i) for i in ISSUES], [85, W - 85 - 170, 170])
    D.table([["Run (dev)", "Change", "Clause recall", "Value acc.", "Scan F1", "Link F1"]] + [list(h) for h in HISTORY], [45, W - 45 - 215, 65, 55, 50, 45],
            note="Runs 1 to 4 were recorded from console output during development; run 5 is the current state.")

    st.append(CondPageBreak(230))
    D.h("4. Performance and optimisations")
    D.table([["Stage", "Seconds", "Share"]] + [[k.replace("_", " "), f"{v:,.1f}", pct(v / ss['total_wall'])] for k, v in ss.items() if k != "total_wall" and v >= 0.5] +
            [["total wall time", f"{ss['total_wall']:,.1f}", "100%"]], [W - 190, 95, 95],
            note=f"{S['files']} files on a {M['environment']['cpu_count']}-thread laptop ({M['environment'].get('ram_total_gb')} GB RAM), peak memory {M['peak_memory_mb']} MB. "
                 f"Per document: " + ", ".join(f"{k} {statistics.mean(v):.3f} s" for k, v in sorted(by_method.items())) + " (mean parse time). "
                 f"The rule index ({n_rules} rules, used by retrieval) was built as a separate step in about 10.5 s, measured when it was first built; "
                 "new ingestion runs now build it automatically and are not included in the wall time above.")
    D.table([["Area", "Before", "Change", "Outcome"]] + [list(o) for o in OPTIMISATIONS], [65, 110, 130, W - 305],
            note="Rows marked 'estimate' extrapolate from a measured per-unit time; all other numbers are measured in this report's runs.")

    st.append(CondPageBreak(230))
    D.h("5. Retrieval relevance")
    D.h("5.1 Problem", 2)
    D.p("The first retrieval measurement looked poor (the winning clause ranked first for 47% of questions with the hybrid search). A diagnosis on dev showed the measure mixed two things. "
        "Ordering between versions of one rule is the Resolver's job and is not a relevance error. Choosing the wrong subject's rule is a real error.")
    D.table([["What was ranked first (dev, 162 questions)", "BM25", "Hybrid"]] + [list(d) for d in DIAGNOSIS], [W - 140, 70, 70],
            note="Likely cause (inferred from the ablation in 5.3, not isolated): vector search separates subjects such as 'domestic' and 'international' routes poorly. "
                 "Vector-only search scores 72.7% rule-level Hit@1 against 95.3% for BM25 on the same dev questions, and mixing it in pulled the hybrid below BM25.")
    D.h("5.2 Solution", 2)
    D.bullets([
        "Search text excludes date expressions: the date is a filter for later stages, and in the query it pulled up paragraphs that merely mention dates.",
        "Rule cards: one searchable card per extracted rule (topic, subject, region), indexed by field-aware keyword search and by vector. The question is routed to the best rules first.",
        "Version expansion: every clause of a matched rule, across all documents and versions, is returned together, ahead of other chunk matches.",
        "A small cross-encoder reranks the few routed rule cards. It is optional and costs latency."])
    D.p("None of this references corpus strings: it uses only the topic, subject and region fields that ingestion extracts, and falls back to plain chunk search for clauses without an extracted rule.", small=True)
    D.h("5.3 Ablation on dev (rule-level Hit@1)", 2)
    rows = [["Step", "Original wording", "Everyday wording", "All versions@5 (everyday)"]]
    for a in X["ablation"]:
        o, p = a["metrics"]["original"], a["metrics"]["paraphrase"]
        rows.append([a["name"], pct(o["rule_hit@1"]), pct(p["rule_hit@1"]), pct(p["all_versions@5"])])
    D.table(rows, [W - 300, 95, 95, 110],
            note="Original wording reuses the indexed words and saturates (BM25 alone scores 95%); everyday wording shows the real picture, where BM25 alone falls to 74%. "
                 "The configuration selected on dev by the pre-written rule: " + X["selected"]["label"] + ".")
    D.h("5.4 Final results (frozen configuration)", 2)
    rows = [["Split / wording / method", "Rule Hit@1", "Winner Hit@3", "Winner Hit@5", "All versions@5", "All versions@10", "R-precision"]]
    for s in ("dev", "test"):
        for v, vl in (("original", "original"), ("paraphrase", "everyday")):
            for n, nl in (("baseline", "baseline"), ("chosen", "new")):
                m = bs[s][v][n]
                rows.append([f"{s} / {vl} / {nl}", pct(m["rule_hit@1"]), pct(m["winner_hit@3"]), pct(m["winner_hit@5"]), pct(m["all_versions@5"]), pct(m["all_versions@10"]), pct(m["r_precision"])])
    D.table(rows, [W - 6 * 62, 62, 62, 62, 62, 62, 62],
            note="Winner Hit@1 is left out on purpose: when a rule has several versions, which one is 'the winner' is decided by dates and authority, not by search. See the JSON for it.")
    D.chart(["dev original", "dev everyday", "test original", "test everyday"],
            {"baseline": [100 * bs[s][v]["baseline"]["rule_hit@1"] for s in ("dev", "test") for v in ("original", "paraphrase")],
             "new retriever": [100 * bs[s][v]["chosen"]["rule_hit@1"] for s in ("dev", "test") for v in ("original", "paraphrase")]},
            "Correct rule ranked first (%)")
    D.h("5.5 Cost and caveats", 2)
    rows = [["Configuration (end to end, 120 questions x 3 passes)", "Median ms", "p95 ms"]] + [[k, f"{v['median_ms']:.0f}", f"{v['p95_ms']:.0f}"] for k, v in LAT.items()]
    D.table(rows, [W - 130, 65, 65],
            note="Includes query embedding. The machine was busy, so the first three rows differ by noise more than by design; the cross-encoder adds roughly 150 to 180 ms.")
    D.bullets(["Not analysed: the remaining misses on everyday wording (6.6% of test questions have a wrong rule first). A plausible cause is a rule name paraphrased far from "
               "its original words, but that is a guess; the failures have not been inspected.",
               "Not tested: a confidence signal for abstention, questions that involve several rules, and larger corpora where similar rules are far more numerous."])

    D.h("6. Limits and next steps")
    D.bullets(LIMITS)
    D.bullets(["Next: connect the retriever to the Synthesizer and Critic; add a held-out test with different document wording; test real scans; wire the LLM fallback for unmatched clauses; rotate the shared API key."])
    D.h("Appendix", 2)
    D.table([["Metric", "Meaning"]] + [list(g) for g in GLOSSARY], [130, W - 130])
    D.table([["Reproduce", "Command"],
             ["Ingest", "python -m truthguard.ingestion corpus/documents --reset   (GEMINI_API_KEY enables the Gemma fallback)"],
             ["Score ingestion", "python -m truthguard.evaluation.eval_ingestion"],
             ["Retrieval: dev exploration, then test once", "python -m truthguard.evaluation.eval_retrieval --phase explore ; ... --phase final"],
             ["Build this report", "python -m truthguard.evaluation.reports.ingestion_report"],
             ["Details", "reports/ingestion_report.json (everything, incl. per-document timings); data/reports/*.json"]], [150, W - 150])

    SimpleDocTemplate(str(out / "TruthGuard_Ingestion_Report.pdf"), pagesize=A4, leftMargin=36, rightMargin=36, topMargin=34, bottomMargin=40,
                      title="TruthGuard ingestion and retrieval report", author="TruthGuard").build(D.story, onFirstPage=footer, onLaterPages=footer)
    print("wrote", out / "ingestion_report.json")
    print("wrote", out / "TruthGuard_Ingestion_Report.pdf")


if __name__ == "__main__":
    main()
