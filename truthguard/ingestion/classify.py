"""Reading what kind of document this is, and how much authority it carries, from the document itself.

The rule-based metadata step finds what a header states in a known form ("Document type: Policy"). Many documents state their standing
in their own words instead ("issued by the Chief Executive, binding, overrides conflicting clauses of earlier handbooks", "proposed,
not yet ratified", "for information only"). One language-model call per document reads the title, the header and the opening text and
says which type it is. Authority then follows the type through the table in the configuration (the same table the trust rules page
edits), so there is one place that defines who outranks whom.

  DIRECTIVE  an order from the top of the organisation, or any document that says it overrides other documents
  POLICY     a governing document: policy, handbook, standard, procedure, manual, code
  AMENDMENT  a document that changes named parts of another document
  CIRCULAR   a circular, memo or operational instruction
  NOTICE     an announcement or notice
  FAQ        guidance, advisory or informational material that does not bind

A type the header gives explicitly is kept. When the model's reading differs from what the rules found, the document goes to the review
queue so a person can check it. With no key the rule-based reading stands.
"""
from __future__ import annotations

import hashlib
import json
import re
from pathlib import Path
from typing import Optional

from ..config import Config
from .metadata import _f

TYPES = ("DIRECTIVE", "POLICY", "AMENDMENT", "CIRCULAR", "NOTICE", "FAQ")

PROMPT = """Classify this document for a policy library. Use only what the text shows.

Types:
  DIRECTIVE  an order from the top of the organisation, or any document that says it overrides or takes precedence over other documents
  POLICY     a governing document: policy, handbook, standard, procedure, manual, code
  AMENDMENT  a document that changes named parts of another document
  CIRCULAR   a circular, memo or operational instruction
  NOTICE     an announcement or notice
  FAQ        guidance, advisory or informational material that does not bind

"draft" is true if the document calls itself a draft, a proposal, a preview, pending or not yet approved or ratified.

Title: {title}
Header fields: {header}
Opening text:
{body}

Return JSON only: {{"doc_type": "POLICY", "draft": false, "reason": "one short sentence quoting the words that decide it"}}"""


class _Cache:
    def __init__(self, cfg: Config):
        self.path = Path(cfg.data_dir) / "llm_cache" / "classify.json"
        try:
            self.data = json.loads(self.path.read_text(encoding="utf-8"))
        except Exception:
            self.data = {}

    def save(self):
        self.path.parent.mkdir(parents=True, exist_ok=True)
        self.path.write_text(json.dumps(self.data), encoding="utf-8")


def refine(meta: dict, title: str, header: dict, para_texts: list, cfg: Config, client=None) -> dict:
    """Update `meta` (type, authority, draft status) from one reading by the language model. Returns what happened."""
    out = dict(used=False, changed=None, note="")
    if meta["doc_type"]["source"] == "header":
        out["note"] = "the header states the type"
        return out
    body = re.sub(r"\s+", " ", " ".join(para_texts))[:1800]
    prompt = PROMPT.format(title=title or "(none)", header=json.dumps(header, ensure_ascii=False)[:600] or "{}", body=body or "(none)")
    key = hashlib.sha256(prompt.encode()).hexdigest()
    cache = _Cache(cfg)
    parsed = cache.data.get(key)
    if parsed is None:
        try:
            llm = client
            if llm is None:
                from ..core.llm import LLMClient
                llm = LLMClient(models=(cfg.synth_model, cfg.synth_fallback_model), timeout=cfg.gemma_timeout, retries=cfg.gemma_retries)
        except RuntimeError:
            out["note"] = "no GEMINI_API_KEY, so the rule-based reading stands"
            return out
        parsed, _raw, _meta = llm.generate_json(prompt, 512)
        if isinstance(parsed, dict) and parsed.get("doc_type") in TYPES:
            cache.data[key] = parsed
            cache.save()
    if not isinstance(parsed, dict) or parsed.get("doc_type") not in TYPES:
        out["note"] = "the language model gave no usable reading, so the rule-based reading stands"
        return out
    out["used"] = True
    kind, reason = parsed["doc_type"], re.sub(r"\s+", " ", str(parsed.get("reason") or ""))[:160]
    before = meta["doc_type"]["value"]
    meta["doc_type"] = _f(kind, "language model", 0.85)
    meta["authority"] = _f(cfg.authority_map.get(kind), f"language model: {reason}", 0.85)
    if parsed.get("draft") is True and meta["status"]["value"] != "DRAFT" and meta["status"]["confidence"] <= 0.8:
        meta["status"] = _f("DRAFT", f"language model: {reason}", 0.85)
    if before and before != kind:
        out["changed"] = f"type {before} by the rules, {kind} by the language model ({reason})"
    return out
