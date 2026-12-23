from __future__ import annotations

import os
from dataclasses import dataclass, field
from datetime import date
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
# "today" for the synthetic corpus; TRUTHGUARD_TODAY=YYYY-MM-DD sets another day (for documents written for a later date)
REFERENCE_DATE = date.fromisoformat(os.environ.get("TRUTHGUARD_TODAY") or "2025-06-30")


@dataclass
class Config:
    # TRUTHGUARD_DATA_DIR moves every store (documents, indexes, app database, traces, audit) to another folder, e.g. a test database.
    data_dir: Path = field(default_factory=lambda: ROOT / (os.environ.get("TRUTHGUARD_DATA_DIR") or "data"))
    embed_model: str = "BAAI/bge-small-en-v1.5"
    embed_dim: int = 384
    vision_backend: str = "rapidocr"        # first-pass reader for scanned pages
    # Gemma 4 is a second pass for pages that still look wrong. The key is read from the
    # GEMINI_API_KEY environment variable only (never stored in files); no key means no fallback.
    gemma_fallback: bool = True
    # The Synthesizer's language model (set SYNTHESIZER_MODEL in .env to change it; "gemma-4-26b-a4b-it" works but takes 1-2 minutes per answer).
    llm_extract_max: int = 200              # most clauses of one document sent to the language model for rule extraction; the rest are reported
    llm_calls_per_question: int = 16        # hard cap on language-model calls for one question (retries are counted inside each call)
    max_parts: int = 3                      # a question with more parts than this is answered for the first ones and says so
    synth_model: str = "gemini-3.5-flash-lite"
    synth_fallback_model: str = "gemini-3.5-flash"
    llm_extraction: bool = True           # read clauses worded in the document's own way with the language model (needs GEMINI_API_KEY)
    llm_extract_batch: int = 10           # clauses per call
    gemma_model: str = "gemma-4-26b-a4b-it"
    gemma_fallback_model: str = "gemma-4-31b-it"
    gemma_timeout: int = 150
    gemma_retries: int = 3                  # per model, for 429/5xx and timeouts
    gemma_max_pages: int = 40               # hard cap on Gemma calls per run (cost control)
    ocr_scale: float = 2.0                  # render scale for scanned pages
    low_conf_page: float = 0.85             # pages below this mean OCR score go to review
    low_conf_line: float = 0.85             # OCR lines below this score mark a page as suspect
    min_text_chars_per_page: int = 25       # below this a PDF page is treated as a scan
    authority_map: dict = field(default_factory=lambda: {
        "DIRECTIVE": 0, "POLICY": 1, "AMENDMENT": 1, "CIRCULAR": 2, "NOTICE": 2, "FAQ": 3})
    pii_salt: str = "truthguard-local-salt"  # change per deployment
    use_llm_fallback: bool = False           # reserved: LLM extraction for unparsed clauses
    nli_model: str = os.environ.get("TRUTHGUARD_NLI_MODEL") or "cross-encoder/nli-deberta-v3-base"   # the Critic's entailment / contradiction model (runs locally)

    @property
    def db_path(self) -> Path:
        return self.data_dir / "truthguard.db"

    @property
    def originals_dir(self) -> Path:
        return self.data_dir / "originals"

    @property
    def qdrant_dir(self) -> Path:
        return self.data_dir / "qdrant"

    @property
    def graph_path(self) -> Path:
        return self.data_dir / "graph.json"

    @property
    def reports_dir(self) -> Path:
        return self.data_dir / "reports"
