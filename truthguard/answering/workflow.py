"""The answering workflow (agent loop):

   Analyze -> Retrieve -> Synthesize -> Critic -> Resolver -> Finalize -> Passport -> Answer | Escalation
                              ^           |
                              +- revise --+        (and: the Resolver overrules the draft -> back to Synthesize with the decision)

  Analyze     as-of date, region, what is being asked; turns away questions this system cannot answer
  Retrieve    rules and every version of them (+ relevance gate, region and staff-group checks)
  Synthesize  a Draft: answer paragraph + claims, written from the passages BEFORE any trust rule has decided.
              Gemma, or the rule-based drafter (which proposes with a naive "latest date wins" guess)
  Critic      NLI, claim by claim: what is entailed, what contradicts, what is out of date (critic/nli_critic.py)
  Resolver    the trust rules (authority, which date wins, links, ties) decide the value, applied to what the Critic found.
              It decides alone; if the draft disagrees, the draft goes back with the decision
  Finalize    cite + status; Passport writes the hash-chained record

There is no substitute text: if the Synthesizer cannot write, or a draft keeps failing, the answer says that and the case is
escalated (or reported as unavailable).
"""
from __future__ import annotations

import dataclasses
import time
from datetime import date
from typing import Optional

from ..audit import build_passport
from ..critic.nli_critic import NLICritic
from ..synthesizer.draft import ANSWERED, DRAFTED, draft_with_rules, label_sources
from ..synthesizer.gemma import GemmaSynthesizer, SynthesizerError
from ..synthesizer.propose import check_rulings, heuristic_resolution, label_candidates, same_decision, sort_candidates
from ..config import REFERENCE_DATE
from ..core.llm import call_budget
from .analyze import analyze_question, subject_options
from .applicability import decide
from .calc import calculate
from .guard import assemble, overall_status, shift_labels, unsupported_values
from .understand import Understander
from .chain import TruthGuard


def _step(key: str, title: str, detail: dict, ms: Optional[float] = None, status: str = "ok") -> dict:
    return dict(key=key, title=title, status=status, duration_ms=None if ms is None else round(ms, 1), detail=detail)



def _rank(authority) -> float:
    "Authority level as a number to compare (1 = highest, 0 = a directive); a missing level ranks last."
    return 99 if authority is None else authority

