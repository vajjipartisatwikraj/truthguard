"""TruthGuard answering chain (no critic loop): retriever -> resolver -> synthesizer -> answer + status -> passport."""
from __future__ import annotations

import dataclasses
import json
import time
from typing import Optional

from datetime import date
from ..config import REFERENCE_DATE, Config
from ..retrieval.query import analyze_query
from ..retrieval.search import Retriever, RetrieverConfig
from .. import synthesizer
from ..audit import AuditLog, build_passport
from ..resolver import Resolver


def load_chosen_config(cfg: Config) -> RetrieverConfig:
    sel = json.loads((cfg.reports_dir / "retrieval_dev_ablation.json").read_text(encoding="utf-8"))["selected"]["config"]
    return RetrieverConfig(**{k: (tuple(v) if isinstance(v, list) else v) for k, v in sel.items()})


SURE = 0.9          # the numeric relevance check decides alone only at or above this probability

class TruthGuard:
    def __init__(self, cfg: Config, retriever: Retriever, audit: Optional[AuditLog] = None, policy: str = "authority_gate",
                 min_score: Optional[float] = None, llm_label: str = ""):
        self.cfg, self.retriever, self.audit = cfg, retriever, audit
        self.rc = load_chosen_config(cfg)
        self.resolver = Resolver(cfg, policy)
        self.min_score, self.llm_label = min_score, llm_label
        self.trust_version = None          # set by the application layer; recorded in every passport
        self._pick_llm = None
        self.gate = None                   # optional RelevanceGate; the evaluations run without it, the application turns it on

    def _llm(self):
        if self._pick_llm is None:
            from ..core.llm import LLMClient
            self._pick_llm = LLMClient(models=(self.cfg.synth_model, self.cfg.synth_fallback_model), timeout=self.cfg.gemma_timeout, retries=2)
        return self._pick_llm

    def _model_pick(self, question: str, rules: list) -> tuple:
        """Ask the language model, once, which candidate rule (if any) is about the same policy the question asks about, ignoring who is
        asking. Returns ("pick", [indices]) (the first is the best; more only when the others are the same policy for other groups or
        documents), ("none", None) when it says that no candidate is about it, or ("failed", None) when there is no key or the call or its
        reply is unusable (the numeric check then decides)."""
        if self.gate is None or not rules or not getattr(self.cfg, "llm_relevance", True):
            return "failed", None
        try:
            cards = [self.retriever.card_for_search(k) if k in self.retriever.cards else k for k, _ in rules]
            prompt = ("A user asked a question about company policy. Which numbered policy below is about the same subject the question asks about "
                      "(for example 'holiday' and 'public holidays' are the same subject; an abbreviation in the question may stand for a topic named in "
                      "full below)? Ignore the personal details in the question. Choose the policy whose topic names what the question asks for, not one that only shares a word or a context with it (a question about notice is not about the length of probation). List ALL policies that state a rule on what the question asks about, best first, including ones that look like the same rule "
                      "under another name or for a narrower group, place or period (a general rule and its version for one country; a topic and the same topic "
                      "during one phase): the system compares them afterwards, so leave out only policies about a different matter. If none is about it, answer "
                      "an empty list.\n\nQuestion: " + question + "\n\n" +
                      "\n".join(f"{n}. {c}" for n, c in enumerate(cards)) + '\n\nReturn JSON only: {"picks": [<numbers>]}')
            parsed, _raw, _meta = self._llm().generate_json(prompt, 256)
            if not isinstance(parsed, dict) or ("picks" not in parsed and "pick" not in parsed):
                return "failed", None
            raw = parsed["picks"] if "picks" in parsed else parsed["pick"]
            raw = raw if isinstance(raw, list) else ([] if raw is None else [raw])
            picks = []
            for n in raw:
                if isinstance(n, int) and not isinstance(n, bool) and 0 <= n < len(rules) and n not in picks:
                    picks.append(n)
            if not picks:
                return ("failed", None) if raw else ("none", None)
            return "pick", picks
        except Exception:
            return "failed", None
    def shares_words(self, ask: str, rule_key: str, least: int = 2) -> bool:
        """Does the rule's card (its name and the first words of its clause) share at least two content words with the question? A rule that
        shares one ("international") is about something else, and must not be compared with the rules the question is about."""
        from ..retrieval.relevance import words
        card = self.retriever.card_for_search(rule_key) if rule_key in self.retriever.cards else rule_key
        return len(words(ask) & words(card)) >= least

    def _rule_of(self, key) -> Optional[str]:
        """The rule a chunk-level search result belongs to (None for a clause no rule was read from)."""
        if not hasattr(self, "_rule_by_key"):
            self._rule_by_key = {}
            for cid, (uid, no, _c, rk) in self.retriever.info.items():
                if rk:
                    self._rule_by_key[(uid, no)] = rk
                    self._rule_by_key[cid] = rk
        try:
            return self._rule_by_key.get(key[1]) if ":" in str(key[1]) else self._rule_by_key.get((key[0], key[1]))
        except (TypeError, IndexError):
            return None

    def prepare(self, question: str, resolve: bool = True, understanding: Optional[dict] = None) -> dict:
        """Retrieval and, unless resolve=False, resolution (no LLM). With resolve=False the Resolver is left to the caller
        (the workflow runs it after the Critic); `res` is then only set when the relevance gate has already turned the question away.
        `understanding` (answering/understand.py) gives the policy question to search for, without the asker's personal details,
        and a date the question refers to."""
        t0 = time.perf_counter()
        a = analyze_query(question)
        u = understanding or {}
        when = None
        if u.get("date"):
            try:
                when = date.fromisoformat(u["date"])
            except ValueError:
                when = None
        as_of = a["as_of"] or when or REFERENCE_DATE
        ask = ((u.get("parts") or [{}])[0].get("question")) or question          # what to search for
        region = self.resolver.detect_region(question)
        info: dict = {}
        keys = self.retriever.search(ask, self.rc, info=info)
        t1 = time.perf_counter()
        res = self.resolver.resolve(question, info.get("rules", []), as_of, region, self.min_score) if resolve else None
        relevance, relevance_ms, also = None, 0.0, []
        if self.gate is not None and info.get("rules"):
            tg0 = time.perf_counter()
            # the rules of the best-matching CLAUSES are candidates too: a rule card names the policy, while the clause says it in the words
            # a question uses ("come into the office" for "on-site work requirement")
            have = {r[0] for r in info["rules"]}
            extra = []
            for k in keys[:20]:
                rk = self._rule_of(k)
                if rk and rk not in have and rk not in extra:
                    extra.append(rk)
            info["rules"] = info["rules"][:3] + [(rk, None) for rk in extra[:5]] + info["rules"][3:]
            live = self.resolver.live_rules(as_of)               # a rule that only a draft states is not a candidate answer
            if any(r[0] in live for r in info["rules"]):
                info["rules"] = [r for r in info["rules"] if r[0] in live]
            # The numeric check is calibrated on short questions, so it only decides alone when it is clearly sure. Otherwise one
            # language-model call chooses among the best rules, or says that none is about the question.
            sure = None
            for i, (cand, cand_ce) in enumerate(info["rules"][:3]):
                rel = self.gate.check(ask, cand, cand_ce)
                if rel["ok"]:
                    sure = (i, rel)
                    break
            relevance = sure[1] if sure else self.gate.check(ask, *info["rules"][0])
            if sure and (sure[1].get("probability") or 0) >= SURE:
                if sure[0]:
                    info["rules"].insert(0, info["rules"].pop(sure[0]))
            else:
                pool = list(info["rules"][:8])
                verdict, picks = self._model_pick(ask, pool)
                if verdict == "pick":
                    i = picks[0]
                    also = [pool[j][0] for j in picks[1:]]
                    info["rules"] = [pool[i]] + [r for r in info["rules"] if r[0] != pool[i][0]]
                    relevance = dict(self.gate.check(ask, *pool[i]), ok=True, picked_by="language model", candidates=len(pool))
                elif verdict == "none":
                    relevance = dict(relevance, ok=False, picked_by="language model", candidates=len(pool))
                elif sure:                                        # no usable reply: the numeric check stands
                    if sure[0]:
                        info["rules"].insert(0, info["rules"].pop(sure[0]))
            top, ce = info["rules"][0]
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
        return dict(question=question, search_question=ask, also=also, as_of=as_of, region=region, rules=info.get("rules", []), keys=keys[:10], res=res, relevance=relevance,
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
