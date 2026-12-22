"""Stage 2: parse files into layout blocks.

Digital text is read directly. Scanned pages go through a VisionReader (RapidOCR now,
Gemma 4 later behind the same interface). Low-confidence pages are reported for review.
"""
from __future__ import annotations

import logging
import re
import statistics
import time
from collections import Counter
from dataclasses import dataclass
from pathlib import Path
from typing import Optional

from ..config import Config
from .models import Block, ParsedDoc

HEADING_WORDS = {"document control", "provisions", "questions and answers", "contact",
                 "definitions", "scope", "purpose", "background", "summary"}
TERMINAL = (".", "?", "!")        # a line ending in ':' is mid-sentence (e.g. 'the following fee:')
ANSWER_START = re.compile(r"^A:\s")
GAP_FACTOR = 1.4
CLAUSE_START = re.compile(r"^\d{1,2}[.,]\d{1,2}(?:[.,]\d{1,2})?\s+\S")


@dataclass
class Line:
    text: str
    top: float
    bottom: float
    page: int
    size: float = 0.0
    conf: float = 1.0
    rows: Optional[list] = None       # set for table entries
    x0: float = 0.0                   # OCR geometry, used to crop a line for re-reading
    x1: float = 0.0
    cy0: float = 0.0
    cy1: float = 0.0


@dataclass
class OcrItem:
    text: str
    x0: float
    top: float
    bottom: float
    score: float
    x1: float = 0.0
    cy0: float = 0.0                  # min/max y over all box corners (covers page skew)
    cy1: float = 0.0


# ----------------------------------------------------------------------- vision readers
class VisionReader:
    name = "base"

    def read_page(self, image) -> list:
        raise NotImplementedError


class RapidOCRReader(VisionReader):
    name = "rapidocr"

    def __init__(self):
        self._engine = None

    def _load(self):
        if self._engine is None:
            from rapidocr import RapidOCR
            logging.getLogger("RapidOCR").setLevel(logging.ERROR)
            try:
                self._engine = RapidOCR(params={"Global.log_level": "error"})
            except Exception:
                self._engine = RapidOCR()
            logging.getLogger("RapidOCR").setLevel(logging.ERROR)
        return self._engine

    def read_page(self, image) -> list:
        import numpy as np
        out = self._load()(np.array(image.convert("RGB")))
        if out is None or out.txts is None:
            return []
        items = []
        for box, txt, sc in zip(out.boxes, out.txts, out.scores):
            xs = [float(p[0]) for p in box]
            ys = [float(p[1]) for p in box]
            # use the left edge (top-left to bottom-left): page skew inflates min/max over all corners
            top, bottom = float(box[0][1]), float(box[3][1])
            if bottom <= top:
                top, bottom = min(ys), max(ys)
            items.append(OcrItem(str(txt), min(xs), top, bottom, float(sc), max(xs), min(ys), max(ys)))
        return items


