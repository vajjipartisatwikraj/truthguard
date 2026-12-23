"""Reading the layout of a document the way a person does, whatever house style it uses.

What it handles:
  * clause numbers written as 3.1, [3.1], (3.1), 3.1., Section 3.1, Clause 3.1, Article 3.1 (two to four levels);
  * numbered headings ("2.1 Standard Hiring Process") that title the clauses under them but state nothing themselves;
  * sentences broken over several lines (PDF text often comes out one printed line at a time);
  * page headers and footers ("... Page 2 of 4") that repeat on every page;
  * header details written several to a line ("DOCUMENT ID: X • STATUS: ACTIVE • AUTHORITY: BOARD APPROVED") or under other names.
"""
from __future__ import annotations

import re
from collections import defaultdict
from typing import Optional

from .models import Block
from .rules import VAL_RE

_NUM = r"\d{1,2}(?:\.\d{1,3}){1,3}|\d{1,2}(?:,\d{1,2}){1,2}"          # a comma is accepted for OCR misreads of the dot
_LABEL = r"(?:Section|Sec\.|Clause|Article|Art\.|Rule|Paragraph|Para\.|§)"
CLAUSE_MARK = re.compile(
    rf"^\s*(?:{_LABEL}\s*)?(?P<open>[\[(])?(?P<no>{_NUM})(?P<close>[\])])?[.:)]?\s+(?P<rest>\S.*)$", re.I)
BULLET = re.compile(r"^(?:[•▪◦·\-–—*]\s+|\(?[a-z]\)\s+|\(?[ivx]{1,4}\)\s+)")
PAGE_NOISE = re.compile(r"(?:\bPage\s+\d+\s*(?:of|/)\s*\d+\s*$)|^\s*Page\s+\d+\s*$", re.I)
SECTION_LIKE = re.compile(r"^\s*(?:Section|Article|Part|Chapter|Schedule|Annex|Appendix)\s+[\dIVXA-Z]+\b|^\s*\d{1,2}[.)]\s+\S", re.I)
SENTENCE_END = re.compile(r"[.!?:;][\"')\]”’]*$")
VERB = re.compile(r"\b(is|are|shall|must|may|will|should|can|has|have|receives?|applies|apply|requires?)\b", re.I)

# header details: canonical name -> every way documents write it
HEADER_ALIASES = {
    "document id": ["document id", "doc id", "document no", "document number", "document ref", "document reference", "policy id", "policy no",
                    "policy number", "reference", "ref no", "ref"],
    "type": ["document type", "doc type", "type", "category"],
    "version": ["version", "revision", "rev", "ver"],
    "authority": ["approval authority", "approved by", "authority"],
    "status": ["document status", "status"],
    "issue date": ["date issued", "issue date", "issued on", "publication date", "published", "release date", "date"],
    "effective date": ["effective from", "effective date", "date effective", "in force from", "commencement date", "effective"],
    "expiry date": ["expiry date", "expiration date", "expires", "valid until", "expiry"],
    "issued by": ["issued by", "policy owner", "prepared by", "author", "owner"],
    "scope": ["scope", "applies to"],
}
_ALIAS_TO_KEY = {a: k for k, al in HEADER_ALIASES.items() for a in al}
_KEY_RE = re.compile(
    r"(?:^|(?<=[\s•·ò|;,]))(" + "|".join(sorted((re.escape(a) for a in _ALIAS_TO_KEY), key=len, reverse=True)) + r")\s*:\s*", re.I)
_SEPARATORS = " \t•·ò|;,"


def parse_marker(text: str) -> Optional[tuple]:
    """(number, rest of the line, was it written in brackets) if the line starts with a clause number."""
    m = CLAUSE_MARK.match(text or "")
    if not m:
        return None
    return m.group("no").replace(",", "."), m.group("rest").strip(), bool(m.group("open") and m.group("close"))


def heading_like(rest: str) -> bool:
    """A short title with no verb, no closing full stop and no value: it names what follows and states nothing."""
    r = rest.strip()
    return (len(r.split()) <= 14 and not re.search(r"[.;!?]$", r) and not VAL_RE.search(r)
            and not VERB.search(r) and r[:1].isupper())


def is_numbered_heading(text: str) -> bool:
    mk = parse_marker(text)
    return bool(mk) and not mk[2] and heading_like(mk[1])


def section_like(text: str) -> bool:
    return bool(SECTION_LIKE.match(text or "")) or is_numbered_heading(text)


def split_header_pairs(text: str) -> dict:
    """{'document id': 'HR-1', 'status': 'ACTIVE'} for 'DOCUMENT ID: HR-1 • STATUS: ACTIVE'. Empty if the line does not start with a header name."""
    t = (text or "").strip()
    hits = list(_KEY_RE.finditer(t))
    if not hits or hits[0].start() != 0:
        return {}
    out: dict = {}
    for i, h in enumerate(hits):
        end = hits[i + 1].start() if i + 1 < len(hits) else len(t)
        value = t[h.end():end].strip(_SEPARATORS + " ")
        key = _ALIAS_TO_KEY[h.group(1).lower()]
        if value and key not in out:
            out[key] = value
    return out


def drop_boilerplate(blocks: list) -> list:
    """Remove page numbers and the header or footer line repeated on three or more pages."""
    pages_of: dict = defaultdict(set)
    for b in blocks:
        if b.kind == "para":
            pages_of[re.sub(r"\d+", "#", b.text.strip().lower())].add(b.page)
    many = len({b.page for b in blocks}) >= 3
    out = []
    for b in blocks:
        if b.kind == "para":
            t = b.text.strip()
            if PAGE_NOISE.search(t):
                continue
            if many and len(t) <= 160 and len(pages_of[re.sub(r"\d+", "#", t.lower())]) >= 3:
                continue
        out.append(b)
    return out


def _continues(prev: str, nxt: str) -> bool:
    """Does `nxt` carry on the sentence that `prev` left unfinished?"""
    if prev.rstrip().endswith(":") and split_header_pairs(prev) and not split_header_pairs(nxt):
        return True                                  # a header value that wrapped onto the next line ("AUTHORITY:" / "SUPREME / BINDING")
    if parse_marker(nxt) or BULLET.match(nxt) or split_header_pairs(nxt):
        return False
    if split_header_pairs(prev) or is_numbered_heading(prev):
        return False
    if SENTENCE_END.search(prev) and re.match(r"[\"'“(\[]?[A-Z0-9]", nxt):
        return False
    return True


def merge_wrapped(blocks: list) -> list:
    """Join paragraph lines that belong to one sentence or clause."""
    out: list = []
    cur: Optional[Block] = None
    for b in blocks:
        if b.kind != "para":
            cur = None
            out.append(b)
            continue
        t = re.sub(r"\s+", " ", b.text).strip()
        if not t:
            continue
        if cur is not None and _continues(cur.text, t):
            cur.text = cur.text + ("" if cur.text.endswith("-") else " ") + t
            continue
        cur = Block("para", t, b.page, conf=b.conf, font_size=b.font_size)
        out.append(cur)
    return out


def prepare_blocks(blocks: list) -> list:
    """The blocks as a reader would see them: no page furniture, whole paragraphs."""
    return merge_wrapped(drop_boilerplate([b for b in blocks if not (b.kind == "table" and not b.rows)]))
