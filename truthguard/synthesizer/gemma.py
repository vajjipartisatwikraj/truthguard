"""Gemma as the Synthesizer: drafts the answer paragraph and its claims from the retrieved passages.

Order in the workflow: Retrieve -> Synthesize -> Critic -> Resolver. So the first draft is written BEFORE the trust rules have
decided anything: Gemma is given every version found (with the facts the Critic's data shows about each, such as "superseded"),
proposes which one applies, and the Resolver may overrule it. If it does, Gemma is called again with the decision.
Gemma never has the last word on a value. If Gemma is not configured or does not answer, `generate` raises SynthesizerError:
there is no substitute text, and the caller reports that the answer could not be written.
"""
from __future__ import annotations

import json
import os
from typing import Optional

HEAD = """You are the Synthesizer in a document question-answering system. Write the answer to the question using ONLY the sources
below. Another agent (the Critic) will check every claim you make against the sources with an entailment model, so do not add anything the
sources do not say.

Question: {question}
As-of date: {as_of}
{decision}
Sources (cite them as S1, S2 ...):
{sources}
{issues}"""

NO_DECISION = """No decision has been made yet. Propose which source applies on the as-of date and why: a source marked OUT OF DATE does not apply;
among the rest, the one with the later effective date and the higher authority (lower level number) normally prevails. If you cannot tell,
say the sources conflict. A rules engine (the Resolver) will apply the trust rules after the Critic's checks and may overrule your proposal."""

DECIDED = """Decision made by the rules engine (do not change it):
  status: {status}
  value that applies: {final}
  deciding rule: {rule}
  reason: {reason}"""

SHAPE = """Return JSON only, in this shape:
{
  "answer": "2 to 4 sentences for a reader. State the value that applies and cite its source like [S1]. If other sources gave a different value, say which source says what (name the document id and its effective date), and why the one that applies wins. If the sources conflict and cannot be ordered, set out each position and say plainly that the question is escalated to a person.",
  "claims": [
    {"kind": "fact", "role": "applies" | "not_used" | "conflicting", "text": "ONE plain statement of what a source says, in the form 'The <rule> for <who> is <value>.' (for a withdrawn rule: 'The rule on <rule> for <who> is withdrawn with no replacement.'). No document ids, no dates, no reasoning.", "cites": ["S1"]},
    {"kind": "ruling", "text": "which source prevails and why", "prevails": ["S1"], "superseded": ["S2"], "basis": "effective_date" | "authority_gate" | "explicit_supersession" | "not_in_force" | "tie" | "unknown_date" | "supersession_loop" | "conflict"}
  ]
}
Rules: one fact claim per source you mention; the value in a fact claim must appear in the source it cites; if an exception for a named group applies, say 'For <group>, ...'."""


class SynthesizerError(RuntimeError):
    pass


def build_prompt(question: str, res: Optional[dict], labels: dict, as_of, issues: Optional[list] = None) -> str:
    """`res` is the Resolver's decision once there is one; None for the first draft."""
    lines = []
    for k, c in labels.items():
        if c["role"] == "applies":
            role = "APPLIES"
        elif c["role"] == "position":
            role = ("OUT OF DATE: " + c["why"]) if c.get("why") else "in force"
        else:
            role = "SET ASIDE: " + c["why"]
        lines.append(f"[{k}] {role} | {c['doc_type'] or 'document'} {c['doc_id'] or '(no id)'} \"{c['title']}\" clause {c['clause_no']}, "
                     f"effective {c['effective_date'] or 'unknown'}, authority level {c['authority'] or 'unknown'}: {c['text']}")
    fix = ""
    if issues:
        fix = "\nYour previous draft was rejected. Fix exactly these problems:\n" + "\n".join(f"- {i}" for i in issues) + "\n"
    decision = NO_DECISION if res is None else DECIDED.format(status=res["status"], final=res["final_value"] or "none", rule=res["rule_applied"] or "n/a", reason=res["reason"])
    return HEAD.format(question=question, as_of=as_of, decision=decision, sources="\n".join(lines) or "(none)", issues=fix) + SHAPE


def validate(parsed, labels: dict) -> dict:
    """Shape check only (the Critic checks meaning). Raises SynthesizerError if the structure is unusable."""
    if not isinstance(parsed, dict) or not isinstance(parsed.get("answer"), str) or not parsed["answer"].strip():
        raise SynthesizerError("Gemma's reply had no answer text.")
    claims = []
    for i, c in enumerate(parsed.get("claims") or [], 1):
        if not isinstance(c, dict) or c.get("kind") not in ("fact", "ruling") or not isinstance(c.get("text"), str):
            continue
        item = dict(id=f"C{i}", kind=c["kind"], text=c["text"].strip(), cites=[s for s in (c.get("cites") or []) if isinstance(s, str)])
        if c["kind"] == "fact":
            item["role"] = c.get("role") if c.get("role") in ("applies", "not_used", "conflicting") else "applies"
        else:
            item.update(prevails=[s for s in (c.get("prevails") or []) if isinstance(s, str)],
                        superseded=[s for s in (c.get("superseded") or []) if isinstance(s, str)], basis=str(c.get("basis") or ""))
        claims.append(item)
    if not claims:
        raise SynthesizerError("Gemma's reply had no claims to check.")
    return dict(answer=parsed["answer"].strip(), claims=claims)


class GemmaSynthesizer:
    def __init__(self, cfg, client=None):
        self.cfg = cfg
        self._client = client
        self.model = os.environ.get("SYNTHESIZER_MODEL") or cfg.synth_model

    def client(self):
        if self._client is None:
            from ..core.llm import LLMClient
            try:
                self._client = LLMClient(models=(self.model,) + ((self.cfg.synth_fallback_model,) if self.cfg.gemma_fallback and self.cfg.synth_fallback_model != self.model else ()), timeout=self.cfg.gemma_timeout, retries=self.cfg.gemma_retries)
            except RuntimeError as e:        # no GEMINI_API_KEY
                raise SynthesizerError("The language model is not configured: set the GEMINI_API_KEY environment variable.") from e
        return self._client

    def generate(self, question: str, res: Optional[dict], labels: dict, as_of, issues: Optional[list] = None) -> dict:
        parsed, raw, meta = self.client().generate_json(build_prompt(question, res, labels, as_of, issues), 8192)    # Gemma 4 writes its reasoning first and it counts against this limit
        if parsed is None:
            raise SynthesizerError(f"The language model did not give a usable answer ({meta.get('error') or 'unparseable reply'}).")
        draft = validate(parsed, labels)
        model = meta.get("model") or self.model
        draft.update(writer=f"{'Gemma' if model.startswith('gemma') else 'Gemini'} ({model})", llm=meta)
        return draft


def dumps(d) -> str:
    return json.dumps(d, indent=1, default=str)