class GemmaVisionReader:
    """Second-pass page transcription with Gemma 4 through the Gemini API.

    Used only for pages the first-pass OCR could not read cleanly. The API key comes from the
    GEMINI_API_KEY (or GOOGLE_API_KEY) environment variable. It is sent in a request header,
    never stored, logged or put in a URL.
    """
    name = "gemma"
    PROMPT = ("Transcribe this scanned page exactly as printed. Keep every word, number and symbol. "
              "Blank line between paragraphs; table rows on one line with cells separated by ' | '. "
              "Do not correct or add anything. Output only the transcription.")

    def __init__(self, cfg: Config):
        import os
        self.cfg = cfg
        self._key = os.environ.get("GEMINI_API_KEY") or os.environ.get("GOOGLE_API_KEY")
        self.calls = 0
        self.last_model: Optional[str] = None
        self.last_error: Optional[str] = None
        self.attempts: list = []          # one dict per API attempt (for the performance report)

    @property
    def available(self) -> bool:
        return bool(self._key) and self.cfg.gemma_fallback and self.calls < self.cfg.gemma_max_pages

    def _call(self, model: str, jpeg: bytes) -> str:
        import base64
        import json
        import urllib.error
        import urllib.request
        body = {"contents": [{"parts": [
            {"text": self.PROMPT},
            {"inline_data": {"mime_type": "image/jpeg", "data": base64.b64encode(jpeg).decode()}}]}],
            "generationConfig": {"temperature": 0, "maxOutputTokens": 8192}}
        req = urllib.request.Request(
            f"https://generativelanguage.googleapis.com/v1beta/models/{model}:generateContent",
            data=json.dumps(body).encode(),
            headers={"Content-Type": "application/json", "x-goog-api-key": self._key})
        try:
            with urllib.request.urlopen(req, timeout=self.cfg.gemma_timeout) as r:
                d = json.loads(r.read().decode())
        except urllib.error.HTTPError as e:
            retry = e.code in (429, 500, 502, 503, 504)
            raise _GemmaError(f"HTTP {e.code}", retry) from None
        except Exception as e:                       # timeouts, connection resets
            raise _GemmaError(type(e).__name__, True) from None
        try:
            parts = d["candidates"][0]["content"]["parts"]
        except (KeyError, IndexError):
            raise _GemmaError("empty response", False) from None
        # the model returns its reasoning as parts flagged thought=True; keep only the answer
        text = "".join(p.get("text", "") for p in parts if not p.get("thought")).strip()
        text = re.sub(r"^```\w*\n|\n```$", "", text).strip()
        self._usage = d.get("usageMetadata", {})
        return text

    def transcribe(self, image) -> Optional[str]:
        import io
        import time
        if not self.available:
            return None
        buf = io.BytesIO()
        image.convert("L").save(buf, "JPEG", quality=85)
        for model in (self.cfg.gemma_model, self.cfg.gemma_fallback_model):
            for attempt in range(self.cfg.gemma_retries + 1):
                t0 = time.perf_counter()
                self._usage = {}
                try:
                    text = self._call(model, buf.getvalue())
                except _GemmaError as e:
                    self.last_error = f"{model}: {e}"
                    self.attempts.append(dict(model=model, ok=False, error=str(e), seconds=round(time.perf_counter() - t0, 2)))
                    if e.retry and attempt < self.cfg.gemma_retries:
                        time.sleep(5 * (attempt + 1))
                        continue
                    break
                self.attempts.append(dict(
                    model=model, ok=bool(text), error=None, seconds=round(time.perf_counter() - t0, 2),
                    prompt_tokens=self._usage.get("promptTokenCount"),
                    thought_tokens=self._usage.get("thoughtsTokenCount"),
                    output_tokens=self._usage.get("candidatesTokenCount")))
                if text:
                    self.calls += 1
                    self.last_model = model
                    return text
                break
        return None


class _GemmaError(Exception):
    def __init__(self, msg: str, retry: bool):
        super().__init__(msg)
        self.retry = retry


def get_reader(cfg: Config) -> VisionReader:
    return RapidOCRReader()


def get_gemma(cfg: Config) -> GemmaVisionReader:
    return GemmaVisionReader(cfg)


# ----------------------------------------------------------------------- shared helpers
def _is_table_line(t: str) -> bool:
    return t.count("|") >= 2


def _heading_text(t: str) -> bool:
    return t.strip().lower().rstrip(":") in HEADING_WORDS


def lines_to_blocks(lines: list, body_size: float = 0.0) -> list:
    """Group lines into paragraph, heading, title and table blocks."""
    blocks: list = []
    cur: list = []
    table_rows: list = []

    def flush_para():
        if not cur:
            return
        text = re.sub(r"\s+", " ", " ".join(l.text.strip() for l in cur)).strip()
        if text:
            first = cur[0]
            kind = "para"
            if _heading_text(text):
                kind = "heading"
            elif body_size and first.size and first.size >= body_size * 1.6:
                kind = "title"
            elif body_size and first.size and first.size >= body_size * 1.2:
                kind = "heading"
            blocks.append(Block(kind, text, first.page, conf=min(l.conf for l in cur), font_size=first.size))
        cur.clear()

    def flush_table():
        if not table_rows:
            return
        rows = [[c.strip() for c in re.split(r"\s*\|\s*", r.text)] for r in table_rows]
        blocks.append(Block("table", "", table_rows[0].page, rows=rows, conf=min(r.conf for r in table_rows)))
        table_rows.clear()

    prev: Optional[Line] = None
    for ln in lines:
        if ln.rows is not None:
            flush_para()
            flush_table()
            blocks.append(Block("table", "", ln.page, rows=ln.rows, conf=ln.conf))
            prev = None
            continue
        if _is_table_line(ln.text):
            flush_para()
            table_rows.append(ln)
            prev = ln
            continue
        flush_table()
        if prev is not None and cur:
            pitch = ln.top - prev.top
            height = max(prev.bottom - prev.top, 1.0)
            geo = ln.page != prev.page or pitch > GAP_FACTOR * height
            size = bool(prev.size and ln.size and abs(prev.size - ln.size) > 0.5)
            nxt = ln.text.strip()
            sem = (prev.text.rstrip().endswith(TERMINAL) and bool(re.match(r"[A-Z0-9]", nxt))
                   and not ANSWER_START.match(nxt))
            if (geo or size or sem or _heading_text(prev.text) or _heading_text(ln.text)
                    or CLAUSE_START.match(ln.text.strip())):
                flush_para()
        cur.append(ln)
        prev = ln
    flush_para()
    flush_table()
    return blocks


