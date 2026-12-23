"""Reading rules out of free prose with a language model.

The sentence patterns in `rules.py` cover documents written as "The X for Y is V." Real documents say the same thing in their own
words ("subject to a 6-month cooling-off period before they may re-apply"), put values in tables, or state a requirement with no
number at all ("written approval is required"). A clause that states a value or a requirement but fits no pattern is sent here,
in batches, and comes back as structured facts: a topic, who it applies to, the value, what kind of value it is, when it applies
(conditions), an optional exception, and the sentence that says it.

Nothing here is written for one organisation or subject; the examples in the prompt are deliberately from unrelated fields.

The model is never trusted with a value. A fact is kept only if its value (and its evidence sentence) can be found in the clause
text it came from, and a condition only if its value is in the clause. Answers are cached by clause text, so ingesting the same
document again calls nothing. With no key configured nothing is guessed: a clause that states a value stays without a rule and is
reported in the review queue.
"""
from __future__ import annotations

import hashlib
import json
import re
import time
from pathlib import Path
from typing import Optional

from ..config import Config
from .models import ChunkRec, RuleInfo
from .rules import VAL_RE, _pre, make_rule_key, parse_value

PROMPT_VERSION = "v13"
REGIONS = {"EU", "US", "APAC", "UK"}
KINDS = ("number", "boolean", "text")
BOOLEAN_VALUES = ("allowed", "not allowed", "required", "not required")
RELATIONS = ("less than", "more than", "within", "at least", "at most", "equals", "one of", "before", "after", "between")
TIME_UNITS = {"days", "weeks", "months", "years", "hours", "minutes"}
MAX_CONDITIONS = 4

HEAD = """You read clauses from one policy document and extract every RULE they state, as structured facts.
A rule is something a person could ask about: a number with a unit (a limit, a duration, a rate), an amount of money, or a
requirement, permission, prohibition, approval or category stated in words. Skip definitions, headings, dates of effect, version
numbers and worked examples.

For each rule give:
- "id": the clause id given below
- "topic": what the rule is about, a short noun phrase in lowercase, without the group it applies to; use the plain words a reader would
  use, and the clause's own heading when it names the topic (examples: "password length", "expense approval", "visitor badge requirement",
  "annual leave entitlement")
- "subject": the group of people, products or things the rule is about, a short phrase (examples: "full-time employees", "contractors",
  "grade 3 to 4 staff", "orders above the limit"). A role, grade, product line or job family that the clause names is a group and must be
  kept as the subject. When the rule is about a thing (flights, hotel rooms, laptops) and the clause names no group of people, the subject is "all employees" and the thing belongs in the topic. Use "all employees" only when the clause names no group. Circumstances such as distance, place or date go in
  "conditions", never in the subject. When the heading a clause sits under names the group the whole section is about (a section for one
  country, one division, one grade), that group is the subject of every clause under it, even if the clause does not repeat it.
- "region": "EU", "US", "APAC" or "UK" only if the clause names that region, otherwise null
- "kind": "number", "boolean" or "text", and "value": the one value, as defined for the kind
 (every fact must have both "kind" and "value")
    number   a quantity; "value" is ONE value exactly as written ("6-month", "$1,000 USD", "30%"). If the clause gives the same quantity
             twice, in two units or two currencies ("$1,000 USD (or 60,000 in another currency)"), give the first one only.
    boolean  the clause only says that something is allowed, not allowed, required or not required; "value" is one of those four phrases.
             If it requires something specific (approval from a named person, a document, a test) use "text" and give that requirement.
    text     the value is a word or phrase (a tier, an approver, a document, a category); "value" is exactly as written in the clause
- "conditions": [] or the circumstances under which this value applies, each {"attribute": what the circumstance measures or names, in the
  clause's own terms (what the number is a number OF: a duration, a distance, an amount, a grade, a date, a place), "relation": one of
  less than / more than / at most / at least / within / equals / one of / before / after / between, "value": only the limit or the name,
  as written ("8 hours", "Band 3", "1 January 2025"), not a whole phrase}. "A flight under 8 hours" is {attribute: flight duration,
  relation: less than, value: 8 hours}. Do not turn the topic itself into a condition.
- "evidence": the sentence of the clause that states it, copied exactly
- "exception": null, or {"group": who is treated differently, "value": their value exactly as written}. A different value for a particular
  group belongs here, not in "value".
- "withdrawn": true only if the clause says the rule no longer applies

Rules: use only what the clause says; never invent or convert a value. One fact per value: a clause that gives an amount and when it is
paid states two rules, so give two facts with their own topics. If a clause states no rule, give nothing for it. Each clause comes with the
heading it sits under, which tells you the topic when the sentence is vague. In a table row, the first cell usually names the item or
group the row is about.
Return JSON only: {"facts": [ ... ]}"""


