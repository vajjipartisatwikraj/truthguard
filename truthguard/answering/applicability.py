"""Which rule on this topic applies to THIS person?

A topic often has several rules: one for everyone, one for a grade, one for people within a distance, a carve-out for a role. The
question says who is asking ("I live 55 km away", "I am a Band 3 engineer", "hired in March 2025"). The earlier steps pulled those facts
out of the question (answering/understand.py). This step sets them against each rule's group and conditions.

  * A number or a date in a condition is compared with the person's number or date IN CODE (60 km against 55 km). The language model
    never does arithmetic.
  * Everything else (is a "Senior Software Engineer" in "Grade 3 to 4 staff"? is "associate" a "junior" role?) is one language-model
    call for all the rules of the topic together.
  * A condition about a process (an approval, a form) is not a fact about the person. The rule is then CONDITIONAL: the answer gives the
    general value and says what the exception needs.
  * If the answer depends on a fact the person did not give, the person is asked for that fact, not guessed about.

Nothing here is specific to one organisation or subject.
"""
from __future__ import annotations

import json
import re
from typing import Optional

from ..ingestion.metadata import parse_date
from ..ingestion.rules import parse_value

VERDICTS = ("yes", "no", "unknown")
RELATIONS = ("at_least", "at_most", "cap")

PROMPT = """A person asks a question about policy. Several rules on the same topic exist, each for a group and under conditions.
Decide, for each rule, whether it applies to THIS person, using only the facts they stated. Do not guess a fact they did not state.

Question: {question}
Facts the person stated: {facts}

Rules:
{rules}

For each rule give:
- "about": "yes" only if this rule's VALUE answers what the question asks (the same matter, even under another name, for another group, place or
  period). "no" if it is about a different matter, even a closely related one: the length of a period is not the notice given during it, an
  amount is not the time it is paid. Rules about a different matter are listed only because their names are close.
- "group": "yes" if the person belongs to the rule's group (a role, grade, job family or division; "associate" can be a junior grade, "Band 3"
  is inside "Band 3 to 4"), "no" if they clearly do not, "unknown" if the facts do not settle it (a missing fact, or a role that is similar to a listed one but not the
  same). A group that names everyone is "yes". A rule tagged with a region applies only to people in that region: decide from the place the person
  named (a city or a country; Kolkata is in India, not in the US) and answer "no" when it is elsewhere.
- "conditions": one entry per condition, in order: "yes" or "no" or "unknown" from the facts; "procedural" if the condition is a step the
  person takes (an approval, a form, a request) and not a fact about them. {decided}
- "special": true if this rule is written for a particular group, place, role or circumstance (an addendum, a regional rule, an exception), false if
  it is the general rule for everyone.
- "exception_of": the id of another listed rule that this one is a special case or exception of (a narrower group, place or circumstance that
  is treated differently from the general rule), or null. A newer or older VERSION of the same rule is not an exception: use null.
- "missing": only if the answer is "unknown" because a fact the person could still state is absent, a short name of that fact ("hire date",
  "grade"); null when it is a matter of interpretation.
{compare}
Return JSON only: {{"rules": [{{"id": 0, "about": "yes", "group": "yes", "conditions": [], "special": false, "exception_of": null, "missing": null{compare_field}}}]}}"""

COMPARE = """- "relation": the person gave a number to check against the rule's value. Say how the value is meant: "at_least" (the person's number must
  reach it), "at_most" (the person's number must not exceed it), "cap" (it is the most that counts of what the person holds), or null."""


_QTY = re.compile(r"(?<![\w.])(\d[\d,]*(?:\.\d+)?)\s*([A-Za-z]+)")
_UNITS = {"kilometer": "km", "kilometers": "km", "kilometre": "km", "kilometres": "km", "kms": "km", "mile": "mi", "miles": "mi", "mi": "mi",
          "d": "days", "day": "days", "days": "days", "hr": "hours", "hrs": "hours", "hour": "hours", "hours": "hours", "week": "weeks", "weeks": "weeks",
          "month": "months", "months": "months", "year": "years", "years": "years"}


