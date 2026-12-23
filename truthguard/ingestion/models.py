from __future__ import annotations

from dataclasses import dataclass, field
from typing import Optional


@dataclass
class Block:
    """A parsed layout block. kind: title | heading | para | table."""
    kind: str
    text: str = ""
    page: int = 1
    rows: Optional[list] = None
    conf: float = 1.0
    font_size: float = 0.0


@dataclass
class ParsedDoc:
    blocks: list
    n_pages: int
    method: str                      # txt | docx | pdf_text | pdf_ocr | pdf_mixed
    conf: float
    page_conf: list = field(default_factory=list)
    low_conf_pages: list = field(default_factory=list)
    warnings: list = field(default_factory=list)   # (page, reason, detail) -> review queue
    notes: list = field(default_factory=list)      # (page, event, detail) -> ingest log
    stats: dict = field(default_factory=dict)      # OCR/parse counters for the performance report


@dataclass
class RuleInfo:
    """Structured facts extracted from one clause (rule-based; unknown stays None)."""
    topic: Optional[str] = None
    subject: Optional[str] = None
    region: Optional[str] = None
    rule_key: Optional[str] = None
    value_text: Optional[str] = None
    value_num: Optional[float] = None
    unit: Optional[str] = None
    exception: Optional[dict] = None
    withdrawn: bool = False
    value_kind: str = "number"          # number | boolean (allowed / not allowed / required ...) | text (a tier, an approver, a condition in words)
    conditions: list = field(default_factory=list)    # [{attribute, relation, value}]: when the rule applies (distance, level, role, date ...)
    amends_doc: Optional[str] = None
    amends_clause: Optional[str] = None


@dataclass
class ChunkRec:
    chunk_id: str
    doc_uid: str
    kind: str                         # clause | paragraph | table_row
    text: str
    clause_no: Optional[str] = None
    section: str = ""
    page: int = 1
    order: int = 0
    rule: Optional[RuleInfo] = None
    flags: list = field(default_factory=list)
    hint: str = ""                    # a table's column headings, shown to the language model with the row
    label: str = ""                   # what to call the clause if a rule is read from it and it has no number (T1.2, P3)
