"""Dev Mode must stay removable: the product may not import it, except the one guarded line in the app factory."""
from __future__ import annotations

import re
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
PRODUCT = [p for p in (ROOT / "truthguard").rglob("*.py") if "devtools" not in p.parts]


def test_product_python_does_not_import_devtools():
    offenders = []
    for p in PRODUCT:
        for n, line in enumerate(p.read_text(encoding="utf-8").splitlines(), 1):
            if re.search(r"\bdevtools\b", line) and re.match(r"\s*(from|import)\s", line):
                offenders.append(f"{p.relative_to(ROOT)}:{n}")
    assert len(offenders) <= 1, offenders       # only create_app, behind `if settings.dev_mode`
    assert all(o.replace("\\", "/").startswith("truthguard/api/main.py") for o in offenders), offenders


def test_frontend_product_does_not_import_dev_mode():
    src = ROOT / "frontend" / "src"
    if not src.exists():
        return
    offenders = []
    for p in list(src.rglob("*.ts")) + list(src.rglob("*.tsx")):
        if "dev-mode" in p.parts:
            continue
        for n, line in enumerate(p.read_text(encoding="utf-8").splitlines(), 1):
            if re.search(r"from\s+['\"].*dev-mode|import\(['\"].*dev-mode", line):
                offenders.append(f"{p.relative_to(ROOT)}:{n}")
    assert len(offenders) <= 1, offenders       # only the guarded lazy import in the app shell