def build_prompt(title: str, items: list) -> str:
    lines = [HEAD, "", f"Document: {title or '(untitled)'}", "", "Clauses (a table row comes with its column headings):"]
    for it in items:
        row = f" [table columns: {it['hint']}] row:" if it.get("hint") else ""
        lines.append(f"[{it['id']}] under \"{it['where']}\":{row} {it['text']}")
    return "\n".join(lines)


def _flat(s: str) -> str:
    return re.sub(r"[\s\-–—]+", " ", (s or "").lower()).strip()


def _in_text(piece: str, text: str) -> bool:
    """Is this value (or sentence) really in the clause? Spelling of hyphens, spaces and money signs is ignored."""
    if not piece:
        return False
    if _flat(piece) in _flat(text):
        return True
    v = parse_value(piece)
    return v[0] is not None and any(parse_value(m.group(0)) == v for m in VAL_RE.finditer(_pre(text)))


def _read(value: str):
    """parse_value, also reading the short form "120d"."""
    return parse_value(re.sub(r"(\d)\s*d\b", r"\1 days", value))


def _clean_conditions(raw, text: str) -> list:
    """Keep a condition only if its value appears in the clause: the model may not add circumstances the document does not state."""
    out = []
    for c in raw if isinstance(raw, list) else []:
        if not isinstance(c, dict):
            continue
        attr = re.sub(r"\s+", " ", str(c.get("attribute") or "")).strip().lower()
        rel = str(c.get("relation") or "").strip().lower()
        val = re.sub(r"\s+", " ", str(c.get("value") or "")).strip()
        if attr and val and len(attr) <= 60 and len(val) <= 120 and _in_text(val, text):
            out.append(dict(attribute=attr, relation=rel if rel in RELATIONS else "equals", value=val))
    return out[:MAX_CONDITIONS]


def validate(fact: dict, text: str) -> Optional[dict]:
    """The cleaned fact, or None if it cannot be trusted."""
    topic = re.sub(r"\s+", " ", str(fact.get("topic") or "")).strip().lower()
    subject = re.sub(r"\s+", " ", str(fact.get("subject") or "")).strip()
    value = re.sub(r"\s+", " ", str(fact.get("value") or "")).strip()
    kind = fact.get("kind") if fact.get("kind") in KINDS else "number"
    withdrawn = bool(fact.get("withdrawn"))
    ev = str(fact.get("evidence") or "").strip()
    evidence = ev if ev and _flat(ev) in _flat(text) else None
    if not topic or not subject or not value or len(topic) > 90 or len(subject) > 90:
        return None
    if not withdrawn:
        if kind == "boolean":
            value = value.lower()
            if value not in BOOLEAN_VALUES or evidence is None:      # the words are the model's, so the sentence behind them must be real
                return None
        elif not _in_text(value, text):
            return None
        if kind == "number":
            if _read(value)[0] is None:
                kind = "text"
            elif re.search(r"\b(delay|period|window|duration)\b", topic) and _read(value)[1] not in TIME_UNITS:
                return None                    # a delay or period is a length of time, never an amount of money
    region = str(fact.get("region") or "").upper() or None
    exc = fact.get("exception")
    if isinstance(exc, dict) and exc.get("group") and exc.get("value") and _in_text(str(exc["value"]), text):
        exc = dict(group=str(exc["group"]).strip(), value_text=str(exc["value"]).strip())
        exc["value_num"], exc["unit"] = _read(exc["value_text"])
    else:
        exc = None
    return dict(topic=topic, subject=subject, region=region if region in REGIONS else None, value=value, kind=kind,
                conditions=_clean_conditions(fact.get("conditions"), text), evidence=evidence, exception=exc, withdrawn=withdrawn)


