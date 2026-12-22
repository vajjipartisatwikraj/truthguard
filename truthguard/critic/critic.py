"""Critic engine: reviews the drafted answer, diagnoses what is wrong, and sends it back for revision.

Deterministic first (no LLM is needed). Sub-components, as in the architecture:
  citation checker   do the cited labels / clauses exist in the retrieved evidence?
  claim decomposer   the answer becomes value, scope and time claims
  Defender           evidence that supports each claim
  Challenger         independent counter-evidence: other versions of the rule, and other rules the question may be about
  temporal + scope   is each cited clause in force on the as-of date and in scope (shared logic with the Resolver)
  Judge              one verdict per answer, rules first

Verdicts and what happens next:
  SUPPORTED          pass
  CANNOT_RESOLVE     the Resolver declined (tie, unknown date, loop, missing region, not covered); accepted as is
  WRONG_RULE         independent rankers prefer a different rule than the one answered -> revise with that rule
  SCOPE_EXCEPTION    the question names a group the clause makes an exception for -> revise with the exception applied
  INSUFFICIENT       the rankers do not agree on which rule the question is about -> not covered, no answer
  DRAFT_WRONG        the answer does not match its cited evidence (used by check_draft)

The independent rankers are the rule router's own views: field-aware BM25, vector search, their fusion, and the
cross-encoder. The router finally follows the cross-encoder alone; the Critic asks whether the four agree (Borda count).
"""
from __future__ import annotations

import json
import re
from collections import defaultdict
from typing import Optional

from ..retrieval.query import STOP
from ..resolver import NONE_IN_FORCE
from ..core.values import normalize

ANSWERED = ("CONSISTENT", "CONFLICT_RESOLVED")
VOTERS = ("ce", "fused", "vector", "bm25")
EXPLICIT_NOT_COVERED = ("not_in_force", "scope")


def _tokens(text: str) -> set:
    return {t for t in re.findall(r"[a-z0-9]+", (text or "").lower()) if t not in STOP}


