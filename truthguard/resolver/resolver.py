"""Resolver: decide which source wins, or say it cannot be resolved. Deterministic; no LLM.

Order (policy 'authority_gate', the default):
  0. filter      drop drafts; drop rules not in force on the as-of date (not yet effective, expired);
                 keep a rule whose date is unknown, flagged as unknown
  1. explicit    a document that replaces / amends / withdraws / temporarily overrides another wins,
                 whatever its authority; a loop of such links cannot be resolved
  2. authority   a document without an explicit link cannot override one of higher authority
  3. date        among equal authority the later effective date wins
  4. otherwise   same date, unknown date -> UNRESOLVED
Policy 'date_first' skips step 2 and uses authority only to break date ties.
Scope: rules that differ only by region are different rules; a missing region triggers a clarification.
"""
from __future__ import annotations

import json
import re
import sqlite3
from collections import defaultdict
from datetime import date
from typing import Optional

from ..config import Config
from ..core.values import value_key
from ..ingestion.metadata import parse_date

LINK_TYPES = ("replaces", "amends", "withdraws", "temporarily_overrides")
NONE_IN_FORCE = "NONE_IN_FORCE"


class Resolver:
    def __init__(self, cfg: Optional[Config] = None, policy: str = "authority_gate",
                 authority_by_type: Optional[dict] = None, link_types: Optional[tuple] = None):
        """authority_by_type overrides the authority level per document type (1 = highest);
        link_types limits which explicit links count as supersession (default: all four)."""
        self.cfg, self.policy = cfg or Config(), policy
        self.authority_by_type = dict(authority_by_type or {})
        self.link_types = tuple(link_types) if link_types is not None else LINK_TYPES
        self.db = sqlite3.connect(str(self.cfg.db_path))
        self.db.row_factory = sqlite3.Row
        self.rules = {r["rule_key"]: dict(r) for r in self.db.execute("SELECT * FROM rules")}
        self.regions = sorted({r["region"] for r in self.rules.values() if r["region"]})
        self.links = [dict(r) for r in self.db.execute(
            "SELECT from_uid, to_uid, type FROM links WHERE explicit=1 AND resolved=1") if r["type"] in self.link_types]

    def close(self):
        self.db.close()

    def detect_region(self, question: str) -> Optional[str]:
        words = set(question.replace(",", " ").replace("?", " ").replace(".", " ").split())
        found = [r for r in self.regions if r in words]
        return found[0] if len(found) == 1 else None

    def clause_by_chunk(self, chunk_id: str) -> Optional[dict]:
        r = self.db.execute(
            "SELECT c.chunk_id, c.doc_uid, c.clause_no, c.text, c.value_text, c.exception, c.rule_key, d.doc_id, d.title, d.doc_type, "
            "d.authority, d.status, d.effective_date, d.expiry_date FROM chunks c JOIN documents d ON c.doc_uid=d.doc_uid "
            "WHERE c.chunk_id=? AND c.kind='clause'", (chunk_id,)).fetchone()
        if not r:
            return None
        c = dict(r)
        c["eff"] = parse_date(r["effective_date"]) if r["effective_date"] else None
        c["exp"] = parse_date(r["expiry_date"]) if r["expiry_date"] else None
        self._apply_authority(c)
        return c

    def _apply_authority(self, c: dict) -> None:
        if c.get("doc_type") in self.authority_by_type:
            c["authority"] = self.authority_by_type[c["doc_type"]]

    def _clauses(self, rule_key: str) -> list:
        only = getattr(self, "_only", None)
        if only is not None:
            ids = sorted(only)
            rows = self.db.execute(
                "SELECT c.chunk_id, c.doc_uid, c.clause_no, c.text, c.value_text, c.exception, c.rule_key, d.doc_id, d.title, d.doc_type, "
                "d.authority, d.status, d.effective_date, d.expiry_date FROM chunks c JOIN documents d ON c.doc_uid=d.doc_uid "
                f"WHERE c.chunk_id IN ({','.join('?' * len(ids))}) AND c.kind='clause' AND d.near_dup_of IS NULL", ids).fetchall()
        else:
            rows = self.db.execute(
            "SELECT c.chunk_id, c.doc_uid, c.clause_no, c.text, c.value_text, c.exception, c.rule_key, d.doc_id, d.title, d.doc_type, "
            "d.authority, d.status, d.effective_date, d.expiry_date FROM chunks c JOIN documents d ON c.doc_uid=d.doc_uid "
            "WHERE c.rule_key=? AND c.kind='clause' AND d.near_dup_of IS NULL", (rule_key,)).fetchall()
        out = []
        for r in rows:
            c = dict(r)
            c["eff"] = parse_date(r["effective_date"]) if r["effective_date"] else None
            c["exp"] = parse_date(r["expiry_date"]) if r["expiry_date"] else None
            self._apply_authority(c)
            out.append(c)
        return out

    def live_rules(self, as_of=None) -> set:
        """Rule keys that at least one document outside drafts states and that is in force on the date (not yet effective or expired
        documents do not count). A rule that only such documents state cannot be the answer to anything."""
        day = (as_of or date.today()).isoformat()
        return {r[0] for r in self.db.execute(
            "SELECT DISTINCT c.rule_key FROM chunks c JOIN documents d ON d.doc_uid=c.doc_uid WHERE c.rule_key IS NOT NULL AND d.status != 'DRAFT' "
            "AND d.near_dup_of IS NULL AND (d.effective_date IS NULL OR d.effective_date <= ?) AND (d.expiry_date IS NULL OR d.expiry_date >= ?)", (day, day))}

    def family(self, rule_keys, as_of=None, limit: int = 40) -> list:
        """Every clause, in documents that are in force on the date, of the given rules and of every other rule on the same topics, with
        its group, value, kind and conditions. Which of them applies to a given person depends on the group and the conditions each one names
        (answering/applicability.py). One entry per clause: a document often gives several values for one rule under different conditions."""
        if isinstance(rule_keys, str):
            rule_keys = [rule_keys]
        topics = {(self.rules[k]["topic"] or "").strip().lower() for k in rule_keys if k in self.rules}
        keys = [k for k, r in self.rules.items() if (r["topic"] or "").strip().lower() in topics]
        if not keys:
            return []
        has_cond = "conditions" in {r[1] for r in self.db.execute("PRAGMA table_info(chunks)")}
        sel = "c.value_kind, c.conditions" if has_cond else "'number' AS value_kind, NULL AS conditions"
        day = (as_of or date.today()).isoformat()
        marks = ",".join("?" * len(keys))
        rows = self.db.execute(
            f"SELECT c.chunk_id, c.rule_key, c.text, c.value_text, {sel}, d.doc_id, d.effective_date FROM chunks c JOIN documents d ON d.doc_uid=c.doc_uid "
            f"WHERE c.rule_key IN ({marks}) AND d.status != 'DRAFT' AND d.near_dup_of IS NULL AND c.value_text IS NOT NULL AND c.kind='clause' "
            "AND (d.effective_date IS NULL OR d.effective_date <= ?) AND (d.expiry_date IS NULL OR d.expiry_date >= ?) "
            "ORDER BY d.effective_date DESC, c.ord LIMIT ?", (*keys, day, day, limit)).fetchall()
        out = []
        for row in rows:
            r = self.rules[row["rule_key"]]
            out.append(dict(rule_key=row["rule_key"], chunk_id=row["chunk_id"], subject=r["subject"], region=r["region"], value=row["value_text"],
                            kind=row["value_kind"] or "number", conditions=json.loads(row["conditions"]) if row["conditions"] else [],
                            evidence=re.sub(r"\s+", " ", row["text"] or "")[:220], doc_id=row["doc_id"], effective_date=row["effective_date"]))
        return out

    def use_only(self, chunk_ids, special=None) -> None:
        """Limit every later clause lookup (scope, resolve, the Critic's staleness check) to these clauses, or lift the limit with None.
        Used after the applicability step has decided which clauses are written for the person asking."""
        self._only = set(chunk_ids) if chunk_ids is not None else None
        self._special = set(special or [])             # clauses written for a particular group, place or role (the model's reading)

    _CONDITION = re.compile(r"\b(except\w*|carve[- ]?out|unless|provided|subject to|approval|waiver|exempt\w*|may retain|only if|if)\b", re.I)
    _GENERIC = {"requirement", "policy", "rule", "limit", "entitlement", "allowance", "period"}

    def conditions(self, doc_uids: list, skip_ids: list, rule_key: str, limit: int = 3) -> list:
        """Other passages of the winning document(s) that limit or make an exception to the rule: a carve-out for a named group,
        an approval it needs, a distance it applies within. The rule's own clause states the general value; these say when it changes."""
        if not doc_uids:
            return []
        toks = {w for w in re.findall(r"[a-z]{4,}", self.rules[rule_key]["topic"].lower()) if w not in self._GENERIC}
        marks = ",".join("?" * len(doc_uids))
        rows = self.db.execute(
            "SELECT c.chunk_id, c.doc_uid, c.clause_no, c.text, c.value_text, c.exception, c.rule_key, d.doc_id, d.title, d.doc_type, "
            f"d.authority, d.status, d.effective_date, d.expiry_date FROM chunks c JOIN documents d ON c.doc_uid=d.doc_uid WHERE c.doc_uid IN ({marks}) "
            "ORDER BY c.chunk_id", list(doc_uids)).fetchall()
        seen, hits = set(skip_ids), []
        for r in rows:
            low = (r["text"] or "").lower()
            key = re.sub(r"\W+", " ", low)[:80]
            if r["chunk_id"] in seen or key in seen or len(low) < 40:
                continue
            if not toks or sum(t in low for t in toks) < max(1, (len(toks) + 1) // 2) or not self._CONDITION.search(r["text"] or ""):
                continue                              # about the same thing (at least half of the topic's words) and states a condition
            seen.add(key)
            hits.append(dict(r, text=(r["text"] or "")[:500]))
        for c in hits:
            c["eff"] = parse_date(c["effective_date"]) if c["effective_date"] else None
            c["exp"] = parse_date(c["expiry_date"]) if c["expiry_date"] else None
            self._apply_authority(c)
        return [self._brief(c) for c in hits[:limit]]

    @staticmethod
    def _brief(c: dict, why: str = "") -> dict:
        return dict(chunk_id=c["chunk_id"], doc_uid=c["doc_uid"], doc_id=c["doc_id"], title=c["title"], doc_type=c["doc_type"], text=c["text"][:300],
                    authority=c["authority"], clause_no=c["clause_no"], value=c["value_text"],
                    effective_date=c["effective_date"], expiry_date=c["expiry_date"], status=c["status"], why=why,
                    exception=c.get("exception"), rule_key=c.get("rule_key"))

    def _result(self, status, value=None, rule="", reason="", winners=(), others=(), steps=(), **extra) -> dict:
        return dict(status=status, final_value=value, rule_applied=rule, reason=reason, winners=list(winners),
                    others=list(others), steps=list(steps), policy=self.policy, **extra)

    def scope(self, question: str, routed: list, region: Optional[str] = None, min_score: Optional[float] = None) -> tuple:
        """The steps before any trust rule: is there a rule, is it confident enough, which region.
        Returns (rule_key, early_result, steps, clauses). `early_result` is set when no answer can be attempted."""
        steps: list = []
        if not routed:
            return None, self._result("NOT_COVERED", rule="not_covered", reason="No rule matches the question.", steps=steps), steps, []
        top, top_score = routed[0]
        if min_score is not None and top_score is not None and top_score < min_score:
            return None, self._result("NOT_COVERED", rule="not_covered", top_rule=top, top_score=top_score, steps=steps,
                                reason=f"The closest rule scored {top_score:.2f}, below the confidence threshold {min_score:.2f}."), steps, []
        # ---- scope: rules that differ only by region
        t, s = self.rules[top]["topic"], self.rules[top]["subject"]
        group = [rk for rk, _ in routed if self.rules[rk]["topic"] == t and self.rules[rk]["subject"] == s]
        regional = [rk for rk in group if self.rules[rk]["region"]]
        if len(regional) > 1:
            match = [rk for rk in regional if self.rules[rk]["region"] == region] if region else []
            if not match:
                opts = ", ".join(sorted(self.rules[rk]["region"] for rk in regional))
                if region:
                    return None, self._result("NOT_COVERED", rule="scope", top_rule=top, top_score=top_score, steps=steps,
                                        reason=f"No rule for region {region}; rules exist for {opts}."), steps, []
                return None, self._result("NEEDS_CLARIFICATION", rule="scope_missing", top_rule=top, top_score=top_score, steps=steps,
                                    reason=f"The answer depends on the region ({opts}); the question does not say which."), steps, []
            rule_key = match[0]
            steps.append(f"scope: region {region} selects the rule for that region")
        else:
            rule_key = top
            if self.rules[rule_key]["region"] and region and self.rules[rule_key]["region"] != region:
                return None, self._result("NOT_COVERED", rule="scope", top_rule=top, top_score=top_score, steps=steps,
                                    reason=f"The rule applies to {self.rules[rule_key]['region']}, not {region}."), steps, []
        clauses = self._clauses(rule_key)
        if not clauses:
            return None, self._result("NOT_COVERED", rule="not_covered", top_rule=rule_key, steps=steps, reason="No stored clause for the matched rule."), steps, []
        return rule_key, None, steps, clauses

    def stale_reasons(self, rule_key: str, as_of: date) -> dict:
        """chunk_id -> why a clause is out of date, for the Critic's staleness check. Only facts about dates, approval status
        and explicit replace/amend/withdraw links; no trust rule (authority, which date wins) is applied here."""
        why: dict = {}
        keep = []
        for c in self._clauses(rule_key):
            if c["status"] == "DRAFT":
                why[c["chunk_id"]] = "draft, not approved"
            elif c["eff"] and c["eff"] > as_of:
                why[c["chunk_id"]] = f"not yet effective (from {c['eff']})"
            elif c["exp"] and c["exp"] < as_of:
                why[c["chunk_id"]] = f"expired on {c['exp']}"
            else:
                keep.append(c)
        uids = {c["doc_uid"] for c in keep}
        beaten: dict = defaultdict(set)
        for l in self.links:
            if l["from_uid"] in uids and l["to_uid"] in uids and l["from_uid"] != l["to_uid"]:
                beaten[l["to_uid"]].add((l["from_uid"], l["type"]))
        loop = {u for u in uids if any(u in {x for x, _ in beaten.get(f, set())} for f, _ in beaten.get(u, set()))}
        for c in keep:
            if beaten.get(c["doc_uid"]) and c["doc_uid"] not in loop:
                why[c["chunk_id"]] = "superseded by an explicit link (" + "/".join(sorted({t for _, t in beaten[c["doc_uid"]]})) + ")"
        return why

    def resolve(self, question: str, routed: list, as_of: date, region: Optional[str] = None,
                min_score: Optional[float] = None, apply_exception: bool = False) -> dict:
        rule_key, early, steps, clauses = self.scope(question, routed, region, min_score)
        if early is not None:
            return early
        top, top_score = routed[0]
        all_values = {value_key(c["value_text"]) for c in clauses}
        others: list = []

        # ---- 0. filter
        keep = []
        for c in clauses:
            if c["status"] == "DRAFT":
                others.append(self._brief(c, "draft, not approved")); steps.append(f"filter: {c['doc_id'] or c['title']} is a draft")
            elif c["eff"] and c["eff"] > as_of:
                others.append(self._brief(c, f"not yet effective (from {c['eff']})")); steps.append(f"filter: {c['doc_id']} takes effect {c['eff']}, after {as_of}")
            elif c["exp"] and c["exp"] < as_of:
                others.append(self._brief(c, f"expired on {c['exp']}")); steps.append(f"filter: {c['doc_id']} expired {c['exp']}")
            else:
                keep.append(c)
        if not keep:
            return self._result("NOT_COVERED", rule="not_in_force", top_rule=rule_key, others=others, steps=steps,
                                reason=f"No version of the rule is in force on {as_of}.")
        # ---- 0b. one document, several values: they complement each other (a general rule and its exception, a rule and its threshold),
        # so they are not versions competing for the same place. One clause represents the document in the comparison (a clause written for a
        # particular group first, then one of the rule the question was matched to); the others are shown with it if the document wins.
        special = getattr(self, "_special", set())
        by_doc: dict = {}
        for c in keep:
            by_doc.setdefault(c["doc_uid"], []).append(c)
        extras, keep = [], []
        for cs in by_doc.values():
            if len({value_key(c["value_text"]) for c in cs}) > 1:
                cs = sorted(cs, key=lambda c: (c["chunk_id"] not in special, c.get("rule_key") != rule_key))
                keep.append(cs[0])
                extras += [e for e in cs[1:] if value_key(e["value_text"]) != value_key(cs[0]["value_text"])]
            else:
                keep += cs
        if extras:
            all_values = {value_key(c["value_text"]) for c in clauses if c["chunk_id"] not in {e["chunk_id"] for e in extras}}
            steps.append("one document gives several values: " + ", ".join(sorted({e["doc_id"] or e["title"] for e in extras})) + " (they complement each other)")
        # ---- 1. explicit links
        uids = {c["doc_uid"] for c in keep}
        beaten_by: dict = defaultdict(set)
        for l in self.links:
            if l["from_uid"] in uids and l["to_uid"] in uids and l["from_uid"] != l["to_uid"]:
                beaten_by[l["to_uid"]].add((l["from_uid"], l["type"]))
        loop = [u for u in uids if any(u in {x for x, _ in beaten_by.get(f, set())} for f, _ in beaten_by.get(u, set()))]
        if loop:
            docs = [c for c in keep if c["doc_uid"] in loop]
            steps.append("links: two documents each claim to replace the other")
            return self._result("UNRESOLVED", rule="supersession_loop", top_rule=rule_key, winners=[], others=others + [self._brief(c, "in a supersession loop") for c in docs],
                                steps=steps, reason="Documents supersede each other in a loop; the order cannot be determined.")
        explicit_used = False
        rem = []
        for c in keep:
            if beaten_by.get(c["doc_uid"]):
                by = sorted({t for _, t in beaten_by[c["doc_uid"]]})
                past = {"replaces": "replaced", "amends": "amended", "withdraws": "withdrawn", "temporarily_overrides": "temporarily overridden"}
                others.append(self._brief(c, "superseded by an explicit link (" + "/".join(by) + ")"))
                steps.append(f"links: {c['doc_id'] or c['title']} is {' and '.join(past.get(t, t) for t in by)} by a later document")
                explicit_used = True
            else:
                rem.append(c)
        # ---- withdrawal that is still standing
        if any(c["value_text"] == "WITHDRAWN" for c in rem):
            w = [c for c in rem if c["value_text"] == "WITHDRAWN"]
            return self._result("CONFLICT_RESOLVED" if len(all_values) > 1 else "CONSISTENT", NONE_IN_FORCE, "withdrawal",
                                "The clause was withdrawn and no replacement applies.", winners=[self._brief(c, "withdrawal") for c in w],
                                others=others, steps=steps, top_rule=rule_key)
        distinct = {value_key(c["value_text"]) for c in rem}
        decided_by = "explicit_supersession" if explicit_used else ""
        # ---- 2. authority gate / 3. date
        def auth(c):
            return c["authority"] if c["authority"] is not None else 99
        if len(distinct) > 1 and self.policy == "authority_gate":
            best = min(auth(c) for c in rem)
            gated = [c for c in rem if auth(c) == best]
            for c in rem:
                if auth(c) != best:
                    others.append(self._brief(c, "lower authority than another source in force"))
                    steps.append(f"authority: {c['doc_type']} {c['doc_id'] or ''} cannot override a higher-authority source")
            if len(gated) < len(rem):
                decided_by = "authority_gate"
            rem = gated
            distinct = {value_key(c["value_text"]) for c in rem}
        if len(distinct) > 1:
            unknown = [c for c in rem if c["eff"] is None]
            if unknown:
                steps.append("date: a conflicting source has no date, so the order is unknown")
                return self._result("UNRESOLVED", rule="unknown_date", top_rule=rule_key, winners=[],
                                    others=others + [self._brief(c, "in conflict") for c in rem], steps=steps,
                                    reason="Sources of the same authority disagree and at least one has no date.")
            latest = max(c["eff"] for c in rem)
            top_c = [c for c in rem if c["eff"] == latest]
            if len({value_key(c["value_text"]) for c in top_c}) > 1:
                if self.policy == "date_first":
                    best = min(auth(c) for c in top_c)
                    top_c = [c for c in top_c if auth(c) == best]
                if len({value_key(c["value_text"]) for c in top_c}) > 1:
                    steps.append(f"date: sources of equal authority share the date {latest} and disagree")
                    return self._result("UNRESOLVED", rule="tie", top_rule=rule_key, winners=[],
                                        others=others + [self._brief(c, "in conflict") for c in top_c], steps=steps,
                                        reason=f"Sources of equal authority with the same effective date ({latest}) give different values.")
            for c in rem:
                if c not in top_c:
                    others.append(self._brief(c, f"older version (effective {c['eff']})"))
                    steps.append(f"date: {c['doc_id']} (effective {c['eff']}) is older than {latest}")
            rem = top_c
            decided_by = decided_by or "effective_date"
        winners = rem + [e for e in extras if e["doc_uid"] in {w["doc_uid"] for w in rem}]
        value = winners[0]["value_text"]
        # an exception clause: use the exception value when the question names the exception group
        exc = json.loads(winners[0]["exception"]) if winners[0].get("exception") else None
        if exc and exc.get("group") and (apply_exception or exc["group"].lower() in question.lower()):
            value = exc["value_text"]
            steps.append(f"exception: the question concerns '{exc['group']}'")
        status = "CONSISTENT" if len(all_values) == 1 else "CONFLICT_RESOLVED"
        reason = ("All retrieved sources state the same value." if status == "CONSISTENT" else
                  {"explicit_supersession": "A later document explicitly replaces or amends the other version.",
                   "authority_gate": "A lower-authority document cannot override one of higher authority.",
                   "effective_date": f"Among sources of equal authority the version effective latest applies on {as_of}."}.get(decided_by, "The other versions are not in force on the as-of date."))
        return self._result(status, value, "no_conflict" if status == "CONSISTENT" else (decided_by or "not_in_force"), reason,
                            winners=[self._brief(c, "applies") for c in winners], others=others, steps=steps, top_rule=rule_key,
                            top_score=top_score, as_of=str(as_of), region=region)