def one_per_currency(facts: list) -> list:
    """A row that gives one amount in two currencies ($2,500 | 75,000 rupees) states ONE rule; keep the first, so the second is not read as a conflict."""
    from .rules import CURRENCY
    money = set(CURRENCY.values())
    out, seen = [], {}
    for f in facts:
        unit = _read(f["value"])[1] if f["kind"] == "number" else None
        key = (f["topic"], f["subject"].lower(), json.dumps(f["conditions"], sort_keys=True))
        if unit in money and key in seen and seen[key] != unit:
            continue
        if unit in money:
            seen.setdefault(key, unit)
        out.append(f)
    return out


def to_rule(f: dict) -> RuleInfo:
    r = RuleInfo(topic=f["topic"], subject=f["subject"], region=f["region"], withdrawn=f["withdrawn"], exception=f["exception"],
                 value_kind=f["kind"], conditions=f["conditions"])
    r.value_text = "WITHDRAWN" if f["withdrawn"] else f["value"]
    r.value_num, r.unit = (None, None) if f["withdrawn"] or f["kind"] != "number" else _read(f["value"])
    r.rule_key = make_rule_key(r.topic, r.subject, None if f["withdrawn"] else r.region)
    return r


class _Cache:
    def __init__(self, cfg: Config):
        self.path = Path(cfg.data_dir) / "llm_cache" / "ingest_facts.json"
        try:
            self.data = json.loads(self.path.read_text(encoding="utf-8"))
        except Exception:
            self.data = {}
        self.dirty = False

    @staticmethod
    def key(model: str, title: str, where: str, text: str) -> str:
        return hashlib.sha256("\x1f".join((PROMPT_VERSION, model, title, where, text)).encode()).hexdigest()

    def save(self):
        if self.dirty:
            self.path.parent.mkdir(parents=True, exist_ok=True)
            self.path.write_text(json.dumps(self.data), encoding="utf-8")


def _client(cfg: Config):
    from ..core.llm import LLMClient
    models = (cfg.synth_model,) + ((cfg.synth_fallback_model,) if cfg.synth_fallback_model != cfg.synth_model else ())
    return LLMClient(models=models, timeout=cfg.gemma_timeout, retries=cfg.gemma_retries)


def _wants_rule(c: ChunkRec) -> bool:
    return any(f.startswith("needs_") for f in c.flags)


