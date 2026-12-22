"""Stage 6: privacy masking of personal data before anything is indexed or embedded.

Emails and phone numbers are masked by pattern. Person names are masked when they appear
in a clear context (contact lines, 'Issued by'), and then everywhere else in the same document.
Only salted hashes of the removed values are kept (never the values themselves).
"""
from __future__ import annotations

import hashlib
import re

EMAIL_RE = re.compile(r"[A-Za-z0-9._%+\-]+@[A-Za-z0-9.\-]+\.[A-Za-z]{2,}")
PHONE_RE = re.compile(r"(?<![\w+])\+\d{1,3}[\s.\-]?(?:\(?\d{2,4}\)?[\s.\-]?){2,4}\d{2,4}(?!\w)")
NAME_CTX = re.compile(
    r"(?:contact|Issued by:?|Prepared by:?|Approved by:?|Signed:?)\s+"
    r"(?P<n>[A-Z][a-z]+(?:\s[A-Z][a-z]+){1,2})")


def find_names(texts: list) -> set:
    names = set()
    for t in texts:
        for m in NAME_CTX.finditer(t):
            names.add(m.group("n").strip())
    return names


def mask_text(text: str, names: set) -> tuple:
    """Return (masked_text, [(kind, original_value), ...])."""
    found: list = []
    for n in sorted(names, key=len, reverse=True):
        if n in text:
            found.append(("PERSON", n))
            text = text.replace(n, "[PERSON]")
    for m in EMAIL_RE.finditer(text):
        found.append(("EMAIL", m.group(0)))
    text = EMAIL_RE.sub("[EMAIL]", text)
    for m in PHONE_RE.finditer(text):
        found.append(("PHONE", m.group(0)))
    text = PHONE_RE.sub("[PHONE]", text)
    return text, found


def salted_hash(value: str, salt: str) -> str:
    return hashlib.sha256((salt + value).encode("utf-8")).hexdigest()
