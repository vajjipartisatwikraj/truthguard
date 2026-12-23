"""Rule-based extraction of structured facts from one clause.

Unknown stays unknown: if no pattern matches, only the value (if any) is extracted and the
topic stays None. An LLM fallback can be plugged in later (cfg.use_llm_fallback).
"""
from __future__ import annotations

import re
from typing import Optional

from .models import RuleInfo

DOC_ID = r"[A-Z]{2,6}(?:-[A-Z0-9]{2,8}){1,3}"       # AC-POL-7701, HR-POL-2024-001
REG = r"(?: in (?P<rg>EU|US|APAC|UK))?"

PATTERNS = [
    re.compile(rf"^The (?P<ph>.+?) for (?P<sb>.+?){REG} is (?P<val>.+?)\.?$"),
    re.compile(rf"^For (?P<sb>.+?){REG}, the applicable (?P<ph>.+?) is set at (?P<val>.+?)\.?$"),
    re.compile(rf"^Regarding (?P<sb>.+?){REG}: the (?P<ph>.+?) shall be (?P<val>.+?)\.?$"),
    re.compile(rf"^(?P<sb>.+?){REG} are subject to the following (?P<ph>.+?): (?P<val>.+?)\.?$"),
    re.compile(rf"^Q: What is the (?P<ph>.+?) for (?P<sb>.+?){REG}\? A: (?P<val>.+?)\.?$"),
]
AMEND_PREFIX = re.compile(rf"^Clause (?P<no>\d+\.\d+) of (?P<doc>{DOC_ID}) is amended to read: (?P<rest>.+)$")
WITHDRAW = re.compile(
    rf"^Clause (?P<no>\d+\.\d+) of (?P<doc>{DOC_ID}) \((?P<ph>.+?) for (?P<sb>.+?)\) is withdrawn "
    r"with effect from (?P<d>.+?)\. No replacement provision applies\.?$")
EXCEPTION = re.compile(r"^(?P<v>.+?), except for (?P<g>.+?), for whom it is (?P<e>.+)$")
TABLE_TOPIC = re.compile(r"^(?P<ph>.+?) - (?P<sb>.+?)(?: \((?P<rg>[^)]+)\))?$")
CURRENCY = {"usd": "usd", "us$": "usd", "$": "usd", "eur": "eur", "€": "eur", "gbp": "gbp", "£": "gbp", "inr": "inr", "₹": "inr"}
VAL_RE = re.compile(
    r"(?:(?P<cur>USD|EUR|GBP|INR|US\$|\$|€|£|₹)\s?(?P<amt>\d[\d,]*(?:\.\d+)?))|"
    r"(?:(?P<num>\d[\d,]*(?:\.\d+)?)\s*[-\s]?"
    r"(?P<unit>%|(?:calendar|business|working)[-\s]+days?|hours?|hrs?|kg|months?|weeks?|minutes?|mins?|days?|years?)(?![A-Za-z]))",
    re.I)


def _unit(u: str) -> str:
    """'calendar days' -> days, '6-month' -> months, '%' -> percent. Business and working days stay apart from calendar days."""
    u = re.sub(r"\s+", " ", u.lower())
    if u == "%":
        return "percent"
    if u.startswith("calendar"):
        return "days"
    if u.startswith(("business", "working")):
        return "business_days"
    for stem, name in (("hour", "hours"), ("hr", "hours"), ("month", "months"), ("week", "weeks"), ("min", "minutes"), ("day", "days"), ("year", "years")):
        if u.startswith(stem):
            return name
    return u


def _pre(text: str) -> str:
    """'1,000 USD' and '$1,000' -> 'USD 1,000'; 'percent' -> '%'."""
    t = re.sub(r"(\d[\d,]*(?:\.\d+)?)\s*(?:USD|dollars)\b", r"USD \1", text or "", flags=re.I)
    return re.sub(r"(\d+(?:\.\d+)?)\s*(?:percent|per cent)\b", r"\1%", t, flags=re.I)


def norm(s: Optional[str]) -> str:
    return re.sub(r"\s+", " ", (s or "").strip().lower())


def make_rule_key(topic: Optional[str], subject: Optional[str], region: Optional[str]) -> Optional[str]:
    if not topic or not subject:
        return None
    return f"{norm(topic)}|{norm(subject)}|{(region or '').lower()}"


def parse_value(text: str):
    """Return (value_num, unit) from a value string, or (None, None)."""
    m = VAL_RE.search(_pre(text))
    if not m:
        return None, None
    if m.group("cur"):
        return float(m.group("amt").replace(",", "")), CURRENCY[m.group("cur").lower()]
    return float(m.group("num").replace(",", "")), _unit(m.group("unit"))


def _from_match(m, info: RuleInfo) -> RuleInfo:
    info.topic, info.subject, info.region = m.group("ph").strip(), m.group("sb").strip(), m.group("rg")
    val = m.group("val").strip().rstrip(".")
    ex = EXCEPTION.match(val)
    if ex:
        val = ex.group("v").strip()
        en, eu = parse_value(ex.group("e"))
        info.exception = {"group": ex.group("g").strip(), "value_text": ex.group("e").strip().rstrip("."),
                          "value_num": en, "unit": eu}
    info.value_text = val
    info.value_num, info.unit = parse_value(val)
    return info


def extract_rule(text: str) -> RuleInfo:
    """Extract topic, subject, region, value and exception from one clause text."""
    text = text.strip()
    info = RuleInfo()
    m = WITHDRAW.match(text)
    if m:
        info.topic, info.subject = m.group("ph").strip(), m.group("sb").strip()
        info.withdrawn = True
        info.value_text = "WITHDRAWN"
        info.amends_doc, info.amends_clause = m.group("doc"), m.group("no")
        info.rule_key = make_rule_key(info.topic, info.subject, None)
        return info
    m = AMEND_PREFIX.match(text)
    if m:
        info.amends_doc, info.amends_clause = m.group("doc"), m.group("no")
        text = m.group("rest").strip()
    for p in PATTERNS:
        m = p.match(text)
        if m:
            _from_match(m, info)
            info.rule_key = make_rule_key(info.topic, info.subject, info.region)
            return info
    vm = VAL_RE.search(text)
    if vm:
        info.value_text = vm.group(0)
        info.value_num, info.unit = parse_value(info.value_text)
    return info


def extract_table_rule(cells: list) -> RuleInfo:
    """Extract a rule from a table row of the form [clause, 'topic - subject (region)', value]."""
    info = RuleInfo()
    if len(cells) >= 3:
        m = TABLE_TOPIC.match(cells[1].strip())
        if m:
            info.topic, info.subject, info.region = m.group("ph").strip(), m.group("sb").strip(), m.group("rg")
            info.rule_key = make_rule_key(info.topic, info.subject, info.region)
        info.value_text = cells[2].strip()
        info.value_num, info.unit = parse_value(info.value_text)
    return info
