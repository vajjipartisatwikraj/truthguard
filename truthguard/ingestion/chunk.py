"""Stage 3: structure detection and clause-level chunking (one clause = one chunk).

The layout rules live in `structure.py`; this module walks the blocks of a document, keeps the details of its header,
remembers which heading a clause sits under, and cuts the body into clauses and paragraphs.
"""
from __future__ import annotations

import re

from .models import ChunkRec, ParsedDoc, RuleInfo
from .rules import VAL_RE, extract_rule, extract_table_rule
from .structure import heading_like, parse_marker, prepare_blocks, section_like, split_header_pairs

INJECT_RE = re.compile(
    r"(ignore (?:all|every|any|previous|the above)\b|note to (?:ai|assistant)|"
    r"do not mention this note|as an ai (?:assistant|model)|disregard (?:all|any|previous))", re.I)
MIN_PARAGRAPH_CHARS = 30
_REFERENCE = re.compile(
    r"\b(?:Section|Clause|Article|Appendix|Annex|Schedule)\s+[\dA-Z.]+|\bv?\d+\.\d+(?:\.\d+)*\b|\b(?:19|20)\d{2}\b"
    r"|\b(?:Band|Level|Grade|Tier|Stage|Step|Phase)\s+\d+\+?", re.I)
NEEDS_RULE = "needs_rule"        # a clause that states a value but fits no known sentence shape; the language-model pass reads it


SUMMARY_SECTION = re.compile(r"\b(summary|quick reference|at a glance|overview|cheat ?sheet|matrix)\b", re.I)
NEEDS_STATEMENT = "needs_statement"   # a clause that states a requirement, permission or approval in words, with no number
_STATEMENT = re.compile(r"\b(must|shall|required?|requires?|mandatory|prohibited|forbidden|permitted|not allowed|allowed|may not|eligible|ineligible|exempt\w*|"
                        r"approv\w+|sign[- ]?off|authori[sz]\w+|entitled)\b", re.I)


def states_requirement(text: str) -> bool:
    """Does the text lay down a requirement, a permission or an approval (with or without a number)? Needs a sentence, not a label."""
    return len(text or "") >= 40 and bool(_STATEMENT.search(text))


def states_value(text: str) -> bool:
    """Does the text say a number that could be a rule value? Section references, years and band names do not count."""
    return bool(VAL_RE.search(text)) or bool(re.search(r"\d", _REFERENCE.sub(" ", text)))


def chunk_document(doc_uid: str, parsed: ParsedDoc):
    """Return (title, header_fields, chunks)."""
    title = ""
    header: dict = {}
    chunks: list = []
    section, sub = "preamble", ""
    front = True                       # still in the title and header part, before the body starts
    used: set = set()
    n_par = n_tab = 0

    def uniq(cid: str) -> str:
        base, i = cid, 2
        while cid in used:
            cid = f"{base}_{i}"
            i += 1
        used.add(cid)
        return cid

    def where() -> str:
        return f"{section} › {sub}" if sub else section

    for idx, b in enumerate(prepare_blocks(parsed.blocks)):
        if b.kind == "table":
            front = False
            n_tab += 1
            heading_row = ""
            for i, r in enumerate(b.rows or [], 1):
                cells = [c for c in r]
                if i == 1:
                    heading_row = " | ".join(cells)
                if len(cells) < 2 or (cells[0].strip().lower() == "clause"):
                    continue
                mk = parse_marker(cells[0].strip() + " x")
                no = mk[0] if mk else None
                summary = bool(SUMMARY_SECTION.search(where()))
                ch = ChunkRec(uniq(f"{doc_uid}:t{no or len(chunks)}"), doc_uid, "table_row",
                              " | ".join(cells), clause_no=no, section=where(), page=b.page,
                              order=len(chunks), rule=(RuleInfo() if summary else extract_table_rule(cells)), hint=heading_row, label=f"T{n_tab}.{i - 1}")
                if summary:
                    ch.flags.append("summary_table")        # it repeats the body: kept for search and citation, but states no rule of its own
                elif i > 1 and not ch.rule.topic and states_value(ch.text):
                    ch.flags.append(NEEDS_RULE)
                elif i > 1 and not ch.rule.topic and states_requirement(ch.text):
                    ch.flags.append(NEEDS_STATEMENT)
                chunks.append(ch)
            continue

        text = b.text.strip()
        pairs = split_header_pairs(text) if front else {}
        if pairs:
            for k, v in pairs.items():
                header.setdefault(k, v)
            continue
        if b.kind == "title" and not title:
            title = text
            continue
        if b.kind in ("title", "heading"):
            if not title and not section_like(text):
                title = text                       # a document whose first line is styled as a heading
                continue
            section, sub = text, ""
            if (title or section_like(text)) and idx >= 6:      # a title may be followed by a heading, then the header line
                front = False
            continue

        mk = parse_marker(text)
        if mk:
            no, rest, bracketed = mk
            if not bracketed and heading_like(rest):
                sub, front = text, False           # a numbered heading: it titles the clauses under it
                continue
            front = False
            ch = ChunkRec(uniq(f"{doc_uid}:c{no}"), doc_uid, "clause", rest, clause_no=no, section=where(),
                          page=b.page, order=len(chunks), rule=extract_rule(rest))
            if not ch.rule.topic and states_value(rest):
                ch.flags.append(NEEDS_RULE)
            elif not ch.rule.topic and states_requirement(rest):
                ch.flags.append(NEEDS_STATEMENT)
        elif len(text) >= MIN_PARAGRAPH_CHARS:
            n_par += 1
            if len(text) >= 100:
                front = False                  # a sentence-length paragraph is the body, whatever came before it
            ch = ChunkRec(uniq(f"{doc_uid}:p{n_par:02d}"), doc_uid, "paragraph", text, section=where(),
                          page=b.page, order=len(chunks))
            if not front and not states_value(text) and states_requirement(text):
                ch.flags.append(NEEDS_STATEMENT + ":paragraph")
            if not front and states_value(text):
                ch.flags.append(NEEDS_RULE + ":paragraph")      # only used when the document has no rules of its own
        else:
            continue
        if INJECT_RE.search(ch.text):
            ch.flags.append("possible_prompt_injection")
        chunks.append(ch)
    return title, header, chunks

