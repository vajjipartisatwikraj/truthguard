"""TruthGuard answering chain (no critic loop): retriever -> resolver -> synthesizer -> answer + status -> passport."""
from __future__ import annotations

import dataclasses
import json
import time
from typing import Optional

from ..config import REFERENCE_DATE, Config
from ..retrieval.query import analyze_query
from ..retrieval.search import Retriever, RetrieverConfig
from .. import synthesizer
from ..audit import AuditLog, build_passport
from ..resolver import Resolver


def load_chosen_config(cfg: Config) -> RetrieverConfig:
    sel = json.loads((cfg.reports_dir / "retrieval_dev_ablation.json").read_text(encoding="utf-8"))["selected"]["config"]
    return RetrieverConfig(**{k: (tuple(v) if isinstance(v, list) else v) for k, v in sel.items()})


class TruthGuard:
    def __init__(self, cfg: Config, retriever: Retriever, audit: Optional[AuditLog] = None, policy: str = "authority_gate",
                 min_score: Optional[float] = None, llm_label: str = ""):
        self.cfg, self.retriever, self.audit = cfg, retriever, audit
        self.rc = load_chosen_config(cfg)
        self.resolver = Resolver(cfg, policy)
        self.min_score, self.llm_label = min_score, llm_label
        self.trust_version = None          # set by the application layer; recorded in every passport
        self.gate = None                   # optional RelevanceGate; the evaluations run without it, the application turns it on

    def prepare(self, question: str, resolve: bool = True) -> dict:
        """Retrieval and, unless resolve=False, resolution (no LLM). With resolve=False the Resolver is left to the caller
        (the workflow runs it after the Critic); `res` is then only set when the relevance gate has already turned the question away."""
        t0 = time.perf_counter()
        a = analyze_query(question)
        as_of = a["as_of"] or REFERENCE_DATE
        region = self.resolver.detect_region(question)
        info: dict = {}
        keys = self.retriever.search(question, self.rc, info=info)
        t1 = time.perf_counter()
        res = self.resolver.resolve(question, info.get("rules", []), as_of, region, self.min_score) if resolve else None
        relevance, relevance_ms = None, 0.0
        if self.gate is not None and info.get("rules"):
            top, ce = info["rules"][0]
            tg0 = time.perf_counter()
            relevance = self.gate.check(question, top, ce)
            relevance_ms = round((time.perf_counter() - tg0) * 1000, 1)
            if not relevance["ok"]:       # the closest rule is not about what was asked: say so instead of answering from it
                card = self.retriever.cards.get(top, top)
                res = self.resolver._result(
                    "NOT_COVERED", rule="not_relevant", top_rule=top, top_score=ce,
                    steps=[f"relevance: the closest rule is '{card}', but its topic does not match the question "
                           f"(match {relevance['probability']:.0%}, below the cut-off {self.gate.cal['min_prob']:.0%})"],
                    reason=f"No document covers this question. The closest rule found was '{card}', which is not what you asked about.")
        t2 = time.perf_counter()
        syn = synthesizer.build(question, res) if res is not None else dict(prompt=None, labels={})
        return dict(question=question, as_of=as_of, region=region, rules=info.get("rules", []), keys=keys[:10], res=res, relevance=relevance,
                    rankings=info.get("rankings", {}), timings_ms=info.get("timings_ms", {}), relevance_ms=relevance_ms, min_score=self.min_score,
                    prompt=syn["prompt"], labels=syn["labels"], retrieval_ms=round((t1 - t0) * 1000, 1), resolve_ms=round((t2 - t1) * 1000, 1))

    def apply_review(self, prep: dict, review: dict) -> dict:
        """Replace the resolution by the Critic's reviewed one and rebuild what depends on it."""
        syn = synthesizer.build(prep["question"], review["res"])
        p2 = dict(prep)
        p2.update(res=review["res"], prompt=syn["prompt"], labels=syn["labels"], critic=review["trace"])
        return p2

    def finish(self, prep: dict, parsed, llm_meta: dict) -> dict:
        """Verify the synthesized answer, build the status object and write the passport."""
        res = prep["res"]
        syn = synthesizer.finish(res, prep["labels"], parsed)
        cited = [prep["labels"][l] for l in syn["checks"]["cited"] if l in prep["labels"]]
        answer = dict(status=res["status"], final_value=res["final_value"], text=syn["text"], rule_applied=res["rule_applied"],
                      reason=res["reason"], cited_sources=cited, escalated=res["status"] == "UNRESOLVED",
                      synthesizer_fallback=syn["fallback"], checks=syn["checks"], llm_text=syn["llm_text"])
        passport = None
        if self.audit is not None:
            passport = self.audit.append(build_passport(
                prep["question"], prep["as_of"], prep["region"],
                dict(retriever=dataclasses.asdict(self.rc), resolver_policy=res["policy"], min_score=self.min_score, llm=self.llm_label,
                     trust_config_version=self.trust_version),
                dict(routed_rules=[dict(rule_key=k, score=s) for k, s in prep["rules"]], top_results=[list(k) for k in prep["keys"]]),
                res, answer, llm_meta, dict(retrieval=prep["retrieval_ms"], resolve=prep["resolve_ms"], llm=llm_meta.get("seconds")),
                critic=prep.get("critic")))
        return dict(answer=answer, resolution=res, passport_hash=passport["hash"] if passport else None)
