"""Stage 4: metadata extraction with a fallback chain. Unknown stays unknown.

Chain per field: header block -> body sentences -> title/wording -> filename -> not found (None).
Every field carries its source and a confidence so downstream steps can tell what was inferred.
"""
from __future__ import annotations

import re
from datetime import date
from typing import Optional

from ..config import Config

MONTHS = {m: i + 1 for i, m in enumerate(
    ["january", "february", "march", "april", "may", "june", "july", "august",
     "september", "october", "november", "december"])}
_MON = "|".join(list(MONTHS) + [m[:3] for m in MONTHS if len(m) > 3] + ["sept"])
ISO_RE = re.compile(r"\b(\d{4})-(\d{2})-(\d{2})\b")
DMY_RE = re.compile(rf"\b(\d{{1,2}})(?:st|nd|rd|th)?\s+(?:of\s+)?({_MON})\.?,?\s+(\d{{4}})\b", re.I)
MDY_RE = re.compile(rf"\b({_MON})\.?\s+(\d{{1,2}})(?:st|nd|rd|th)?,?\s+(\d{{4}})\b", re.I)
DATE_ANY = (rf"(?:\d{{4}}-\d{{2}}-\d{{2}}|\d{{1,2}}(?:st|nd|rd|th)?\s+(?:of\s+)?(?:{_MON})\.?,?\s+\d{{4}}|"
            rf"(?:{_MON})\.?\s+\d{{1,2}}(?:st|nd|rd|th)?,?\s+\d{{4}})")
EFFECTIVE_RES = [
    (re.compile(rf"takes effect on ({DATE_ANY})", re.I), 0.95),
    (re.compile(rf"effective date:?\s*({DATE_ANY})", re.I), 0.9),
    (re.compile(rf"(?:comes?|come) into (?:effect|force) on ({DATE_ANY})", re.I), 0.9),
    (re.compile(rf"Proposed effective date:?\s*({DATE_ANY})", re.I), 0.9),
    (re.compile(rf"effective (?:from|as of) ({DATE_ANY})", re.I), 0.8),
    (re.compile(rf"with effect from ({DATE_ANY})", re.I), 0.7),
]
EXPIRY_RE = re.compile(rf"(?:expires|valid until|expiry date:?) (?:on )?({DATE_ANY})", re.I)
ID_IN_TEXT = re.compile(r"\b([A-Z]{1,6}-(?:\d{4}-\d{2,4}|[A-Z0-9]{2,8}-\d{2,4}))\b")      # ED-2026-07, HR-POL-2024-001
DOC_ID_FILE = re.compile(r"^([A-Z]{2,6}(?:-[A-Z0-9]{2,8}){1,3})")
TYPE_WORDS = {"policy": "POLICY", "amendment": "AMENDMENT", "circular": "CIRCULAR",
              "notice": "NOTICE", "faq": "FAQ", "handbook": "POLICY", "manual": "POLICY", "guideline": "POLICY",
              "guidelines": "POLICY", "procedure": "POLICY", "standard": "POLICY", "memo": "CIRCULAR", "memorandum": "CIRCULAR",
              "directive": "DIRECTIVE", "executive directive": "DIRECTIVE"}
ID_TYPE = {"POL": "POLICY", "AMD": "AMENDMENT", "CIR": "CIRCULAR", "NTC": "NOTICE", "NOT": "NOTICE", "FAQ": "FAQ", "ED": "DIRECTIVE"}
DRAFT_WORDS = ("draft", "proposed", "pending", "under review", "not approved", "unapproved", "consultation")


def _month(name: str) -> int:
    return next(i for k, i in MONTHS.items() if k.startswith(name.lower()[:3]))


def parse_date(s: Optional[str]) -> Optional[date]:
    if not s:
        return None
    try:
        m = ISO_RE.search(s)
        if m:
            return date(int(m.group(1)), int(m.group(2)), int(m.group(3)))
        m = DMY_RE.search(s)
        if m:
            return date(int(m.group(3)), _month(m.group(2)), int(m.group(1)))
        m = MDY_RE.search(s)
        if m:
            return date(int(m.group(3)), _month(m.group(1)), int(m.group(2)))
    except ValueError:
        return None
    return None


def _f(value, source: str, conf: float) -> dict:
    return {"value": value, "source": source, "confidence": conf}


def _type_from_title(title: str) -> Optional[str]:
    t = (title or "").lower()
    t = t[len("draft:"):].strip() if t.startswith("draft:") else t
    if t.startswith("amendment to") or " amendment" in t[:40]:
        return "AMENDMENT"
    if t.startswith("circular"):
        return "CIRCULAR"
    if t.startswith("notice"):
        return "NOTICE"
    if "frequently asked questions" in t or t.endswith(" faq"):
        return "FAQ"
    if re.search(r"\bdirective\b", t):
        return "DIRECTIVE"          # an instruction from the top of the company: it outranks the handbooks
    if re.search(r"\b(memo|memorandum)\b", t):
        return "CIRCULAR"
    if re.search(r"\b(policy|policies|handbook|manual|guidelines?|procedures?|code of conduct|standards?)\b", t):
        return "POLICY"
    return None