class AnswerWorkflow:
    def __init__(self, tg: TruthGuard, nli, cfg, writer: str = "rules", critic_on: bool = True, max_revisions: int = 2,
                 entail: float = 0.8, contradict: float = 0.8, gemma: Optional[GemmaSynthesizer] = None):
        self.tg, self.cfg, self.writer, self.critic_on, self.max_revisions = tg, cfg, writer, critic_on, max_revisions
        self.critic = NLICritic(tg.resolver, tg.retriever, tg.rc, nli, entail=entail, contradict=contradict)
        self.nli, self.gemma = nli, gemma or (GemmaSynthesizer(cfg) if writer == "gemma" else None)
        self.understander = Understander(cfg)

    # ------------------------------------------------------------------ helpers
    def _empty_prep(self, a: dict) -> dict:
        return dict(question=a["question"], as_of=a["as_of"], region=a["region"], rules=[], keys=[], rankings={}, min_score=None,
                    labels={}, retrieval_ms=0.0, resolve_ms=0.0, relevance=None, res=None)

    def _synthesize(self, question, rule, cands, stale, proposal, decision, as_of, issues):
        """First draft: no decision exists yet. Later drafts: the Resolver's decision is given."""
        t = time.perf_counter()
        if decision is not None:
            labels = label_sources(decision)
            if self.writer == "gemma":
                labels = self._add_conditions(labels, rule)
            draft = self.gemma.generate(question, decision, labels, as_of, issues) if self.writer == "gemma" else draft_with_rules(decision, labels, rule)
        elif self.writer == "gemma":
            labels = self._add_conditions(label_candidates(cands, stale), rule)
            draft = self.gemma.generate(question, None, labels, as_of, issues)
        else:
            labels = label_sources(proposal)
            draft = draft_with_rules(proposal, labels, rule)
        return draft, labels, (time.perf_counter() - t) * 1000

    def _applicability(self, question: str, u: Optional[dict], rule_keys: list, as_of, trace: list) -> dict:
        """Set the person's stated facts against the group and conditions of every rule on the topic (answering/applicability.py)."""
        t = time.perf_counter()
        facts = (u or {}).get("facts") or []
        answer_type = ((u or {}).get("parts") or [{}])[0].get("answer", "value")
        family = self.tg.resolver.family(rule_keys, as_of)
        try:
            app = decide(question, facts, family, answer_type, self.understander.client(), rule_keys[0] if rule_keys else None)
        except RuntimeError:
            app = dict(status="skip", pick=None, pick_key=None, applicable=[], special=[], also=[], caveats=[], ask=None, verdicts={}, relations={}, note="no GEMINI_API_KEY", calls=0)
        app["family"] = family
        if app["status"] != "skip":
            rules = [dict(rule=f"{it['subject']}" + (f" ({it['region']})" if it.get("region") else "") + f" [{it['doc_id']}]", value=it["value"],
                          state=app["verdicts"].get(it["chunk_id"], {}).get("state"), conditions=it["conditions"]) for it in family]
            happened = {"pick": f"{len(app['applicable'])} clause(s) of \"{self.tg.retriever.cards.get(app['pick_key'], app['pick_key'])}\" apply to you; they are compared as versions.",
                        "ask": f"It depends on your {(app.get('ask') or {}).get('attribute')}, which the question does not give.",
                        "none": "None of the rules on this topic is written for you."}[app["status"]]
            trace.append(_step("applies", "Who the rule applies to", dict(
                did="Compared the facts you stated with the group and conditions of every rule on the topic. Numbers and dates were compared in code.",
                happened=happened, passes={"pick": "That rule, to the Synthesizer.", "ask": "Nothing. You are asked for the missing fact.", "none": "Nothing. The answer is Not covered."}[app["status"]],
                rules=rules, caveats=app["caveats"], facts=facts), (time.perf_counter() - t) * 1000, "ok" if app["status"] == "pick" else "warn"))
        return app

    def _add_conditions(self, labels: dict, rule: dict) -> dict:
        """Add the passages of the same document that limit the rule (a carve-out, an approval) as sources the writer may cite."""
        live = [v for v in labels.values() if v["role"] == "applies" or (v["role"] == "position" and not v.get("why"))]
        found = self.tg.resolver.conditions(sorted({v["doc_uid"] for v in live}), [v["chunk_id"] for v in labels.values()], rule["rule_key"])
        for cid in rule.get("caveats") or []:          # an exception for some people that needs a step (an approval): the writer states it as such
            c = self.tg.resolver.clause_by_chunk(cid)
            if c and c["status"] != "DRAFT":
                found.append(self.tg.resolver._brief(c))
        out = dict(labels)
        for c in found:
            k = f"S{len(out) + 1}"
            out[k] = dict(c, role="condition", label=k)
        return out

    def _arbitrate(self, res: dict, review: dict) -> dict:
        """Trust rules applied to what the Critic found outside the rule's own versions: a current passage of equal or higher
        authority that contradicts the answer makes it UNRESOLVED; a lower-authority one is noted and outranked."""
        if res["status"] not in ANSWERED or not review or not review["external"]:
            return res
        best = min([_rank(w["authority"]) for w in res["winners"]] or [99])
        latest = max([w.get("effective_date") or "" for w in res["winners"]] or [""])

        def outranks(passage: dict) -> bool:
            """Does the trust rules' order put the answer above this passage? A lower authority loses. At equal authority the later date wins, so an
            earlier passage of the same standing is an older version, not a conflict (a passage with no date cannot be ordered)."""
            if _rank(passage["authority"]) > best:
                return True
            eff = passage.get("effective_date") or ""
            return _rank(passage["authority"]) == best and bool(eff) and bool(latest) and eff < latest

        own_docs = {w["doc_uid"] for w in res["winners"]}
        hard = [e["passage"] for e in review["external"] if not outranks(e["passage"]) and e["passage"].get("doc_uid") not in own_docs]
        res = dict(res, outranked=[e["passage"] for e in review["external"] if outranks(e["passage"]) and e["passage"].get("doc_uid") not in own_docs])
        if not hard:
            return res
        return self._unresolved(res, [dict(p, value=None, why="in conflict", exception=None, rule_key=None) for p in hard], "nli_contradiction",
                                "A current passage of the same or higher authority contradicts the answer, and no trust rule orders them.")

    def _unresolved(self, res: dict, extra: list, rule: str, reason: str) -> dict:
        pool = [dict(c, why="in conflict" if rule == "nli_contradiction" else c.get("why", "")) for c in res["winners"] + res["others"]]
        seen = {e["chunk_id"] for e in extra}
        return self.tg.resolver._result("UNRESOLVED", rule=rule, top_rule=res.get("top_rule"), winners=[], others=extra + [c for c in pool if c["chunk_id"] not in seen],
                                        steps=list(res["steps"]) + [f"critic and trust rules: {rule.replace('_', ' ')}"], reason=reason)

    @staticmethod
    def _explain(rows: list, res: Optional[dict]) -> list:
        """For each contradiction the Critic found between two passages: did the trust rules settle it?"""
        wins = {w["chunk_id"] for w in (res or {}).get("winners", [])}
        why = {o["chunk_id"]: o["why"] for o in (res or {}).get("others", [])}
        out = []
        for r in rows:
            a, b = r["a"], r["b"]
            if not a["in_force"] or not b["in_force"]:
                old = b if a["in_force"] else a
                explained, how = True, f"{old['doc_id'] or 'a document'} clause {old['clause_no']} is out of date ({old['why']})"
            elif res and res["status"] == "UNRESOLVED":
                explained, how = False, "the trust rules cannot order them (the Resolver says unresolved)"
            elif (a["chunk_id"] in wins) != (b["chunk_id"] in wins):
                loser = b if a["chunk_id"] in wins else a
                explained, how = True, f"the trust rules chose the other: {loser['doc_id'] or 'a document'} clause {loser['clause_no']} is {why.get(loser['chunk_id'], 'set aside')}"
            elif a["chunk_id"] in why and b["chunk_id"] in why:
                explained, how = True, "both were set aside by the trust rules"
            elif _rank(a["authority"]) != _rank(b["authority"]):
                explained, how = True, "one has lower authority"
            else:
                explained, how = False, "both are current with the same authority"
            out.append(dict(r, explained=explained, how=how))
        return out

    # ------------------------------------------------------------------ the Retriever, one step at a time
    def _card(self, key) -> str:
        return self.tg.retriever.cards.get(key, key)

    def _retrieval_skipped(self, why: str) -> list:
        titles = [("search_keywords", "Keyword search"), ("search_meaning", "Meaning search"), ("search_merge", "Merge and rerank"),
                  ("relevance", "Relevance check"), ("scope", "Scope check"), ("fetch_versions", "Fetch every version")]
        return [_step(k, title, dict(skipped=why), 0, "skipped") for k, title in titles]

    def _search_steps(self, prep: dict) -> list:
        """Keyword search, meaning search, merge and rerank, relevance check. Each detail says what happened, what was done and what goes on."""
        rank, ms = prep.get("rankings", {}), prep.get("timings_ms", {})
        card = self._card

        def search(key, title, name, did, passes):
            keys = rank.get(name, [])
            top = keys[:3]
            happened = f"{len(keys)} rule cards came back. The best match is \"{card(keys[0])}\"." if keys else "No rule card matched."
            return _step(key, title, dict(did=did, happened=happened, passes=passes if keys else "Nothing from this search.",
                                          items=[dict(label=card(k), note=f"#{i + 1}") for i, k in enumerate(top)]), ms.get(name), "ok" if keys else "warn")

        steps = [
            search("search_keywords", "Keyword search", "bm25", "Looked for the question's words in every rule card (BM25).", "The ranked rule cards, to the merge step."),
            search("search_meaning", "Meaning search", "vector", "Turned the question into a vector and looked for the rule cards closest in meaning (Qdrant).", "The ranked rule cards, to the merge step."),
        ]
        chosen = prep.get("rules", [])
        if chosen:
            first = rank.get("bm25", [None])[:1] == rank.get("vector", [None])[:1] == [chosen[0][0]]
            agree = "Both searches ranked it first." if first else "The two searches did not agree, so the reranker decided."
            merge = dict(did="Combined the two lists. Then a cross-encoder read the question next to each rule card and scored how well the rule answers it.",
                         happened=f"Best rule: \"{card(chosen[0][0])}\". {agree}", passes=f"The {len(chosen)} best rules, with their scores, to the relevance check.",
                         items=[dict(label=card(k), note="score " + (f"{sc:.2f}" if sc is not None else "n/a")) for k, sc in chosen[:3]])
        else:
            merge = dict(did="Combined the two lists and reranked them.", happened="No rule was found.", passes="Nothing.", items=[])
        steps.append(_step("search_merge", "Merge and rerank", merge, ms.get("merge"), "ok" if chosen else "warn"))

        rel = prep.get("relevance")
        if not chosen:
            steps.append(_step("relevance", "Relevance check", dict(did="Would compare the question's topic with the best rule's topic.", happened="There was no rule to check.", passes="Nothing."), 0, "skipped"))
        elif not rel or not rel.get("enabled"):
            steps.append(_step("relevance", "Relevance check", dict(did="Compares the question's topic with the best rule's topic.", happened="The check is switched off.", passes="The best rule, unchecked, to the scope check."), 0, "skipped"))
        else:
            pct = round((rel.get("probability") or 0) * 100)
            did = "Took the staff group and region out of the question, then compared what is left with the topic of the best rule."
            if rel["ok"]:
                steps.append(_step("relevance", "Relevance check", dict(did=did, happened=(f"Topic match {pct}% for \"{rel['topic']}\". It is about the same thing." if not rel.get("picked_by") else f"The numeric topic match was {pct}%, too low to decide alone, so the language model chose \"{rel['topic']}\" from the best {rel.get('candidates')} rules as the one the question is about."), passes="The best rule, to the scope check.",
                                                                   topic=rel["topic"], match=pct, passed=True), prep.get("relevance_ms"), "ok"))
            else:
                steps.append(_step("relevance", "Relevance check", dict(did=did, happened=f"Topic match {pct}% for \"{rel['topic']}\". Too low: the closest rule is about something else.",
                                                                   passes="Nothing. The answer is Not covered and the question stops here.", topic=rel["topic"], match=pct, passed=False), prep.get("relevance_ms"), "warn"))
        return steps

    def _scope_steps(self, prep: dict, turned_away: bool, res, rule_key, clauses, clarification, ms: float) -> list:
        """Scope check (does the rule apply to this region and staff group?) and fetching every version of the rule."""
        did_scope = "Checked that the rule fits who and where the question is about: its region, and its staff group or product."
        if turned_away:
            why = "Not run: the question was turned away at the relevance check."
            return [_step("scope", "Scope check", dict(skipped=why), 0, "skipped"), _step("fetch_versions", "Fetch every version", dict(skipped=why), 0, "skipped")]
        if res is not None:
            if clarification:
                if clarification.get("field") == "facts":
                    happened, passes = f"Which rule applies depends on the {clarification.get('attribute')}, and the question does not say.", f"Nothing. The user is asked for the {clarification.get('attribute')}. The answer is Needs clarification."
                else:
                    what = "the staff group or product" if clarification.get("field") == "subject" else "the region"
                    happened, passes = f"The rule changes with {what}, and the question does not say which.", f"Nothing. The user is asked for {what}. The answer is Needs clarification."
            else:
                happened, passes = res.get("reason") or "No rule applies.", "Nothing. The answer is Not covered."
            return [_step("scope", "Scope check", dict(did=did_scope, happened=happened, passes=passes, options=(clarification or {}).get("options")), ms, "warn"),
                    _step("fetch_versions", "Fetch every version", dict(skipped="Not run: the rule could not be pinned down."), 0, "skipped")]
        rule = self.tg.resolver.rules[rule_key]
        where = f" in {rule['region']}" if rule.get("region") else ""
        scope = dict(did=did_scope, happened=f"The rule \"{self._card(rule_key)}\" applies{where}.", passes="The rule, to the fetch step.")
        docs = {c["doc_uid"] for c in clauses}
        items = [dict(label=f"{c['doc_id'] or 'No id'} clause {c['clause_no']}", note=f"{c['doc_type']}, {c['status']}") for c in clauses[:6]]
        fetch = dict(did="Collected every clause that states this rule, from every document. Drafts, amended and expired ones are kept for now.",
                     happened=f"{len(clauses)} clauses from {len(docs)} documents.", passes="All of them, with document, date and authority, to the Synthesizer. Nothing is filtered yet.",
                     items=items, more=max(0, len(clauses) - len(items)))
        return [_step("scope", "Scope check", scope, ms, "ok"), _step("fetch_versions", "Fetch every version", fetch, None, "ok")]

    # ------------------------------------------------------------------ run
    def run(self, question: str, subject: str = None) -> dict:
        """One question, from reading it to the passport. At most `llm_calls_per_question` language-model calls are made for it."""
        with call_budget(getattr(self.cfg, "llm_calls_per_question", 16)) as budget:
            try:
                outs = [self._run(question, subject, 0)]
                n = len((outs[0].get("understanding") or {}).get("parts") or [])
                for k in range(1, n):                              # each further part of the question is answered on its own
                    outs.append(self._run(question, subject, k))
            finally:
                self.tg.resolver.use_only(None)
        out = outs[0] if len(outs) == 1 else self._compose(outs)
        out["llm_calls"] = dict(used=budget.used, limit=budget.limit, refused=budget.refused)
        return out

    def _compose(self, outs: list) -> dict:
        """One result from the results of several parts: the text of every part, the sources of every part (labels renumbered so that no two
        parts share one), and the status that most needs attention (a question to the person, then an unresolved conflict, then not covered)."""
        labels, texts, claims, cited, trace, winners, others, steps, parts, rounds = {}, [], [], [], [], [], [], [], [], []
        offset = 0
        for k, o in enumerate(outs):
            res, ans, pq = o["resolution"], o["answer"], o.get("part_question") or ""
            texts.append(f"({k + 1}) {pq} {shift_labels(ans['text'], offset)}".replace("  ", " "))
            for lab, v in o["labels"].items():
                new = f"S{int(lab[1:]) + offset}"
                labels[new] = dict(v, label=new)
                cited.append(dict(label=new, chunk_id=v["chunk_id"], doc_uid=v["doc_uid"], doc_id=v["doc_id"], clause_no=v["clause_no"], role=v["role"]))
            for c in ans["claims"]:
                claims.append(dict(c, id=f"{c['id']}.{k + 1}", cites=[f"S{int(s[1:]) + offset}" for s in c.get("cites") or []]))
            winners += res["winners"]
            others += res["others"]
            steps += [f"part {k + 1}: {s}" for s in res["steps"]]
            rounds += [dict(r, part=k + 1) for r in o["rounds"]]
            trace += [dict(s, title=f"Part {k + 1}: {s['title']}") for s in o["trace"]]
            parts.append(dict(question=pq, status=res["status"], final_value=res["final_value"], answer=shift_labels(ans["text"], offset), rule=ans["rule_applied"]))
            offset += len(o["labels"])
        status = overall_status([o["resolution"]["status"] for o in outs])
        answered = [o["resolution"]["final_value"] for o in outs if o["resolution"]["status"] in ANSWERED and o["resolution"]["final_value"]]
        first = outs[0]
        res = dict(first["resolution"], status=status, final_value=" · ".join(answered) if status in ANSWERED else None, winners=winners, others=others, steps=steps,
                   reason=" ".join(f"({k + 1}) {o['resolution']['reason']}" for k, o in enumerate(outs)))
        answer = dict(first["answer"], status=status, final_value=res["final_value"], text=" ".join(texts), reason=res["reason"], cited_sources=cited, claims=claims,
                      escalated=any(o["answer"]["escalated"] for o in outs),
                      outcome=next((o["outcome"] for o in outs if o["outcome"] not in ("verified", "not_needed", "unchecked")), first["outcome"]))
        return dict(first, answer=answer, resolution=res, labels=labels, trace=trace, rounds=rounds, parts=parts, outcome=answer["outcome"],
                    clarification=next((o["clarification"] for o in outs if o["clarification"]), None), error=next((o["error"] for o in outs if o["error"]), None),
                    calculation=next((o.get("calculation") for o in outs if o.get("calculation")), None))

    def _run(self, question: str, subject: Optional[str] = None, part: int = 0) -> dict:
        tg, resolver = self.tg, self.tg.resolver
        resolver.use_only(None)
        trace: list = []
        t = time.perf_counter()
        a = analyze_question(question, resolver)
        u_full = self.understander.understand(question, REFERENCE_DATE) if a["supported"] else None
        u = dict(u_full, parts=[u_full["parts"][part]]) if u_full and part < len(u_full["parts"]) else u_full      # this part only
        focus = u["parts"][0]["question"] if u_full and len(u_full["parts"]) > 1 else None
        wq = question if not focus else (focus + ((" (the person said: " + "; ".join(f["name"].replace("_", " ") + " " + f["value"] for f in u_full["facts"]) + ")") if u_full.get("facts") else ""))   # what the writer is asked
        atype = ((u or {}).get("parts") or [{}])[0].get("answer")
        if atype == "yes_no":
            wq += ("\n(This is a yes/no question. Do not begin with Yes or No. Begin with what the rule that applies requires, in the source's words, "
                   "then say how that bears on the question. The decided value is final: do not add a waiver or exception that no source states.)")
        if u and u.get("date") and not a["date_in_question"]:
            a["as_of"] = date.fromisoformat(u["date"])
        trace.append(_step("analyze", "Analyze the question", dict(
            question=question, search_text=(u["parts"][0]["question"] if u else a["search_text"]), as_of=str(a["as_of"]),
            date_in_question=a["date_in_question"] or bool(u and u.get("date")), region=a["region"], asks_for=a["asks_for"], supported=a["supported"],
            parts=(u or {}).get("parts"), facts=(u or {}).get("facts"), understood_by=(u or {}).get("source"), note=(u or {}).get("note")),
            (time.perf_counter() - t) * 1000, "ok" if a["supported"] else "skipped"))

        clarification, rule_key, clauses, app = None, None, [], None
        if not a["supported"]:
            prep = self._empty_prep(a)
            res = resolver._result("NOT_COVERED", rule="unsupported_question", reason=a["unsupported_reason"], steps=[f"analyze: the question asks for {a['asks_for']}"])
            trace.extend(self._retrieval_skipped("The question was turned away before searching."))
        else:
            prep = tg.prepare(question, resolve=False, understanding=u)
            res = prep.get("res")                      # set only if the relevance gate turned the question away
            trace.extend(self._search_steps(prep))
            turned_away = res is not None                  # the relevance gate already said no
            if subject and res is None and prep["rules"]:  # the user chose a staff group or product: use the rule written for it
                top = resolver.rules.get(prep["rules"][0][0])
                chosen = [rk for rk, r in resolver.rules.items() if top and r["topic"] == top["topic"] and (r["subject"] or "").lower() == subject.lower()]
                if chosen:
                    prep["rules"] = [(rk, None) for rk in chosen] + [x for x in prep["rules"] if x[0] not in chosen]
            t_scope = time.perf_counter()
            if res is None and prep["rules"] and not subject:                  # which rule on this topic applies to THIS person
                best = prep["rules"][0][0]
                near = [r[0] for r in prep["rules"][:8] if r[0] == best or self.tg.shares_words(prep.get("search_question") or question, r[0])]
                app = self._applicability(question, u, near, prep["as_of"], trace)
                if app["status"] == "pick":
                    resolver.use_only(app["applicable"], app.get("special"))        # only the clauses written for this person compete as versions
                    prep["rules"] = [(app["pick_key"], None)] + [x for x in prep["rules"] if x[0] != app["pick_key"]]
                elif app["status"] == "ask":
                    clarification = dict(field="facts", topic=resolver.rules[prep["rules"][0][0]]["topic"], attribute=app["ask"]["attribute"],
                                         prompt=app["ask"]["prompt"], options=[])
                    res = resolver._result("NEEDS_CLARIFICATION", rule="fact_missing", top_rule=prep["rules"][0][0], steps=[f"applicability: {app['ask']['attribute']} is needed"],
                                           reason=f"Which rule applies depends on your {app['ask']['attribute']}, and the question does not say.")
                elif app["status"] == "none":
                    res = resolver._result("NOT_COVERED", rule="not_applicable", top_rule=prep["rules"][0][0], steps=["applicability: no rule on this topic applies to the facts given"],
                                           reason="Rules on this topic exist, but none is written for the group and circumstances you described.")
            if res is None:
                rule_key, res, _, clauses = resolver.scope(question, prep["rules"], prep["region"], prep["min_score"])
            if res is None and (app is None or app["status"] != "pick"):
                sub = subject_options(resolver, rule_key, question)
                if sub:
                    clarification = sub
                    res = resolver._result("NEEDS_CLARIFICATION", rule="subject_missing", top_rule=rule_key, steps=["analyze: the question does not name a staff group or product"],
                                           reason=f"Several staff groups or products have a '{sub['topic']}' rule, and the question does not say which one.")
            elif res is not None and res["status"] == "NEEDS_CLARIFICATION" and res.get("top_rule") and not clarification:
                top = resolver.rules.get(res["top_rule"])
                clarification = dict(field="region", options=sorted({r["region"] for r in resolver.rules.values() if top and r["topic"] == top["topic"] and r["subject"] == top["subject"] and r["region"]}))
            trace.extend(self._scope_steps(prep, turned_away, res, rule_key, clauses, clarification, (time.perf_counter() - t_scope) * 1000))

        draft = review = decision = None
        outcome, rounds, writer_label, llm_meta, labels, error = "not_needed", [], "-", dict(skipped=True), {}, None
        as_of = prep["as_of"]

        if res is None:                                # a rule was found and it applies to this question: write, check, decide
            rule = dict(resolver.rules[rule_key], rule_key=rule_key, caveats=((app or {}).get("caveats") or []) + ((app or {}).get("also") or []))
            cands = sort_candidates([resolver._brief(c) for c in clauses])
            stale = self.critic.stale_map(rule_key, as_of)
            proposal = heuristic_resolution(cands, stale, question, rule_key)
            issues, revisions, previous, outcome = None, 0, None, "unverified"
            for rnd in range(1, self.max_revisions + 4):
                suffix = "" if rnd == 1 else f" (round {rnd})"
                if decision is None and proposal is None:        # nothing is current: no draft to write, the Resolver will say so
                    outcome = "not_needed"
                    draft = None
                    break
                try:
                    draft, labels, ms = self._synthesize(wq, rule, cands, stale, proposal, decision, as_of, issues)
                except SynthesizerError as e:
                    error, outcome, draft = str(e), "unavailable", None
                    trace.append(_step("synthesize", "Synthesize the draft" + suffix, dict(error=error, writer=self.writer), None, "fail"))
                    break
                writer_label, llm_meta = draft["writer"], draft.get("llm") or dict(ok=True, model=None)
                trace.append(_step("synthesize", "Synthesize the draft" + suffix, dict(
                    writer=writer_label, answer=draft["answer"], claims=draft["claims"], fixing=issues,
                    written_with=("the Resolver's decision" if decision is not None else "the passages only; no trust rule has decided yet")), ms))
                if not self.critic_on:
                    outcome = "unchecked"
                    break
                review = self.critic.review(question, prep, draft, labels, rule_key, as_of)
                for s in review["steps"]:
                    trace.append(_step("critic_" + s["key"], s["title"] + suffix, s["detail"], s["ms"], s["status"]))
                if review["route"] == "revise":
                    rounds.append(dict(round=rnd, route="revise", issues=review["issues"], goes_to="Synthesizer"))
                    trace.append(_step("route", "Route" + suffix, dict(route="revise", goes_to="Synthesizer", issues=review["issues"]), 0, "warn"))
                    sig = [c["text"] for c in draft["claims"]]
                    if self.writer == "rules" or revisions >= self.max_revisions or sig == previous:
                        break                              # the rule-based drafter cannot change its mind; a model has a limited number of tries
                    revisions, issues, previous = revisions + 1, review["issues"], sig
                    continue
                if decision is None:                       # the Critic passed it on: now the Resolver applies the trust rules
                    t = time.perf_counter()
                    decision = resolver.resolve(question, prep["rules"], as_of, prep["region"], prep["min_score"], apply_exception=review["apply_exception"])
                    decision = self._arbitrate(decision, review)
                    prep["resolve_ms"] = round((time.perf_counter() - t) * 1000, 1)
                    trace.append(_step("resolve", "Resolver: apply the trust rules", dict(
                        status=decision["status"], final_value=decision["final_value"], rule_applied=decision["rule_applied"], reason=decision["reason"],
                        policy=decision["policy"], steps=decision["steps"], winners=decision["winners"], not_used=decision["others"],
                        received_from_critic=dict(exception_group=review["exception_group"], contradictions=len(review["contradictions"]), current_passages_outside_the_rule=len(review["external"]))),
                        prep["resolve_ms"], "warn" if decision["status"] in ("UNRESOLVED", "NEEDS_CLARIFICATION") else ("skipped" if decision["status"] == "NOT_COVERED" else "ok")))
                    if decision["status"] not in DRAFTED:  # nothing to word: not covered / needs clarification come from the Resolver itself
                        outcome, draft = "not_needed", None
                        break
                mismatch = check_rulings(draft, labels, decision)
                rounds.append(dict(round=rnd, route="pass" if not mismatch else "revise", issues=mismatch, goes_to="Finalize" if not mismatch else "Synthesizer"))
                trace.append(_step("route", "Route" + suffix, dict(
                    route="pass" if not mismatch else "revise", goes_to="Finalize" if not mismatch else "Synthesizer",
                    issues=mismatch, note="The draft's ruling is compared with the Resolver's decision."), 0, "ok" if not mismatch else "warn"))
                if not mismatch:
                    outcome = "verified"
                    break
                if revisions >= self.max_revisions:
                    break
                revisions, issues = revisions + 1, mismatch
            if outcome == "unverified":                     # never shown as an answer
                if decision is None:
                    decision = resolver.resolve(question, prep["rules"], as_of, prep["region"], prep["min_score"])
                last = (review or {}).get("issues") or (rounds[-1]["issues"] if rounds else [])
                res = self._unresolved(decision, [], "unverified", f"The answer could not be verified against the sources after {revisions} revision(s): " + "; ".join(last[:3]))
                draft = None
            elif outcome in ("verified", "unchecked"):
                res = decision if decision is not None else resolver.resolve(question, prep["rules"], as_of, prep["region"], prep["min_score"], apply_exception=False)
            elif outcome == "unavailable":
                res = decision if decision is not None else (resolver.resolve(question, prep["rules"], as_of, prep["region"], prep["min_score"]))
            else:                                           # not_needed: the Resolver's own result (not covered, needs clarification, nothing current)
                res = decision if decision is not None else resolver.resolve(question, prep["rules"], as_of, prep["region"], prep["min_score"])
        else:
            trace.append(_step("synthesize", "Synthesize the draft", dict(skipped="Nothing to verify."), 0, "skipped"))
            trace.append(_step("resolve", "Resolver: apply the trust rules", dict(status=res["status"], reason=res["reason"], rule_applied=res["rule_applied"], steps=res["steps"],
                                                                                  note="Decided before any draft was needed."), 0, "skipped" if res["status"] == "NOT_COVERED" else "warn"))

        # ---- Finalize
        t = time.perf_counter()
        contradictions = self._explain(review["contradictions"], res) if review else []
        if review:
            review = dict(review, contradictions=contradictions)
        calc = None
        if draft and res["status"] in ANSWERED and app and app["status"] == "pick" and res.get("winners"):
            rel = app["relations"].get(res["winners"][0]["chunk_id"]) or next(iter(app["relations"].values()), None)
            if rel:
                calc = calculate(rel, (u or {}).get("facts") or [], res["final_value"] or "")
        guarded = []
        if draft:
            text = draft["answer"]
            if review and res["status"] in ANSWERED:                  # a quantity in the paragraph that no source or computation states: build the answer from verified claims
                allowed = [question] + ([calc["sentence"]] if calc else []) + [p["text"] for p in (self.critic.passage(v["chunk_id"]) for v in labels.values()) if p]
                guarded = [f"{n:g} {u_}" for n, u_ in unsupported_values(text, allowed)]
                built = assemble(review["claims"]) if guarded else ""
                if built:
                    text = built
            text += " " + calc["sentence"] if calc else ""
        elif outcome == "unavailable":
            text = f"The answer could not be written. {error}"
        elif res["status"] == "NEEDS_CLARIFICATION" and clarification and clarification["field"] == "facts":
            text = res["reason"] + " " + clarification["prompt"]
        elif res["status"] == "NEEDS_CLARIFICATION" and clarification:
            text = res["reason"] + f" Which {'staff group or product' if clarification['field'] == 'subject' else clarification['field']} do you mean?"
        else:
            text = res["reason"]
        cited = [dict(label=k, chunk_id=v["chunk_id"], doc_uid=v["doc_uid"], doc_id=v["doc_id"], clause_no=v["clause_no"], role=v["role"]) for k, v in labels.items()]
        escalated_flag = res["status"] == "UNRESOLVED"
        claims = review["claims"] if review else []
        answer = dict(status=res["status"], final_value=res["final_value"], text=text, rule_applied=res["rule_applied"], reason=res["reason"], cited_sources=cited,
                      escalated=escalated_flag, outcome=outcome, writer=writer_label, claims=claims)
        trace.append(_step("finalize", "Finalize: cite and set the status", dict(status=res["status"], outcome=outcome, escalated=escalated_flag, cited=len(cited), checked_numbers=("every number in the answer is in a source" if not guarded else "not in any source: " + ", ".join(guarded) + "; the answer was built from the verified claims")),
                           (time.perf_counter() - t) * 1000, "ok" if outcome in ("verified", "not_needed") else "warn"))
        passport = None
        if tg.audit is not None:
            t = time.perf_counter()
            passport = tg.audit.append(build_passport(
                question, prep["as_of"], prep["region"],
                dict(retriever=dataclasses.asdict(tg.rc), resolver_policy=res["policy"], min_score=tg.min_score, llm=writer_label, trust_config_version=tg.trust_version,
                     nli_model=self.nli.name, entail_threshold=self.critic.entail, contradict_threshold=self.critic.contradict, order="retrieve, synthesize, critic, resolver"),
                dict(routed_rules=[dict(rule_key=k, score=s) for k, s in prep["rules"]], top_results=[list(k) for k in prep["keys"]]),
                res, answer, llm_meta, dict(retrieval=prep["retrieval_ms"], resolve=prep["resolve_ms"], llm=llm_meta.get("seconds")),
                critic=dict(outcome=outcome, rounds=rounds, claims=claims, contradictions=contradictions, nli_pairs=(review or {}).get("nli_pairs"))))
            trace.append(_step("passport", "Passport: write the hash-chained record", dict(hash=passport["hash"], trust_config_version=tg.trust_version), (time.perf_counter() - t) * 1000))
        return dict(answer=answer, resolution=res, passport_hash=passport["hash"] if passport else None, trace=trace, prep=prep, labels=labels,
                    clarification=clarification, outcome=outcome, rounds=rounds, review=review, error=error, understanding=u_full, part_question=focus, calculation=calc, applicability=app)

    # ------------------------------------------------------------------ used by the evaluation: check one given draft
    def verify_draft(self, question: str, prep: dict, draft: dict, labels: dict, res: dict) -> dict:
        """The Critic's review of a given draft, then the comparison with the Resolver's decision. route is 'pass' or 'revise'."""
        review = self.critic.review(question, prep, draft, labels, res["top_rule"], prep["as_of"])
        mismatch = check_rulings(draft, labels, res) if review["route"] == "pass" else []
        route = "revise" if review["route"] == "revise" or mismatch else "pass"
        return dict(review, route=route, issues=review["issues"] + mismatch)
