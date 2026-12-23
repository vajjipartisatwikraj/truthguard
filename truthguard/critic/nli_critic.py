"""The Critic agent: tries to break the Synthesizer's draft, claim by claim, with NLI. It runs BEFORE the Resolver.

  C1 Citation check   do the cited labels exist, and do the numbers in a claim appear in the passages it cites?
  C2 Cross-check      NLI between passages about the same rule: which of them contradict each other?
  C3 Split claims     one fact per claim (a claim with two different values is not atomic)
  C4 Argue each claim for each claim, passages that SUPPORT it and passages that CONTRADICT it (NLI: premise = passage,
                      hypothesis = claim), among the cited passages, the other versions of the rule and a fresh corpus search
  C5 Date and scope   is a cited passage out of date (draft, not yet effective, expired, replaced by a later document)? does an
                      exception for a group named in the question apply?
  Judge               a verdict per claim, then one route:
                        pass     the draft goes on to the Resolver, together with what the Critic found
                        revise   the draft goes back to the Synthesizer with the specific problems

The Critic establishes FACTS: what is entailed, what contradicts, what is out of date. It does not decide which source wins; that is
the Resolver's job (authority, which date wins, ties), applied afterwards to the conflicts found here.
NLI is only asked about passages that are about the same rule, because an NLI model calls unrelated sentences contradictions.
"""
from __future__ import annotations

import dataclasses
import json
import re
import time
from typing import Optional

from ..core.values import n_values, normalize, values_in
from ..retrieval.relevance import words
from ..synthesizer.propose import names_group


BAD_CITE = ("uncited", "fake_citation", "value_not_in_source")      # "not_atomic" is advisory: a claim a cited passage entails is supported, whatever it contains


def _flatten(text: str) -> str:
    """Letters and digits only, lower case: what two copies of one sentence share however the spaces, dashes and quotes differ."""
    return re.sub(r"[\W_]+", " ", (text or "").lower()).strip()


def _premises(text: str) -> list:
    """The passage as a whole and, when it has several sentences, each sentence on its own. An entailment model reads a claim against ONE
    sentence far better than against a paragraph: a sentence quoted word for word scored 0.52 against the paragraph it came from."""
    whole = _sentence(text)
    parts = [s.strip() for s in re.split(r"(?<=[.!?])\s+", whole) if len(s.strip()) >= 12]
    return [whole] + (parts if len(parts) > 1 else [])


def closest_sentence(claim: str, texts: list) -> Optional[str]:
    """The sentence of the cited passages that shares most words with the claim, so that a rejected claim can be restated in the source's own
    words. None when nothing is close."""
    words = lambda s: set(re.findall(r"[a-z0-9]+", (s or "").lower()))
    want, best, score = words(claim), None, 0.0
    for t in texts:
        for s in re.split(r"(?<=[.!?])\s+|\s*\|\s*|\n", _sentence(t or "")):
            have = words(s)
            if len(s.strip()) < 12 or not have:
                continue
            j = len(want & have) / len(want | have)
            if j > score:
                best, score = s.strip(), j
    return best if score >= 0.25 else None


def _sentence(text: str) -> str:
    """A table row "Item | value | value" read as one sentence ("Item: value; value."): the entailment model reads sentences far better than cells."""
    if " | " not in (text or ""):
        return text
    cells = [c.strip() for c in text.split(" | ") if c.strip()]
    return f"{cells[0]}: " + "; ".join(cells[1:]) + "." if len(cells) > 1 else text