def extract_metadata(title: str, header: dict, para_texts: list, filename: str, cfg: Config) -> dict:
    """Return {field: {value, source, confidence}} for one document."""
    m: dict = {"title": _f(title or None, "title_block" if title else "not_found", 0.95 if title else 0.0)}
    body = " ".join(para_texts)

    # doc id
    if header.get("document id"):
        m["doc_id"] = _f(header["document id"], "header", 0.99)
    else:
        fm = DOC_ID_FILE.match(filename)
        im = next((mm for mm in (ID_IN_TEXT.search(s) for s in [title or ""] + list(para_texts[:3])) if mm), None)
        m["doc_id"] = (_f(fm.group(1), "filename", 0.9) if fm else _f(im.group(1), "title_or_opening", 0.75) if im else _f(None, "not_found", 0.0))

    # doc type
    t = header.get("type", "").strip().lower()
    id_type = next((ID_TYPE[p] for p in (m["doc_id"]["value"] or "").split("-")[1:] if p in ID_TYPE), None)
    if t in TYPE_WORDS:
        m["doc_type"] = _f(TYPE_WORDS[t], "header", 0.99)
    elif _type_from_title(title):
        m["doc_type"] = _f(_type_from_title(title), "title_pattern", 0.85)
    elif id_type:
        m["doc_type"] = _f(id_type, "document_id", 0.8)
    else:
        bm = re.search(r"\bThis (policy|amendment|circular|notice|FAQ)\b", body, re.I)
        m["doc_type"] = _f(TYPE_WORDS[bm.group(1).lower()], "body_wording", 0.7) if bm else _f(None, "not_found", 0.0)

    # authority
    label = header.get("authority", "").lower()
    a = None
    if m["doc_type"]["value"] == "DIRECTIVE":
        m["authority"] = _f(cfg.authority_map["DIRECTIVE"], "inferred_from_doc_type", 0.9)
    elif label:
        a = (1 if any(w in label for w in ("policy", "board", "executive", "ceo", "chief", "legal", "regulat", "supreme", "binding", "override"))
             else 2 if any(w in label for w in ("circular", "management", "memo", "department", "manager"))
             else 3 if any(w in label for w in ("faq", "informational", "guidance", "non-binding", "advisory")) else None)
    if "authority" in m:
        pass
    elif a:
        m["authority"] = _f(a, "header", 0.95)
    elif m["doc_type"]["value"] and cfg.authority_map.get(m["doc_type"]["value"]) is not None:
        m["authority"] = _f(cfg.authority_map[m["doc_type"]["value"]], "inferred_from_doc_type", 0.7)
    else:
        m["authority"] = _f(None, "unrecognised_label" if label else "not_found", 0.0)

    # status: ACTIVE, IN FORCE, CURRENT, APPROVED -> APPROVED; DRAFT, PROPOSED, UNDER REVIEW -> DRAFT
    st = header.get("status", "").strip().lower()
    if st and any(w in st for w in DRAFT_WORDS):
        m["status"] = _f("DRAFT", "header", 0.95)
    elif st:
        m["status"] = _f("APPROVED", "header", 0.9 if st == "approved" else 0.8)
    elif (title or "").lower().startswith("draft:") or "DRAFT - NOT APPROVED" in body:
        m["status"] = _f("DRAFT", "draft_marker", 0.9)
    else:
        m["status"] = _f("APPROVED", "assumed_no_draft_marker", 0.6)

    # version
    m["version"] = _f(header["version"], "header", 0.99) if header.get("version") else _f(None, "not_found", 0.0)

    # dates
    m["issue_date"] = (_f(parse_date(header.get("issue date")), "header", 0.99)
                       if header.get("issue date") else _f(None, "not_found", 0.0))
    eff = None
    if header.get("effective date") and header["effective date"].lower() != "none":
        eff = parse_date(header["effective date"])
    if eff:
        m["effective_date"] = _f(eff, "header", 0.99)
    else:
        found = None
        for rx, conf in EFFECTIVE_RES:
            for txt in para_texts:
                mm = rx.search(txt)
                if mm:
                    found = (parse_date(mm.group(1)), conf)
                    break
            if found:
                break
        if found and found[0]:
            m["effective_date"] = _f(found[0], "body_sentence", found[1])
        elif m["issue_date"]["value"]:
            m["effective_date"] = _f(m["issue_date"]["value"], "issue_date", 0.6)
        else:
            m["effective_date"] = _f(None, "not_found", 0.0)
    ex_hdr = header.get("expiry date")
    if ex_hdr is not None and ex_hdr != "":
        m["expiry_date"] = _f(parse_date(ex_hdr), "header", 0.99)   # 'none' parses to None, meaning no expiry
    else:
        em = next((EXPIRY_RE.search(t) for t in para_texts if EXPIRY_RE.search(t)), None)
        m["expiry_date"] = _f(parse_date(em.group(1)), "body_sentence", 0.9) if em else _f(None, "not_stated", 0.5)
    return m


def flat(meta: dict) -> dict:
    """Plain values for SQL columns."""
    def v(k):
        x = meta[k]["value"]
        return x.isoformat() if isinstance(x, date) else x
    return {k: v(k) for k in meta}
