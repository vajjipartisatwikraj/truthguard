"""Trust rules: which source wins when documents disagree. Versioned; every change is written to a hash-chained audit file.

Version 1 is made from the engine defaults and the calibration the evaluations produced.
"""
from __future__ import annotations

import json
import os

from ...audit import AuditLog
from ..core.database import AppDb, now
from ..core.settings import Settings
from ..schemas.models import LINK_TYPES, TrustConfigBody
from .tracing import NullTracer, step


DEFAULTS = dict(relevance_gate=True, synthesizer="rules", nli_threshold=0.8, max_revisions=2)


class TrustService:
    def __init__(self, settings: Settings, db: AppDb, tracer=None):
        self.settings, self.db, self.tracer = settings, db, tracer or NullTracer()
        self.audit = AuditLog(settings.config_audit_path)
        if not self.db.one("SELECT version FROM trust_config LIMIT 1"):
            self._create(1, self._defaults(), "Defaults from the engine and its calibration", "system")

    def _defaults(self) -> dict:
        cfg = self.settings.engine
        rd = cfg.reports_dir

        def read(name):
            p = rd / name
            return json.loads(p.read_text(encoding="utf-8")) if p.exists() else {}
        cal, ccal = read("answering_calibration.json"), read("critic_calibration.json")
        return dict(policy="authority_gate", authority=dict(cfg.authority_map) | {"NOTICE": cfg.authority_map.get("NOTICE", 2)},
                    link_types=list(LINK_TYPES), min_score=cal.get("threshold_used"),
                    insufficient_threshold=(ccal.get("insufficient") or {}).get("threshold_used"), critic_enabled=True, relevance_gate=True,
                    synthesizer="gemma" if (os.environ.get("GEMINI_API_KEY") or os.environ.get("GOOGLE_API_KEY")) else "rules", nli_threshold=0.8, max_revisions=2)

    def _create(self, version: int, config: dict, note: str, by: str, changes: list | None = None) -> dict:
        entry = self.audit.append(dict(kind="trust_config", version=version, by=by, note=note, changes=changes or ["initial"], config=config))
        self.db.run("INSERT INTO trust_config(version, config_json, note, created_by, created_at, audit_hash) VALUES (?,?,?,?,?,?)",
                    (version, json.dumps(config), note, by, now(), entry["hash"]))
        return self.get(version)

    def get(self, version: int | None = None) -> dict:
        row = (self.db.one("SELECT * FROM trust_config WHERE version=?", (version,)) if version
               else self.db.one("SELECT * FROM trust_config ORDER BY version DESC LIMIT 1"))
        cfg_json = json.loads(row["config_json"])
        cfg_json["authority"] = dict(self.settings.engine.authority_map) | cfg_json.get("authority", {})    # versions saved before a document type existed
        return dict(version=row["version"], config=cfg_json, note=row["note"], created_by=row["created_by"],
                    created_at=row["created_at"], audit_hash=row["audit_hash"])

    def history(self) -> list:
        rows = self.db.all("SELECT version FROM trust_config ORDER BY version DESC")
        out = [self.get(r["version"]) for r in rows]
        for i, item in enumerate(out):
            prev = out[i + 1]["config"] if i + 1 < len(out) else None
            item["changes"] = describe_changes(prev, item["config"]) if prev else ["initial version"]
        return out

    def update(self, body: TrustConfigBody, note: str, by: str) -> dict:
        new = body.model_dump()
        cur = self.get()
        changes = describe_changes(cur["config"], new)
        if not changes:
            return dict(**cur, unchanged=True)
        out = self._create(cur["version"] + 1, new, note, by, changes)
        self.tracer.record("config", f"config-v{out['version']}", f"Trust rules changed to version {out['version']}", [
            step("request", "Change requested", dict(by=by, note=note)),
            step("validate", "Checked the new values", dict(policy=new["policy"], authority=new["authority"], link_types=new["link_types"])),
            step("diff", "Compared with the current version", dict(changes=changes, previous_version=cur["version"])),
            step("audit", "Written to the audit chain", dict(audit_hash=out["audit_hash"][:16], version=out["version"])),
            step("apply", "Engine reloads the Resolver and Critic", dict(takes_effect="next question"))])
        return dict(**out, unchanged=False)


def describe_changes(old: dict | None, new: dict) -> list:
    if old is None:
        return ["initial version"]
    out = []
    if old.get("policy") != new.get("policy"):
        out.append(f"policy: {old.get('policy')} -> {new.get('policy')}")
    for t in sorted(set(old.get("authority", {})) | set(new.get("authority", {}))):
        a, b = old.get("authority", {}).get(t), new.get("authority", {}).get(t)
        if a != b:
            out.append(f"authority of {t}: {a} -> {b}")
    if sorted(old.get("link_types", [])) != sorted(new.get("link_types", [])):
        out.append(f"link types: {', '.join(old.get('link_types', []))} -> {', '.join(new.get('link_types', []))}")
    for k in ("min_score", "insufficient_threshold", "critic_enabled", "relevance_gate", "synthesizer", "nli_threshold", "max_revisions"):
        if old.get(k, DEFAULTS.get(k)) != new.get(k):
            out.append(f"{k}: {old.get(k)} -> {new.get(k)}")
    return out
