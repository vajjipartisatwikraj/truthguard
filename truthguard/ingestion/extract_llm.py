"""Reading rules out of free prose with a language model.

The sentence patterns in `rules.py` cover documents written as "The X for Y is V." Real documents say the same thing in
their own words ("subject to a 6-month cooling-off period before they may re-apply"). A clause that states a value but fits
no pattern is sent here, in batches, and comes back as structured facts: a topic, who it applies to, a region, the value, an
optional exception, and the sentence that says it.

The model is never trusted with a value. A fact is kept only if its value (and its evidence sentence) can be found in the
clause text it came from. Answers are cached by clause text, so ingesting the same document again calls nothing. With no key
configured nothing is guessed: the clause stays without a rule and is reported in the review queue.
"""
from __future__ import annotations

import hashlib
import json
import re
import time
from pathlib import Path
from typing import Optional

from ..config import Config
from .chunk import NEEDS_RULE
from .models import ChunkRec, RuleInfo
from .rules import VAL_RE, _pre, make_rule_key, parse_value

PROMPT_VERSION = "v2"
REGIONS = {"EU", "US", "APAC", "UK"}

HEAD = """You read clauses from one policy document and extract every RULE VALUE they state, as structured facts.
A rule value is a number with a unit, an amount of money, a percentage, a duration or a limit that a person could be asked about
("How long is the probation period?"). Skip definitions, dates of effect, version numbers and example figures.

For each rule value give:
- "id": the clause id given below
- "topic": what the value is about, a short noun phrase in lowercase, without the group it applies to
  (examples: "probation period", "annual leave entitlement", "remote work allowance", "referral bonus payment delay")
- "subject": who or what it applies to, a short phrase (examples: "full-time employees", "Band 1 to Band 6 employees",
  "Basic fares on domestic routes"). Use "all employees" when the clause applies to everyone in the document's scope.
- "region": "EU", "US", "APAC" or "UK" only if the clause names that region, otherwise null
- "value": ONE value, exactly as written in the clause (for example "6-month" or "$1,000 USD"). If the clause gives the same
  quantity twice, in two units or two currencies ("6-month (180 calendar days)", "$1,000 USD (or INR 60,000 in India)"), give the
  first one only. A different amount for a particular group belongs in "exception", not in "value".
- "evidence": the sentence of the clause that states it, copied exactly
- "exception": null, or {"group": who is treated differently, "value": their value exactly as written}
- "withdrawn": true only if the clause says the rule no longer applies

Rules: use only what the clause says; never invent or convert a value; one fact per value; if a clause states no rule value, give nothing for it.
Each clause comes with the heading it sits under, which tells you the topic when the sentence is vague.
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


def validate(fact: dict, text: str) -> Optional[dict]:
    """The cleaned fact, or None if it cannot be trusted."""
    topic = re.sub(r"\s+", " ", str(fact.get("topic") or "")).strip().lower()
    subject = re.sub(r"\s+", " ", str(fact.get("subject") or "")).strip()
    value = re.sub(r"\s+", " ", str(fact.get("value") or "")).strip()
    if not topic or not subject or not value or len(topic) > 90 or len(subject) > 90:
        return None
    if not fact.get("withdrawn") and not _in_text(value, text):
        return None
    region = str(fact.get("region") or "").upper() or None
    exc = fact.get("exception")
    if isinstance(exc, dict) and exc.get("group") and exc.get("value") and _in_text(str(exc["value"]), text):
        exc = dict(group=str(exc["group"]).strip(), value_text=str(exc["value"]).strip())
        exc["value_num"], exc["unit"] = parse_value(exc["value_text"])
    else:
        exc = None
    ev = str(fact.get("evidence") or "").strip()
    return dict(topic=topic, subject=subject, region=region if region in REGIONS else None, value=value,
                evidence=ev if ev and _flat(ev) in _flat(text) else None, exception=exc, withdrawn=bool(fact.get("withdrawn")))


def to_rule(f: dict) -> RuleInfo:
    r = RuleInfo(topic=f["topic"], subject=f["subject"], region=f["region"], withdrawn=f["withdrawn"], exception=f["exception"])
    r.value_text = "WITHDRAWN" if f["withdrawn"] else f["value"]
    r.value_num, r.unit = (None, None) if f["withdrawn"] else parse_value(f["value"])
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


def enrich_rules(chunks: list, title: str, cfg: Config, client=None, emit=None) -> dict:
    """Give a rule to every clause that states a value but fits no sentence pattern. Edits `chunks` in place.

    Returns counts for the ingest log: candidates, facts kept, facts rejected, clauses left without a rule, calls, cached.
    """
    t0 = time.perf_counter()
    stats = dict(candidates=0, facts=0, rejected=0, unextracted=0, calls=0, cached=0, failed_calls=0, model=None, note="")
    has_own_rules = any(c.rule and c.rule.topic for c in chunks)
    cand = [c for c in chunks
            if NEEDS_RULE in c.flags or (not has_own_rules and any(f == NEEDS_RULE + ":paragraph" for f in c.flags))]
    cand_ids = {c.chunk_id for c in cand}
    stats["candidates"] = len(cand)

    def clear_flags():
        for c in chunks:
            c.flags = [f for f in c.flags if not f.startswith(NEEDS_RULE)]

    if not cand:
        clear_flags()
        return stats
    if not getattr(cfg, "llm_extraction", True):
        clear_flags()
        stats.update(unextracted=sum(c.kind == "clause" for c in cand), note="language-model extraction is switched off")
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
        facts = [f for f in found.get(c.chunk_id, []) if f]
        stats["rejected"] += len(found.get(c.chunk_id, [])) - len(facts)
        flagged = c.chunk_id in cand_ids
        c.flags = [f for f in c.flags if not f.startswith(NEEDS_RULE)]
        if not flagged:
            out.append(c)
            continue
        if not facts:
            # only a clause the model never read is a missed rule; one it read and found nothing in simply states no rule
            stats["unextracted"] += int(c.kind == "clause" and c.chunk_id not in found)
            out.append(c)
            continue
        stats["facts"] += len(facts)
        if c.kind in ("paragraph", "table_row") and not c.clause_no:    # a rule found in prose or a table becomes a clause with a label
            c.kind = "clause"
            c.clause_no = c.label or f"P{c.chunk_id.rsplit(':p', 1)[-1].lstrip('0') or '0'}"
        if len(facts) == 1:
            c.rule = to_rule(facts[0])
            out.append(c)
            continue
        full = c.text                                   # several values: one chunk per value, the whole clause kept for context
        keep = ChunkRec(c.chunk_id + ":ctx", c.doc_uid, "paragraph", full, section=c.section, page=c.page, order=0, flags=list(c.flags))
        base = c.clause_no
        for k, f in enumerate(facts, 1):
            out.append(ChunkRec(c.chunk_id if k == 1 else f"{c.chunk_id}:f{k}", c.doc_uid, "clause", f["evidence"] or full,
                                clause_no=base if k == 1 else f"{base}({k})", section=c.section, page=c.page, order=0,
                                rule=to_rule(f), flags=list(c.flags)))
        out.append(keep)
    for i, c in enumerate(out):
        c.order = i
    chunks[:] = out
    stats["seconds"] = round(time.perf_counter() - t0, 2)
    if emit:
        emit("llm_extract", {k: v for k, v in stats.items() if v not in ("", None)})
    return stats