def enrich_rules(chunks: list, title: str, cfg: Config, client=None, emit=None, known: Optional[list] = None) -> dict:
    """Give a rule to every clause that states a value or a requirement but fits no sentence pattern. Edits `chunks` in place.
    Returns counts for the ingest log: candidates, facts kept, facts rejected, clauses left without a rule, calls, cached.
    `known` is accepted for old callers and ignored: names are made consistent across documents afterwards (canonical.py).
    """
    t0 = time.perf_counter()
    stats = dict(candidates=0, facts=0, rejected=0, unextracted=0, calls=0, cached=0, failed_calls=0, capped=0, model=None, note="")
    has_own_rules = any(c.rule and c.rule.topic for c in chunks)
    cand = [c for c in chunks
            if any(f in ("needs_rule", "needs_statement", "needs_statement:paragraph") for f in c.flags)
            or "needs_rule:paragraph" in c.flags]
    cap = int(getattr(cfg, "llm_extract_max", 200))
    if len(cand) > cap:
        stats["capped"] = len(cand) - cap
        cand = cand[:cap]
    cand_ids = {c.chunk_id for c in cand}
    value_ids = {c.chunk_id for c in cand if "needs_rule" in c.flags}
    stats["candidates"] = len(cand)

    def clear_flags():
        for c in chunks:
            c.flags = [f for f in c.flags if not f.startswith("needs_")]

    if not cand:
        clear_flags()
        return stats
    if not getattr(cfg, "llm_extraction", True):
        clear_flags()
        stats.update(unextracted=sum(c.kind == "clause" and c.chunk_id in value_ids for c in cand), note="language-model extraction is switched off")
        return stats
    cache = _Cache(cfg)
    model = cfg.synth_model
    stats["model"] = model
    found: dict = {}                                   # chunk_id -> validated facts
    todo: list = []
    for c in cand:
        k = cache.key(model, title, c.section, c.hint + "\x1e" + c.text)
        if k in cache.data:
            found[c.chunk_id] = [validate(f, c.text) for f in cache.data[k]]
            stats["cached"] += 1
        else:
            todo.append(c)
    if todo:
        try:
            llm = client or _client(cfg)
        except RuntimeError:
            llm = None
            stats["note"] = "no GEMINI_API_KEY, so clauses without a known sentence shape were not read"
        if llm is not None:
            size = max(1, int(getattr(cfg, "llm_extract_batch", 10)))
            for i in range(0, len(todo), size):
                batch = todo[i:i + size]
                items = [dict(id=f"c{j}", where=b.section, text=b.text, hint=b.hint) for j, b in enumerate(batch)]
                parsed, _raw, meta = llm.generate_json(build_prompt(title, items), 8192)
                stats["calls"] += 1
                if not parsed or not isinstance(parsed.get("facts"), list):
                    stats["failed_calls"] += 1
                    continue
                by_id: dict = {}
                for f in parsed["facts"]:
                    if isinstance(f, dict):
                        by_id.setdefault(str(f.get("id")), []).append(f)
                for j, b in enumerate(batch):
                    raw = by_id.get(f"c{j}", [])
                    found[b.chunk_id] = [validate(f, b.text) for f in raw]
                    cache.data[cache.key(model, title, b.section, b.hint + "\x1e" + b.text)] = raw
                    cache.dirty = True
                if meta.get("model"):
                    stats["model"] = meta["model"]
            cache.save()
    # put the facts into the chunk list
    out: list = []
    for c in chunks:
        facts = one_per_currency([f for f in found.get(c.chunk_id, []) if f])
        stats["rejected"] += len(found.get(c.chunk_id, [])) - len(facts)
        flagged = c.chunk_id in cand_ids
        c.flags = [f for f in c.flags if not f.startswith("needs_")]
        if not flagged:
            out.append(c)
            continue
        if not facts:
            # only a clause with a value that the model never read is a missed rule; one it read and found nothing in states no rule
            stats["unextracted"] += int(c.kind == "clause" and c.chunk_id not in found and c.chunk_id in value_ids)
            out.append(c)
            continue
        stats["facts"] += len(facts)
        if c.kind in ("paragraph", "table_row") and not c.clause_no:    # a rule found in prose or a table becomes a clause with a label
            c.kind = "clause"
            c.clause_no = c.label or f"P{c.chunk_id.rsplit(':p', 1)[-1].lstrip('0') or '0'}"
        if len(facts) == 1:
            c.rule = to_rule(facts[0])
            c.flags.append("read_by_model")
            out.append(c)
            continue
        full = c.text                                   # several values: one chunk per value, the whole clause kept for context
        keep = ChunkRec(c.chunk_id + ":ctx", c.doc_uid, "paragraph", full, section=c.section, page=c.page, order=0, flags=list(c.flags))
        base = c.clause_no
        for k, f in enumerate(facts, 1):
            out.append(ChunkRec(c.chunk_id if k == 1 else f"{c.chunk_id}:f{k}", c.doc_uid, "clause", f["evidence"] or full,
                                clause_no=base if k == 1 else f"{base}({k})", section=c.section, page=c.page, order=0,
                                rule=to_rule(f), flags=list(c.flags) + ["read_by_model"]))
        out.append(keep)
    for i, c in enumerate(out):
        c.order = i
    chunks[:] = out
    stats["seconds"] = round(time.perf_counter() - t0, 2)
    if emit:
        emit("llm_extract", {k: v for k, v in stats.items() if v not in ("", None)})
    return stats