def _num(text: str):
    """(number, unit) for a quantity such as "60 km" or "120d": any word after the number is taken as the unit."""
    n, unit = parse_value(re.sub(r"(\d)\s*d\b", r"\1 days", text or ""))
    if n is not None and unit:
        return n, unit
    m = _QTY.search(text or "")
    if not m:
        return None, None
    word = m.group(2).lower()
    return float(m.group(1).replace(",", "")), _UNITS.get(word, word)


def numeric_verdict(cond: dict, facts: list) -> Optional[str]:
    """yes/no when a condition on a date or a number can be checked in code against exactly one fact, else None."""
    rel, val = cond.get("relation"), cond.get("value") or ""
    cd = parse_date(val)
    if cd:                                                            # a date: compare with the one date the person gave
        dated = [d for d in (parse_date(f["value"]) for f in facts) if d]
        if len(dated) == 1 and rel in ("before", "after", "equals", "at least", "at most", "less than", "more than"):
            d = dated[0]
            ok = (rel in ("before", "less than") and d < cd) or (rel in ("after", "more than") and d > cd) or (rel == "equals" and d == cd) or \
                 (rel == "at least" and d >= cd) or (rel == "at most" and d <= cd)
            return "yes" if ok else "no"
        return None
    cn, cu = _num(val)
    if cn is not None and cu and rel in ("within", "at most", "at least", "equals", "less than", "more than", "before", "after"):
        same = [n for n, u in (_num(f["value"]) for f in facts) if n is not None and u == cu]
        if len(same) == 1:
            n = same[0]
            return "yes" if ((rel in ("within", "at most") and n <= cn) or (rel in ("less than", "before") and n < cn) or (rel in ("more than", "after") and n > cn)
                             or (rel == "at least" and n >= cn) or (rel == "equals" and n == cn)) else "no"
    return None

def already_stated(missing: str, facts: list) -> bool:
    """Does one of the person's stated facts speak of what the model says is missing ("distance from site" and "distance_from_office")?"""
    words = lambda s: {w for w in re.findall(r"[a-z]{4,}", (s or "").lower().replace("_", " "))}
    need = words(missing)
    return bool(need) and any(need & (words(f["name"]) | words(f["quote"])) for f in facts)


