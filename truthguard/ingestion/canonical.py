"""Making the names of rules agree across documents.

Versions of one policy only meet in the Resolver if they carry the same rule name. Two documents rarely word a rule the same way
("on-site work requirement" and "in-office attendance requirement", "all full-time employees" and "all employees"). Instead of hoping
the extraction model picks the same words each time, names are made to agree afterwards, once per document:

  1. a name that is already in the library is left alone (exact match, ignoring case);
  2. for each new name, the library names that are close in meaning are found with the embedding model (cheap, no language model);
  3. one language-model call per kind of name (topics, then groups) is asked, for each new name, which close library name means exactly
     the same thing, or none. Example values are shown with each name so that "x amount" and "x payment delay" are not merged;
  4. an answer is used only if it is one of the candidates that were offered.

With no key nothing is merged and nothing is guessed. The cost is at most two calls per ingested document, none when every name is
already known, and the answers are cached.
"""
from __future__ import annotations

import hashlib
import json
import re
from pathlib import Path
from typing import Callable, Optional

import numpy as np

from ..config import Config
from .rules import make_rule_key

MIN_COSINE = 0.55           # a library name closer than this is not offered as a candidate
CANDIDATES = 3
MAX_NAMES = 40              # names per call; more are left as they are and counted in stats["capped"]

TOPIC_PROMPT = """A library of policy documents names the TOPIC of every rule. A new document words some topics differently from the library.
For each NEW topic below, say which of its CANDIDATE library topics means exactly the same policy, or null if none does.

Two topics are the same only if one question about them has the same kind of answer. "annual leave" and "yearly vacation entitlement"
are the same. "tuition benefit" (an amount of money) and "tuition benefit payment delay" (a length of time) are different. "notice period for
staff" and "notice period for managers" are the same topic here, because the group is named separately. Use the example values to tell.

{items}

Return JSON only: {{"matches": [{{"id": 0, "library": "<one candidate exactly as written, or null>"}}]}}"""

GROUP_PROMPT = """A library of policy documents names the GROUP each rule applies to (people, roles, products). A new document words some groups
differently from the library. For each NEW group below, say which of its CANDIDATE library groups is exactly the same group, or null if none is.

"full-time staff" and "all full-time employees" are the same group. A name that only adds a generic qualifier to everyone (full-time, permanent, current, all, every) is the same group as "all employees".  "contractors" and "employees" are different. "grade 3 to 4" and
"grade 1 to 6" are different. A role or level that one name states and the other leaves out makes them different. Use the topics each
name appears with as context.

{items}

Return JSON only: {{"matches": [{{"id": 0, "library": "<one candidate exactly as written, or null>"}}]}}"""


def _norm(s: str) -> str:
    return re.sub(r"\s+", " ", (s or "").strip().lower())


def _library(db, what: str) -> dict:
    """name -> {kinds, examples} for every topic (or subject) already in the library."""
    out: dict = {}
    rows = db.execute(f"SELECT {what} AS name, value_kind, value_text, "
                      f"{'subject' if what == 'topic' else 'topic'} AS other FROM chunks WHERE rule_key IS NOT NULL AND {what} IS NOT NULL").fetchall()
    for r in rows:
        d = out.setdefault(_norm(r["name"]), dict(name=r["name"], kinds=set(), examples=[]))
        d["kinds"].add(r["value_kind"] or "number")
        ex = f"{r['other']}: {r['value_text']}" if what == "subject" else str(r["value_text"])
        if ex not in d["examples"] and len(d["examples"]) < 2:
            d["examples"].append(ex)
    return out


def _new_names(chunks: list, what: str, known: dict) -> dict:
    out: dict = {}
    for c in chunks:
        r = c.rule
        if not r or not r.rule_key or not getattr(r, what):
            continue
        key = _norm(getattr(r, what))
        if key in known:
            continue
        d = out.setdefault(key, dict(name=getattr(r, what), kinds=set(), examples=[]))
        d["kinds"].add(r.value_kind or "number")
        ex = f"{r.topic}: {r.value_text}" if what == "subject" else str(r.value_text)
        if ex not in d["examples"] and len(d["examples"]) < 2:
            d["examples"].append(ex)
    return out


def _candidates(new: dict, known: dict, embed: Callable, same_kind: bool) -> dict:
    """For each new name, up to CANDIDATES names close in meaning (and compatible in kind of value): library names, and the names that
    came earlier in this same document (a document often words one rule two ways, in a table and in a sentence)."""
    if not new or not (known or len(new) > 1):
        return {}
    nk, lk = list(new), list(known)
    pool = {**known, **new}
    names = lk + nk
    vecs = np.array(embed([pool[k]["name"] for k in names]), dtype=float)
    vecs /= np.linalg.norm(vecs, axis=1, keepdims=True) + 1e-9
    sims = vecs[len(lk):] @ vecs.T
    out: dict = {}
    for i, k in enumerate(nk):
        allowed = len(lk) + i                          # library names, and only the new names before this one (so there is no cycle)
        order = [j for j in np.argsort(-sims[i]) if j < allowed and sims[i][j] >= MIN_COSINE]
        if same_kind:
            order = [j for j in order if pool[names[j]]["kinds"] & new[k]["kinds"]]
        if order:
            out[k] = [names[j] for j in order[:CANDIDATES]]
    return out