def _finalize(blocks: list) -> list:
    for b in blocks:
        if b.kind in ("title", "heading", "para"):
            b.kind = "title"
            break
    seen = False
    for b in blocks:
        if b.kind == "title":
            if seen:
                b.kind = "heading"
            seen = True
    return blocks


_MONTHS = "January|February|March|April|May|June|July|August|September|October|November|December"
_SPACING_FIXES = [
    (re.compile(r"\b(USD|EUR|GBP)(?=\d)"), r"\1 "),                       # USD100 -> USD 100
    (re.compile(r"(?<=[A-Za-z]):(?=[A-Za-z0-9])"), ": "),                 # fee:USD -> fee: USD
    (re.compile(r"(?<=\d)(?=(?:calendar|business) days)"), " "),          # 4calendar days
    (re.compile(r"(?<=\d)(?=(?:hours|months|weeks|minutes|kg)\b)"), " "),  # 26weeks
    (re.compile(rf"(?<=\d)(?=(?:{_MONTHS}) \d{{4}})"), " "),              # 24June 2022
    (re.compile(rf"(?<=[a-z])(?=\d{{1,2}} (?:{_MONTHS}) \d{{4}})"), " "),  # on24 June 2022
    (re.compile(rf"(?<=[a-z])(?=(?:{_MONTHS}) \d{{1,2}}, \d{{4}})"), " "),  # onNovember 26, 2023
]


def _fix_ocr_spacing(text: str) -> str:
    """Repair the few space drops OCR makes around currency, units, dates and colons."""
    for rx, rep in _SPACING_FIXES:
        text = rx.sub(rep, text)
    return text


def _ocr_lines(items: list, page_no: int) -> list:
    items = sorted(items, key=lambda i: (i.top + i.bottom) / 2)
    groups: list = []
    for it in items:
        cy, h = (it.top + it.bottom) / 2, it.bottom - it.top
        if groups and abs(cy - groups[-1]["cy"]) < 0.5 * max(h, groups[-1]["h"]):
            groups[-1]["items"].append(it)
        else:
            groups.append({"cy": cy, "h": h, "items": [it]})
    lines = []
    for g in groups:
        its = sorted(g["items"], key=lambda i: i.x0)
        text = " ".join(i.text.strip() for i in its)
        text = _fix_ocr_spacing(text)
        lines.append(Line(text, min(i.top for i in its), max(i.bottom for i in its), page_no, 0.0,
                          sum(i.score for i in its) / len(its), None,
                          min(i.x0 for i in its), max(i.x1 for i in its),
                          min(i.cy0 for i in its), max(i.cy1 for i in its)))
    return lines


def _reread_low_conf_lines(lines: list, img, reader: VisionReader, cfg: Config) -> int:
    """Re-OCR each low-confidence line as its own crop; keep the result only if clearly better.

    The same engine reads a line correctly on its own that it garbles inside the full page.
    """
    fixed = 0
    for ln in lines:
        if ln.conf >= cfg.low_conf_line or not ln.x1:
            continue
        pad = 10
        w, h = img.size
        crop = img.crop((max(int(ln.x0) - pad, 0), max(int(ln.cy0) - pad, 0),
                         min(int(ln.x1) + pad, w), min(int(ln.cy1) + pad, h)))
        cand = _ocr_lines(reader.read_page(crop), ln.page)
        if not cand:
            continue
        mid = crop.size[1] / 2
        best = min(cand, key=lambda c: abs((c.top + c.bottom) / 2 - mid))
        if best.conf > ln.conf + 0.05:
            ln.text, ln.conf = best.text, best.conf
            fixed += 1
    return fixed


