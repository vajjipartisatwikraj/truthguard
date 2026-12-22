"""Evidence passport: one JSON record per answer, linked in a SHA-256 hash chain so edits are detectable."""
from __future__ import annotations

import hashlib
import json
import threading
from datetime import datetime, timezone
from pathlib import Path

GENESIS = "0" * 64


def _digest(body: dict) -> str:
    return hashlib.sha256(json.dumps(body, sort_keys=True, default=str).encode("utf-8")).hexdigest()


class AuditLog:
    def __init__(self, path: Path, reset: bool = False):
        self.path = Path(path)
        self.path.parent.mkdir(parents=True, exist_ok=True)
        if reset and self.path.exists():
            self.path.unlink()
        self._lock = threading.Lock()
        self.last = GENESIS
        if self.path.exists():
            lines = self.path.read_text(encoding="utf-8").splitlines()
            if lines:
                self.last = json.loads(lines[-1])["hash"]

    def append(self, body: dict) -> dict:
        with self._lock:
            body = {**body, "prev_hash": self.last, "logged_at": datetime.now(timezone.utc).isoformat(timespec="seconds")}
            entry = {**body, "hash": _digest(body)}
            with open(self.path, "a", encoding="utf-8") as fh:
                fh.write(json.dumps(entry, default=str) + "\n")
            self.last = entry["hash"]
            return entry


def verify_chain(path: Path) -> dict:
    prev, n = GENESIS, 0
    for i, line in enumerate(Path(path).read_text(encoding="utf-8").splitlines(), 1):
        e = json.loads(line)
        h = e.pop("hash")
        if e.get("prev_hash") != prev or _digest(e) != h:
            return dict(ok=False, entries=n, first_bad_line=i)
        prev, n = h, n + 1
    return dict(ok=True, entries=n, first_bad_line=None)


def build_passport(question: str, as_of, region, config: dict, retrieval: dict, res: dict, answer: dict, llm_meta: dict, timings: dict,
                   critic=None) -> dict:
    return dict(critic=critic, 
        passport_version=1, question=question, as_of_date=str(as_of), region=region, config=config, retrieval=retrieval,
        resolution=dict(status=res["status"], final_value=res["final_value"], rule_applied=res["rule_applied"], reason=res["reason"],
                        policy=res["policy"], steps=res["steps"],
                        winners=[{k: c[k] for k in ("chunk_id", "doc_id", "doc_type", "clause_no", "value", "effective_date", "authority")} for c in res["winners"]],
                        not_used=[{k: c[k] for k in ("chunk_id", "doc_id", "doc_type", "clause_no", "value", "effective_date", "authority", "why")} for c in res["others"]]),
        answer=answer, llm=llm_meta, timings_ms=timings)