def _items(new: dict, cands: dict, known: dict, keys: list) -> str:
    known = {**known, **new}
    lines = []
    for n, k in enumerate(keys):
        d = new[k]
        lines.append(f"[{n}] NEW \"{d['name']}\" (e.g. {'; '.join(d['examples'])})")
        for c in cands[k]:
            lines.append(f"      CANDIDATE \"{known[c]['name']}\" (e.g. {'; '.join(known[c]['examples'])})")
    return "\n".join(lines)


class _Cache:
    def __init__(self, cfg: Config):
        self.path = Path(cfg.data_dir) / "llm_cache" / "canonical.json"
        try:
            self.data = json.loads(self.path.read_text(encoding="utf-8"))
        except Exception:
            self.data = {}
        self.dirty = False

    def save(self):
        if self.dirty:
            self.path.parent.mkdir(parents=True, exist_ok=True)
            self.path.write_text(json.dumps(self.data), encoding="utf-8")


def _ask(llm, cache: _Cache, template: str, new: dict, cands: dict, known: dict, keys: list, stats: dict) -> dict:
    """{new name (normalised): library name (normalised)} for the matches the model gave and that were among the candidates."""
    prompt = template.format(items=_items(new, cands, known, keys))
    ck = hashlib.sha256(prompt.encode()).hexdigest()
    if ck in cache.data:
        parsed = cache.data[ck]
        stats["cached"] += 1
    else:
        parsed, _raw, _meta = llm.generate_json(prompt, 2048)
        stats["calls"] += 1
        if not isinstance(parsed, dict):
            stats["failed_calls"] += 1
            return {}
        cache.data[ck] = parsed
        cache.dirty = True
    out: dict = {}
    for m in parsed.get("matches") or []:
        try:
            k = keys[int(m.get("id"))]
        except (TypeError, ValueError, IndexError, AttributeError):
            continue
        pick = _norm(str(m.get("library") or ""))
        if pick and pick in cands[k]:                  # only one of the offered candidates is accepted
            out[k] = pick
    return out


def canonicalize(chunks: list, db, cfg: Config, embed: Callable, client=None, emit=None) -> dict:
    """Rename topics and groups of this document's rules to the library's names where they mean the same. Edits `chunks` in place."""
    stats = dict(topics_merged=0, groups_merged=0, calls=0, cached=0, failed_calls=0, capped=0, note="", merged=[])
    new_topics = _new_names(chunks, "topic", _library(db, "topic"))
    new_groups = _new_names(chunks, "subject", _library(db, "subject"))
    if not new_topics and not new_groups:
        return stats
    known_topics, known_groups = _library(db, "topic"), _library(db, "subject")
    t_cands = _candidates(new_topics, known_topics, embed, same_kind=True)
    g_cands = _candidates(new_groups, known_groups, embed, same_kind=False)
    if not t_cands and not g_cands:
        return stats
    try:
        llm = client
        if llm is None:
            from ..core.llm import LLMClient
            llm = LLMClient(models=(cfg.synth_model, cfg.synth_fallback_model), timeout=cfg.gemma_timeout, retries=cfg.gemma_retries)
    except RuntimeError:
        stats["note"] = "no GEMINI_API_KEY, so names that differ in wording across documents were not matched"
        return stats
    cache = _Cache(cfg)
    topic_map: dict = {}
    group_map: dict = {}
    if t_cands:
        keys = list(t_cands)[:MAX_NAMES]
        stats["capped"] += len(t_cands) - len(keys)
        topic_map = _ask(llm, cache, TOPIC_PROMPT, new_topics, t_cands, known_topics, keys, stats)
    if g_cands:
        keys = list(g_cands)[:MAX_NAMES]
        stats["capped"] += len(g_cands) - len(keys)
        group_map = _ask(llm, cache, GROUP_PROMPT, new_groups, g_cands, known_groups, keys, stats)
    cache.save()
    def final(name_map: dict, key: str, pool: dict) -> Optional[str]:
        """Follow a match to a library name (a match may point to an earlier new name that was itself matched)."""
        if key not in name_map:
            return None
        while key in name_map:
            key = name_map[key]
        return pool[key]["name"]

    all_topics, all_groups = {**known_topics, **new_topics}, {**known_groups, **new_groups}
    for c in chunks:
        r = c.rule
        if not r or not r.rule_key:
            continue
        t, g = final(topic_map, _norm(r.topic), all_topics), final(group_map, _norm(r.subject), all_groups)
        if t:
            r.topic = t
        if g:
            r.subject = g
        if t or g:
            r.rule_key = make_rule_key(r.topic, r.subject, None if r.withdrawn else r.region)
    stats["topics_merged"], stats["groups_merged"] = len(topic_map), len(group_map)
    stats["merged"] = ([f"topic: {new_topics[k]['name']} -> {all_topics[v]['name']}" for k, v in topic_map.items()]
                       + [f"group: {new_groups[k]['name']} -> {all_groups[v]['name']}" for k, v in group_map.items()])
    if emit:
        emit("canonical", {k: v for k, v in stats.items() if v not in ("", None, 0, [])})
    return stats