def decide(question: str, facts: list, family: list, answer_type: str, client, preferred_key: Optional[str] = None) -> dict:
    """Decide which clauses apply to this person, or say what is missing. `family` (Resolver.family) has one entry per clause."""
    out = dict(status="skip", pick=None, pick_key=None, applicable=[], special=[], also=[], caveats=[], ask=None, verdicts={}, relations={}, note="", calls=0)
    # a number the person gave in the same unit as a rule's value is worth checking against it, however the question is worded
    fact_units = {u for n, u in (_num(f["value"]) for f in facts) if n is not None and u}
    needs_compare = bool(fact_units & {_num(it["value"])[1] for it in family if it.get("kind") == "number"}) or (answer_type == "compare" and bool(fact_units))
    if not family or (len(family) == 1 and not family[0]["conditions"] and not needs_compare):
        out["note"] = "one rule, no conditions"
        return out
    by_code: dict = {}
    lines = []
    for i, it in enumerate(family):
        conds = it["conditions"]
        for j, c in enumerate(conds):
            v = numeric_verdict(c, facts)
            if v:
                by_code[(i, j)] = v
        cond_txt = "; ".join(f"{c['attribute']} {c['relation']} {c['value']}" + (f" [already checked: {by_code[(i, j)]}]" if (i, j) in by_code else "")
                             for j, c in enumerate(conds)) or "none"
        where = f", region {it['region']}" if it.get("region") else ""
        lines.append(f"[{i}] group: {it['subject']}{where}; conditions: {cond_txt}; value: {it['value']}; from: \"{it['evidence']}\"")
    fact_txt = "; ".join(f"{f['name']}: {f['value']}" for f in facts) or "none"
    prompt = PROMPT.format(question=question, facts=fact_txt, rules="\n".join(lines), compare=COMPARE if needs_compare else "",
                           compare_field=', "relation": null' if needs_compare else "",
                           decided="Conditions marked [already checked] are decided; repeat that answer.")
    parsed, _raw, meta = client.generate_json(prompt, 2048)
    out["calls"] = 1
    if not isinstance(parsed, dict) or not isinstance(parsed.get("rules"), list):
        out["note"] = f"the language model gave no usable answer ({meta.get('error') or 'unreadable reply'})"
        return out
    by_id = {}
    for r in parsed["rules"]:
        if isinstance(r, dict):
            try:
                by_id[int(r.get("id"))] = r
            except (TypeError, ValueError):
                pass
    states = {}
    for i, it in enumerate(family):
        r = by_id.get(i, {})
        group = r.get("group") if r.get("group") in VERDICTS else "unknown"
        conds = r.get("conditions") if isinstance(r.get("conditions"), list) else []
        cv = []
        for j in range(len(it["conditions"])):
            v = by_code.get((i, j)) or (str(conds[j]).lower() if j < len(conds) else "unknown")
            cv.append(v if v in VERDICTS + ("procedural",) else "unknown")
        if r.get("about") == "no" or group == "no" or "no" in cv:
            state = "no"
        elif group == "unknown" or "unknown" in cv:
            state = "unknown" if r.get("missing") else "possible"       # nothing the person could add: say that the exception may apply
        elif "procedural" in cv:
            state = "conditional"
        else:
            state = "yes"
        states[it["chunk_id"]] = state
        missing = r.get("missing") or None
        if missing and already_stated(missing, facts):          # the person said it; the model could not use it, so the rule is only possible
            missing = None
            state = "possible" if state == "unknown" else state
        states[it["chunk_id"]] = state
        exc = r.get("exception_of")
        exc = family[exc]["chunk_id"] if isinstance(exc, int) and not isinstance(exc, bool) and 0 <= exc < len(family) and exc != i else None
        out["verdicts"][it["chunk_id"]] = dict(group=group, conditions=cv, state=state, missing=missing, exception_of=exc,
                                              special=bool(r.get("special")) or exc is not None)
        if needs_compare and r.get("relation") in RELATIONS:
            out["relations"][it["chunk_id"]] = r["relation"]
    yes = [it for it in family if states[it["chunk_id"]] == "yes"]               # newest document first, as Resolver.family returns them
    unknown = [it for it in family if states[it["chunk_id"]] == "unknown"]
    out["caveats"] = [it["chunk_id"] for it in family if states[it["chunk_id"]] in ("conditional", "possible")]
    # A clause that is an exception to another clause that also applies replaces it, and replaces that rule's other versions (an
    # addendum for one country beats the general rule and all its versions). A newer version of the same rule is not an exception.
    by_chunk = {it["chunk_id"]: it for it in family}
    general = {by_chunk[v["exception_of"]]["rule_key"] for k, v in out["verdicts"].items()
               if v["exception_of"] and states.get(k) == "yes" and states.get(v["exception_of"]) == "yes"}
    kept = [it for it in yes if it["rule_key"] not in general] or yes
    if yes:                                              # something applies: answer from it, and mention what might also apply
        out["caveats"] += [it["chunk_id"] for it in unknown if it["chunk_id"] not in out["caveats"]]
    if yes:
        # Every clause that applies competes: older and newer versions of a rule are ordered by authority and date, whatever name they carry. The
        # clauses written for a particular group are marked, so that inside one document they represent it before the general rule does.
        pick = next((it for it in kept if it["rule_key"] == preferred_key), kept[0])
        out.update(status="pick", pick=pick["chunk_id"], applicable=[it["chunk_id"] for it in kept],
                   special=[it["chunk_id"] for it in kept if out["verdicts"][it["chunk_id"]]["special"]])
    elif out["caveats"] and not unknown:                  # only exceptions that need a step exist: answer from the first, with its step
        out.update(status="pick", pick=out["caveats"][0], applicable=[out["caveats"][0]], caveats=out["caveats"][1:])
    elif unknown and any(out["verdicts"][it["chunk_id"]]["missing"] for it in unknown):
        it = next(it for it in unknown if out["verdicts"][it["chunk_id"]]["missing"])
        m = out["verdicts"][it["chunk_id"]]["missing"]
        out.update(status="ask", ask=dict(attribute=m, prompt=f"What is your {m}?"))
    else:
        out["status"] = "none"
    if out["pick"]:
        out["pick_key"] = next(it["rule_key"] for it in family if it["chunk_id"] == out["pick"])
    return out