class NLICritic:
    def __init__(self, resolver, retriever, rc, nli, entail: float = 0.8, contradict: float = 0.8, search_k: int = 6, context_k: int = 6):
        self.resolver, self.R, self.nli = resolver, retriever, nli
        self.rc = dataclasses.replace(rc, route=False)                      # a plain search over every chunk for the "argue" step
        self.entail, self.contradict, self.search_k, self.context_k = entail, contradict, search_k, context_k
        self._passages: dict = {}
        self._stale: dict = {}

    # ------------------------------------------------------------------ passages and staleness
    def passage(self, chunk_id: str) -> Optional[dict]:
        if chunk_id not in self._passages:
            r = self.resolver.db.execute(
                "SELECT c.chunk_id, c.doc_uid, c.kind, c.clause_no, c.text, c.rule_key, c.value_text, c.exception, d.doc_id, d.title, d.doc_type, "
                "d.authority, d.status, d.effective_date, d.expiry_date FROM chunks c JOIN documents d ON c.doc_uid=d.doc_uid WHERE c.chunk_id=?",
                (chunk_id,)).fetchone()
            self._passages[chunk_id] = dict(r) if r else None
        return self._passages[chunk_id]

    def key_to_chunk(self, key) -> Optional[str]:
        uid, second = key[0], key[1]
        if second and ":" in str(second):
            return second
        r = self.resolver.db.execute("SELECT chunk_id FROM chunks WHERE doc_uid=? AND clause_no=? ORDER BY (kind='clause') DESC LIMIT 1", (uid, second)).fetchone()
        return r["chunk_id"] if r else None

    def stale_map(self, rule_key: str, as_of) -> dict:
        k = (rule_key, str(as_of))
        if k not in self._stale:
            self._stale[k] = self.resolver.stale_reasons(rule_key, as_of)
        return self._stale[k]

    def in_force(self, p: dict, as_of) -> tuple:
        """(not out of date?, why). A clause: dates, approval and explicit replace/amend links. A paragraph: its document's status and dates."""
        if p["rule_key"] and p["kind"] == "clause" and p["rule_key"] in self.resolver.rules:
            why = self.stale_map(p["rule_key"], as_of).get(p["chunk_id"])
            return (False, why) if why else (True, "in force")
        if p["status"] == "DRAFT":
            return False, "draft, not approved"
        eff, exp, a = p["effective_date"], p["expiry_date"], str(as_of)
        if eff and eff > a:
            return False, f"not yet effective (from {eff})"
        if exp and exp < a:
            return False, f"expired on {exp}"
        return True, "in force"

    # ------------------------------------------------------------------ relatedness
    def _about(self, p: dict, rule: dict) -> bool:
        """Is this passage about the rule being answered? A clause carries the rule it states, so it is exact. A paragraph
        (FAQ, notice) has none, so it must name the whole topic and the whole subject: "cancellation fee" is not "change fee",
        and an NLI model happily calls the two contradictory ("USD 60" against "USD 200")."""
        if p["rule_key"]:
            return p["rule_key"] == rule.get("rule_key")
        tw, sw, pw = words(rule["topic"]), words(rule["subject"]), words(p["text"])
        return bool(tw) and tw <= pw and (not sw or sw <= pw)

    def _related(self, a: dict, b: dict, rule: dict) -> bool:
        if a["rule_key"] and a["rule_key"] == b["rule_key"]:
            return True
        return self._about(a, rule) and self._about(b, rule)

    @staticmethod
    def _label(p: dict) -> str:
        return f"{p['doc_id'] or 'undated document'} clause {p['clause_no'] or '-'}"

    @staticmethod
    def _brief(p: dict, **extra) -> dict:
        return dict(chunk_id=p["chunk_id"], doc_uid=p["doc_uid"], doc_id=p["doc_id"], title=p["title"], doc_type=p["doc_type"], clause_no=p["clause_no"],
                    authority=p["authority"], effective_date=p["effective_date"], expiry_date=p["expiry_date"], status=p["status"], text=p["text"][:240],
                    kind=p["kind"], **extra)

    # ------------------------------------------------------------------ the review
    def review(self, question: str, prep: dict, draft: dict, labels: dict, rule_key: str, as_of) -> dict:
        t0 = time.perf_counter()
        rule = dict(self.resolver.rules.get(rule_key, {}), rule_key=rule_key)
        claims = [dict(c) for c in draft["claims"]]
        per = {c["id"]: dict(c, reasons=[], entailed_by=[], contradicted_by=[], verdict="SUPPORTED", in_force=None) for c in claims}
        steps, calls0 = [], self.nli.calls
        lab_pass = {k: self.passage(v["chunk_id"]) for k, v in labels.items()}
        region = prep.get("region")

        # ---- C1 citation check
        t = time.perf_counter()
        c1 = []
        for c in claims:
            if c["kind"] == "fact":
                if not c["cites"]:
                    c1.append((c["id"], "uncited", "The claim cites no source."))
                    continue
                bad = [s for s in c["cites"] if s not in labels]
                if bad:
                    c1.append((c["id"], "fake_citation", f"The claim cites {', '.join(bad)}, which is not one of the sources."))
                    continue
                stated, have = set(values_in(c["text"])), set()
                for s in c["cites"]:
                    p = lab_pass[s]
                    have |= set(values_in(p["text"])) | ({normalize(p["value_text"])} if p["value_text"] else set())
                if stated - have:
                    c1.append((c["id"], "value_not_in_source", "A value in the claim does not appear in the passage it cites."))
            else:
                bad = [s for s in c.get("prevails", []) + c.get("superseded", []) if s not in labels]
                if bad:
                    c1.append((c["id"], "fake_citation", f"The ruling names {', '.join(bad)}, which is not one of the sources."))
        stray = sorted(set(re.findall(r"\[(S\d+)\]", draft["answer"])) - set(labels))
        if stray:
            c1.append(("answer", "fake_citation", f"The answer cites {', '.join(stray)}, which is not one of the sources."))
        for cid, code, msg in c1:
            if cid in per:
                per[cid]["reasons"].append((code, msg))
        steps.append(dict(key="citation_check", title="Citation check", ms=(time.perf_counter() - t) * 1000, status="fail" if c1 else "ok",
                          detail=dict(claims_checked=len(claims), problems=[dict(claim=a, code=b, message=m) for a, b, m in c1])))

        # ---- C2 cross-check passages against each other (NLI)
        t = time.perf_counter()
        ev = {v["chunk_id"]: lab_pass[k] for k, v in labels.items()}
        for key in prep.get("keys", [])[: self.context_k + len(ev)]:
            cid = self.key_to_chunk(key)
            if cid and cid not in ev and len(ev) < len(labels) + self.context_k and self.passage(cid):
                ev[cid] = self.passage(cid)
        plist = list(ev.values())
        pairs = [(a, b) for i, a in enumerate(plist) for b in plist[i + 1:] if self._related(a, b, rule)]
        scores = self.nli.predict([x for a, b in pairs for x in ((_sentence(a["text"]), _sentence(b["text"])), (_sentence(b["text"]), _sentence(a["text"])))]) if pairs else []
        contradictions = []
        for i, (a, b) in enumerate(pairs):
            s1, s2 = scores[2 * i], scores[2 * i + 1]
            con = max(s1["contradiction"], s2["contradiction"])
            if con >= self.contradict:
                (fa, wa), (fb, wb) = self.in_force(a, as_of), self.in_force(b, as_of)
                contradictions.append(dict(a=self._brief(a, in_force=fa, why=wa), b=self._brief(b, in_force=fb, why=wb), contradiction=round(con, 3)))
        both_live = [c for c in contradictions if c["a"]["in_force"] and c["b"]["in_force"]]
        label_of = {v["chunk_id"]: k for k, v in labels.items()}
        in_pair = {x["chunk_id"] for ab in pairs for x in ab}
        retrieved = []
        for x in plist:
            ok, why = self.in_force(x, as_of)
            retrieved.append(self._brief(x, label=label_of.get(x["chunk_id"]), in_force=ok, why=why, compared=x["chunk_id"] in in_pair))
        steps.append(dict(key="cross_check", title="Cross-check passages (NLI)", ms=(time.perf_counter() - t) * 1000, status="warn" if both_live else "ok",
                          detail=dict(passages=len(plist), retrieved=retrieved, related_pairs=len(pairs), contradictions=contradictions, nli_threshold=self.contradict,
                                      for_the_resolver=len(both_live), note="Contradictions between passages that are both still current go to the Resolver, which decides by the trust rules.")))

        # ---- C3 split claims
        t = time.perf_counter()
        for c in claims:
            if c["kind"] == "fact" and n_values(c["text"]) > 1:
                per[c["id"]]["reasons"].append(("not_atomic", "The claim states more than one value; one fact per claim."))
        facts = [c for c in claims if c["kind"] == "fact"]
        steps.append(dict(key="split_claims", title="Split into claims", ms=(time.perf_counter() - t) * 1000, status="ok",
                          detail=dict(claims=[dict(id=c["id"], kind=c["kind"], text=c["text"], cites=c.get("cites", [])) for c in claims])))

        # ---- C4 argue each claim: pro and con search with NLI
        t = time.perf_counter()
        argued = {}
        for c in facts:
            cited = {labels[s]["chunk_id"] for s in c["cites"] if s in labels}
            cand: dict = {cid: (self.passage(cid), "cited") for cid in cited}
            for k, v in labels.items():
                if v["chunk_id"] not in cand:
                    cand[v["chunk_id"]] = (self.passage(v["chunk_id"]), "same rule")
            try:
                found = self.R.search(c["text"], self.rc)[: self.search_k * 2]
            except Exception:
                found = []
            for key in found:
                cid = self.key_to_chunk(key)
                p = self.passage(cid) if cid else None
                if p and cid not in cand and self._about(p, rule):
                    cand[cid] = (p, "search")
                if sum(1 for _, how in cand.values() if how == "search") >= self.search_k:
                    break
            cand = {k: v for k, v in cand.items() if v[0]}
            ids = list(cand)
            quoted = {i for i in ids if _flatten(c["text"]) and _flatten(c["text"]) in _flatten(cand[i][0]["text"])}      # the claim is in the passage word for word
            flat = [(pr, c["text"]) for i in ids if i not in quoted for pr in _premises(cand[i][0]["text"])]
            raw = iter(self.nli.predict(flat) if flat else [])
            sc = []
            for i in ids:                                  # the best sentence of each passage speaks for it
                if i in quoted:
                    sc.append(dict(entailment=1.0, contradiction=0.0, neutral=0.0, label="entailment", exact_quote=True))
                    continue
                own = [next(raw) for _ in _premises(cand[i][0]["text"])]
                best = max(own, key=lambda s: s["entailment"])
                sc.append(dict(best, contradiction=max(s["contradiction"] for s in own)))
            pro, con = [], []
            for i, s in zip(ids, sc):
                p, how = cand[i]
                fa, why = self.in_force(p, as_of)
                row = self._brief(p, via=how, entailment=s["entailment"], contradiction=s["contradiction"], in_force=fa, why=why,
                                  label=next((k for k, v in labels.items() if v["chunk_id"] == i), None))
                if s["entailment"] >= self.entail:
                    pro.append(row)
                if s["contradiction"] >= self.contradict:
                    con.append(row)
            argued[c["id"]] = dict(pro=pro, con=con, cited=cited, checked=len(ids))
        steps.append(dict(key="argue_claims", title="Argue each claim (pro and con)", ms=(time.perf_counter() - t) * 1000, status="ok",
                          detail=dict(claims=[dict(id=k, checked=v["checked"], supporting=len(v["pro"]), contradicting=len(v["con"]), pro=v["pro"], con=v["con"])
                                              for k, v in argued.items()], entail_threshold=self.entail, contradict_threshold=self.contradict)))

        # ---- C5 date and scope
        t = time.perf_counter()
        notes, apply_exception = [], None
        for c in facts:
            a = argued[c["id"]]
            rows = [r for r in a["pro"] + a["con"] if r["chunk_id"] in a["cited"]]
            per[c["id"]]["in_force"] = any(r["in_force"] for r in rows) if rows else None
        if rule.get("region") and region and rule["region"] != region:
            notes.append(f"The rule is for {rule['region']}; the question is about {region}.")
        for v in labels.values():                                              # a group named in the question that has its own value
            exc = json.loads(v["exception"]) if v.get("exception") else None
            if exc and exc.get("group") and names_group(question, exc["group"]) and v["chunk_id"] not in self.stale_map(rule_key, as_of):
                apply_exception = exc["group"]
                notes.append(f"The question names '{exc['group']}', for which the clause gives its own value.")
                break
        steps.append(dict(key="date_scope", title="Date and scope", ms=(time.perf_counter() - t) * 1000, status="warn" if notes else "ok",
                          detail=dict(as_of=str(as_of), region=region, notes=notes, out_of_date={k: self.stale_map(rule_key, as_of)[v["chunk_id"]] for k, v in labels.items() if v["chunk_id"] in self.stale_map(rule_key, as_of)},
                                      claims=[dict(id=c["id"], role=c.get("role"), in_force=per[c["id"]]["in_force"]) for c in facts])))

        # ---- Judge
        t = time.perf_counter()
        stale_labels = {k for k, v in labels.items() if self.stale_map(rule_key, as_of).get(v["chunk_id"])}
        external = []
        for c in claims:
            p = per[c["id"]]
            if c["kind"] == "ruling":
                bad = [s for s in c.get("prevails", []) if s in stale_labels]
                if bad:
                    p["verdict"] = "UNSUPPORTED"
                    p["reasons"].append(("stale_proposal", f"The ruling says {', '.join(bad)} prevails, but that source is out of date: {self.stale_map(rule_key, as_of)[labels[bad[0]]['chunk_id']]}."))
                continue
            a = argued[c["id"]]
            cited_pro = [r for r in a["pro"] if r["chunk_id"] in a["cited"]]
            cited_con = [r for r in a["con"] if r["chunk_id"] in a["cited"]]
            p["entailed_by"], p["contradicted_by"] = a["pro"], a["con"]
            if any(code in BAD_CITE for code, _ in p["reasons"]):
                p["verdict"] = "UNSUPPORTED"
            elif not cited_pro:
                p["verdict"] = "UNSUPPORTED"
                near = closest_sentence(c["text"], [(self.passage(i) or {}).get("text", "") for i in a["cited"]])
                p["reasons"].append(("not_entailed", "No cited passage entails the claim." + (" A cited passage contradicts it." if cited_con else "")
                                     + (f' State it in the source\'s own words, for example: "{near}"' if near else "")))
            elif c.get("role") == "applies" and not any(r["in_force"] for r in cited_pro):
                p["verdict"] = "STALE"
                p["reasons"].append(("stale", f"The cited passage is out of date: {cited_pro[0]['why']}."))
            if p["verdict"] == "SUPPORTED":
                p["reasons"] = [r for r in p["reasons"] if r[0] != "not_atomic"]
            if c.get("role") == "applies" and p["verdict"] == "SUPPORTED":
                for r in a["con"]:        # passages outside this rule's own versions that are current and disagree: the Resolver weighs them by authority
                    if r["via"] == "search" and r["in_force"] and r["chunk_id"] not in a["cited"]:
                        external.append(dict(claim=c["id"], passage=r))
        bad = [c for c in claims if per[c["id"]]["verdict"] in ("UNSUPPORTED", "STALE")]
        answer_problem = any(c[0] == "answer" for c in c1)
        route, issues = "pass", []
        if bad or answer_problem:
            route = "revise"
            issues = [f"{cid}: {msg}" for cid in per for _, msg in per[cid]["reasons"]] + [m for a, _, m in c1 if a == "answer"]
        counts: dict = {}
        for c in claims:
            counts[per[c["id"]]["verdict"]] = counts.get(per[c["id"]]["verdict"], 0) + 1
        steps.append(dict(key="judge", title="Judge", ms=(time.perf_counter() - t) * 1000, status="ok" if route == "pass" else "warn",
                          detail=dict(route=route, verdicts=counts, issues=issues, goes_to="Resolver" if route == "pass" else "Synthesizer",
                                      passed_on=dict(conflicts_between_current_versions=len(both_live), current_passages_outside_the_rule=len(external), exception_group=apply_exception))))
        return dict(
            route=route, issues=issues, apply_exception=bool(apply_exception), exception_group=apply_exception, steps=steps, contradictions=contradictions,
            external=external, claims=[{k: v for k, v in per[c["id"]].items() if k != "reasons"} | dict(reasons=[dict(code=a, message=m) for a, m in per[c["id"]]["reasons"]]) for c in claims],
            nli_pairs=self.nli.calls - calls0, seconds=round(time.perf_counter() - t0, 2))