def _text_to_lines(text: str, page_no: int) -> list:
    """Turn a transcription into Lines with synthetic geometry (blank line = paragraph break)."""
    lines, y = [], 0.0
    for raw in text.splitlines():
        if raw.strip():
            lines.append(Line(raw.strip(), y, y + 25.0, page_no, 0.0, 0.9))
        y += 30.0
    return lines


def _tokens(s: str) -> Counter:
    return Counter(re.findall(r"[a-z0-9]+", s.lower()))


def _agrees(ocr_lines: list, other: list, min_recall: float = 0.95) -> bool:
    """A second reading is trusted only if it contains the words OCR was confident about."""
    sure = _tokens(" ".join(l.text for l in ocr_lines if l.conf >= 0.9))
    if sum(sure.values()) < 10:
        return False
    got = _tokens(" ".join(l.text for l in other))
    return sum((sure & got).values()) / sum(sure.values()) >= min_recall


def _ocr_issues(lines: list, cfg: Config) -> list:
    """Signals that an OCR page may be wrong: low-confidence lines and gaps in clause numbering."""
    issues = []
    for l in lines:
        if l.conf < cfg.low_conf_line:
            issues.append(("low_confidence_line", f"{l.conf:.2f}: {l.text[:80]}"))
    nums = []
    for l in lines:
        t = l.text.strip()
        if "|" not in t and CLAUSE_START.match(t):
            a, b = re.split(r"[.,]", t.split()[0])[:2]
            nums.append((int(a), int(b)))
    for (a1, b1), (a2, b2) in zip(nums, nums[1:]):
        if a1 == a2 and b2 != b1 + 1:
            issues.append(("clause_number_gap", f"{a1}.{b1} -> {a2}.{b2}"))
    return issues


# ----------------------------------------------------------------------- per-format parsers
def parse_txt(path: Path) -> ParsedDoc:
    lines = []
    for i, raw in enumerate(path.read_text(encoding="utf-8", errors="replace").splitlines()):
        if raw.strip():
            lines.append(Line(raw.strip(), float(i * 20), float(i * 20 + 10), 1))
    blocks = []
    table_rows: list = []
    for ln in lines:
        if _is_table_line(ln.text):
            table_rows.append([c.strip() for c in re.split(r"\s*\|\s*", ln.text)])
            continue
        if table_rows:
            blocks.append(Block("table", rows=table_rows))
            table_rows = []
        blocks.append(Block("heading" if _heading_text(ln.text) else "para", ln.text))
    if table_rows:
        blocks.append(Block("table", rows=table_rows))
    return ParsedDoc(_finalize(blocks), 1, "txt", 1.0, [1.0])


def parse_docx(path: Path) -> ParsedDoc:
    import docx
    from docx.table import Table as DTable
    from docx.text.paragraph import Paragraph as DPara
    d = docx.Document(str(path))
    blocks = []
    for child in d.element.body.iterchildren():
        if child.tag.endswith("}p"):
            p = DPara(child, d)
            text = p.text.strip()
            if not text:
                continue
            style = (p.style.name or "").lower() if p.style is not None else ""
            kind = "title" if style == "title" else "heading" if style.startswith("heading") else "para"
            if kind == "para" and _heading_text(text):
                kind = "heading"
            blocks.append(Block(kind, text))
        elif child.tag.endswith("}tbl"):
            t = DTable(child, d)
            rows = [[c.text.strip() for c in r.cells] for r in t.rows]
            blocks.append(Block("table", rows=rows))
    return ParsedDoc(_finalize(blocks), 1, "docx", 1.0, [1.0])