class Critic:
    def __init__(self, resolver, margin: float = float("inf"), insufficient_threshold: Optional[float] = None,
                 scope_overlap: float = 0.6, max_rounds: int = 2):
        # margin = inf switches the ranker-vote alignment check off (default): on dev it fixed 1 and broke 3, because the
        # cross-encoder is a better ranker than the majority of the other three.
        self.resolver, self.margin = resolver, margin
        self.insufficient_threshold, self.scope_overlap, self.max_rounds = insufficient_threshold, scope_overlap, max_rounds

    # ------------------------------------------------------------------ helpers
    def _grp(self, rule_key: Optional[str]):
        r = self.resolver.rules.get(rule_key) if rule_key else None
        return (r["topic"], r["subject"]) if r else None

    def alignment(self, rankings: dict, answer_rule: Optional[str]) -> dict:
        """Do the independent rankers agree that the answered rule is what the question is about? (Borda count over rule groups)"""
        ans = self._grp(answer_rule)
        scores, tops = defaultdict(float), []
        for name in VOTERS:
            groups = []
            for rk in rankings.get(name) or []:
                g = self._grp(rk)
                if g and g not in groups:
                    groups.append(g)
            for i, g in enumerate(groups[:5]):
                scores[g] += 5 - i
            if groups:
                tops.append(groups[0])
        leader = max(scores, key=lambda g: (scores[g], g == ans)) if scores else None   # a tie keeps the answered rule
        return dict(answer_group=ans, leader_group=leader, voters=len(tops),
                    margin=(scores[leader] - scores.get(ans, 0.0)) if leader else 0.0,
                    agreement=(sum(t == ans for t in tops) / len(tops)) if tops else None)

    def _exception_group(self, res: dict) -> Optional[str]:
        for w in res["winners"][:1]:
            if w.get("exception"):
                return json.loads(w["exception"]).get("group")
        return None

    # ------------------------------------------------------------------ judge
    def judge(self, question: str, res: dict, rankings: dict, as_of) -> dict:
        status = res["status"]
        v = dict(verdict="SUPPORTED", action="pass", status=status, claims=[], defender=None, challenger=None, alignment=None, reason="")
        if status in ANSWERED:
            val = res["final_value"]
            support = [w for w in res["winners"]
                       if (val == NONE_IN_FORCE and w["value"] == "WITHDRAWN") or normalize(w["value"]) == normalize(val)
                       or (w.get("exception") and normalize(json.loads(w["exception"]).get("value_text")) == normalize(val))]
            v["claims"] = [dict(kind="value", value=val), dict(kind="time", as_of=str(as_of)),
                           dict(kind="scope", region=res.get("region"))]
            v["defender"] = dict(supporting_clauses=[w["chunk_id"] for w in support], supported=bool(support))
            counter = [o for o in res["others"] if o["why"] in ("in conflict", "in a supersession loop")]
            v["challenger"] = dict(unexcluded_counter_evidence=[o["chunk_id"] for o in counter],
                                   excluded_with_reason=len(res["others"]) - len(counter))
            if not support:
                return {**v, "verdict": "DRAFT_WRONG", "action": "regenerate", "reason": "the answer value is not backed by a cited clause"}
        else:
            v["verdict"], v["reason"] = "CANNOT_RESOLVE", res["reason"]
        top = res.get("top_rule")
        if top and not (status == "NOT_COVERED" and res.get("rule_applied") in EXPLICIT_NOT_COVERED) and rankings:
            a = self.alignment(rankings, top)
            v["alignment"] = a
            if a["leader_group"] and a["leader_group"] != a["answer_group"] and a["margin"] >= self.margin:
                return {**v, "verdict": "WRONG_RULE", "action": "switch_rule", "target_group": a["leader_group"],
                        "reason": f"the independent rankers prefer another rule (margin {a['margin']:g})"}
            if (status in ANSWERED and self.insufficient_threshold is not None and a["agreement"] is not None
                    and a["agreement"] <= self.insufficient_threshold):
                return {**v, "verdict": "INSUFFICIENT", "action": "insufficient",
                        "reason": f"the rankers agree on the rule for only {a['agreement']:.0%} of their votes"}
        grp = self._exception_group(res) if status in ANSWERED else None
        if grp and res["final_value"] == res["winners"][0]["value"]:           # general value given, an exception exists
            gt = _tokens(grp)
            if gt and len(gt & _tokens(question)) / len(gt) >= self.scope_overlap:
                return {**v, "verdict": "SCOPE_EXCEPTION", "action": "apply_exception",
                        "reason": f"the question appears to concern '{grp}', which the clause treats as an exception"}
        return v

    # ------------------------------------------------------------------ revise loop
    def _reroute(self, target_group, rankings: dict, routed: list) -> list:
        order, seen = [], set()
        for name in VOTERS:
            for rk in rankings.get(name) or []:
                if rk not in seen and self._grp(rk) == target_group:
                    seen.add(rk)
                    order.append((rk, None))
        return order + [(rk, s) for rk, s in routed if rk not in seen]

    def review(self, question: str, prep: dict) -> dict:
        """Judge, and if needed revise (at most max_rounds); stops early when a revision changes nothing."""
        res, routed, as_of, region = prep["res"], list(prep["rules"]), prep["as_of"], prep["region"]
        rankings, trace, seen = prep.get("rankings", {}), [], set()
        for rnd in range(self.max_rounds + 1):
            v = self.judge(question, res, rankings, as_of)
            v["round"], v["answered_rule"] = rnd, res.get("top_rule")
            trace.append(v)
            seen.add(self._grp(res.get("top_rule")))
            if v["action"] == "pass" or rnd == self.max_rounds:
                break
            if v["action"] == "switch_rule":
                if v["target_group"] in seen:
                    break
                routed = self._reroute(v["target_group"], rankings, routed)
                res = self.resolver.resolve(question, routed, as_of, region, prep.get("min_score"))
            elif v["action"] == "apply_exception":
                res = self.resolver.resolve(question, routed, as_of, region, prep.get("min_score"), apply_exception=True)
            elif v["action"] == "insufficient":
                res = self.resolver._result("NOT_COVERED", rule="not_covered", top_rule=res.get("top_rule"), others=res["others"],
                                            steps=res["steps"] + ["critic: the independent rankers disagree about which rule this is"],
                                            reason="The independent rankers disagree about which rule the question concerns, so it is treated as not covered.")
                break
            else:
                break
        return dict(res=res, trace=trace)

    # ------------------------------------------------------------------ check a given draft (used to test the Critic on corrupted drafts)
    def check_draft(self, question: str, prep: dict, draft: dict) -> dict:
        """draft = {value: text, cited: [chunk ids]}. Returns SUPPORTED or REJECTED with the issues found."""
        res, as_of, rankings = prep["res"], prep["as_of"], prep.get("rankings", {})
        retrieved = {w["chunk_id"] for w in res["winners"]} | {o["chunk_id"] for o in res["others"]}
        for rk, _ in prep["rules"]:
            retrieved |= {c["chunk_id"] for c in self.resolver._clauses(rk)}
        winners = {w["chunk_id"] for w in res["winners"]}
        issues = []
        if not draft["cited"]:
            issues.append("no_citation")
        for cid in draft["cited"]:
            c = self.resolver.clause_by_chunk(cid) if cid in retrieved else None
            if c is None:
                issues.append("fake_citation")
                continue
            dv, cv = normalize(draft["value"]), normalize(c["value_text"])
            ex = normalize(json.loads(c["exception"]).get("value_text")) if c.get("exception") else None
            if draft["value"] is not None and not (draft["value"] == NONE_IN_FORCE and c["value_text"] == "WITHDRAWN"):
                if dv is None:
                    issues.append("value_unreadable")          # a value the Critic cannot read cannot be verified
                elif dv != cv and dv != ex:
                    issues.append("value_mismatch")
            if c["status"] == "DRAFT" or (c["eff"] and c["eff"] > as_of) or (c["exp"] and c["exp"] < as_of):
                issues.append("out_of_force")
            if winners and cid not in winners:
                issues.append("not_applicable")
            a = self.alignment(rankings, c["rule_key"]) if rankings else None
            if a and a["leader_group"] != self._grp(c["rule_key"]) and a["margin"] >= self.margin:
                issues.append("wrong_rule")
        return dict(verdict="REJECTED" if issues else "SUPPORTED", issues=sorted(set(issues)))