def parse_pdf(path: Path, cfg: Config, reader: VisionReader, gemma=None) -> ParsedDoc:
    import pdfplumber
    import pypdfium2 as pdfium

    page_lines: list = []
    page_conf: list = []
    warnings: list = []
    notes: list = []
    stats = dict(text_pages=0, ocr_pages=0, ocr_seconds=0.0, larger_scale_retries=0,
                 lines_reread=0, gemma_pages=0)
    methods: set = set()
    sizes: Counter = Counter()
    pdfium_doc = None
    with pdfplumber.open(str(path)) as pdf:
        n_pages = len(pdf.pages)
        for pi, page in enumerate(pdf.pages, 1):
            if len(page.chars) >= cfg.min_text_chars_per_page:
                tbls = page.find_tables()
                bboxes = [t.bbox for t in tbls]

                def keep(obj, bb=bboxes):
                    if obj.get("object_type") != "char":
                        return True
                    cx, cy = (obj["x0"] + obj["x1"]) / 2, (obj["top"] + obj["bottom"]) / 2
                    return not any(b[0] <= cx <= b[2] and b[1] <= cy <= b[3] for b in bb)

                fp = page.filter(keep) if bboxes else page
                lines = []
                for l in fp.extract_text_lines(return_chars=True):
                    sz = round(statistics.median(c["size"] for c in l["chars"]), 1)
                    sizes[sz] += len(l["chars"])
                    lines.append(Line(l["text"], l["top"], l["bottom"], pi, sz))
                for t in tbls:
                    rows = [[(c or "").replace("\n", " ").strip() for c in r] for r in t.extract()]
                    lines.append(Line("", t.bbox[1], t.bbox[3], pi, rows=rows))
                lines.sort(key=lambda x: x.top)
                page_lines.append(lines)
                page_conf.append(1.0)
                stats["text_pages"] += 1
                methods.add("text")
            else:
                if pdfium_doc is None:
                    pdfium_doc = pdfium.PdfDocument(str(path))
                # 1) full-page OCR, with line-crop re-reads; 2) once more at a larger scale if still suspect
                best = None
                t_ocr = time.perf_counter()
                for si, scale in enumerate((cfg.ocr_scale, cfg.ocr_scale * 1.5)):
                    img = pdfium_doc[pi - 1].render(scale=scale).to_pil()
                    stats["larger_scale_retries"] += 1 if si else 0
                    lines = _ocr_lines(reader.read_page(img), pi)
                    fixed = _reread_low_conf_lines(lines, img, reader, cfg)
                    stats["lines_reread"] += fixed
                    if fixed:
                        notes.append((pi, "line_reread", f"{fixed} line(s) fixed by re-reading the crop"))
                    issues = _ocr_issues(lines, cfg)
                    mean_conf = sum(l.conf for l in lines) / len(lines) if lines else 0.0
                    cand = (len(issues), -mean_conf, lines, issues, img)
                    if best is None or cand[:2] < best[:2]:
                        best = cand
                    if not issues:
                        break
                _, neg_conf, lines, issues, img = best
                # 3) Gemma 4 reads the whole page; trusted only if it agrees with the confident OCR text
                if issues and gemma is not None and gemma.available:
                    text = gemma.transcribe(img)
                    g_lines = _text_to_lines(text, pi) if text else []
                    if g_lines and _agrees(lines, g_lines) and not _ocr_issues(g_lines, cfg):
                        notes.append((pi, "gemma_transcribed", gemma.last_model or ""))
                        stats["gemma_pages"] += 1
                        lines, issues, neg_conf = g_lines, [], -0.9
                    else:
                        notes.append((pi, "gemma_rejected", gemma.last_error or "reading disagreed with OCR"))
                warnings += [(pi, reason, detail) for reason, detail in issues]
                page_lines.append(lines)
                page_conf.append(-neg_conf)
                stats["ocr_pages"] += 1
                stats["ocr_seconds"] += time.perf_counter() - t_ocr
                methods.add("ocr")
    body = sizes.most_common(1)[0][0] if sizes else 0.0
    blocks = []
    for lines in page_lines:
        blocks += lines_to_blocks(lines, body)
    method = "pdf_text" if methods == {"text"} else "pdf_ocr" if methods == {"ocr"} else "pdf_mixed"
    low = [i + 1 for i, c in enumerate(page_conf) if c < cfg.low_conf_page]
    conf = sum(page_conf) / len(page_conf) if page_conf else 0.0
    stats["ocr_seconds"] = round(stats["ocr_seconds"], 3)
    return ParsedDoc(_finalize(blocks), n_pages, method, conf, page_conf, low, warnings, notes, stats)


def parse_file(path: Path, cfg: Config, reader: VisionReader, gemma=None) -> ParsedDoc:
    ext = path.suffix.lower()
    if ext == ".txt":
        return parse_txt(path)
    if ext == ".docx":
        return parse_docx(path)
    if ext == ".pdf":
        return parse_pdf(path, cfg, reader, gemma)
    raise ValueError(f"Unsupported file type: {ext}")
