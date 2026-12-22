"""CLI: python -m truthguard.ingestion corpus/documents [--reset] [--no-embed] [--limit N]"""
from __future__ import annotations

import argparse
import json
from pathlib import Path

from ..config import Config
from .pipeline import ingest_paths


def main():
    ap = argparse.ArgumentParser(description="Ingest documents into the TruthGuard evidence store.")
    ap.add_argument("paths", nargs="+", help="files or folders (.pdf .docx .txt)")
    ap.add_argument("--data-dir", default=None, help="where the stores live (default: ./data)")
    ap.add_argument("--reset", action="store_true", help="delete existing stores first")
    ap.add_argument("--no-embed", action="store_true", help="skip vector indexing")
    ap.add_argument("--limit", type=int, default=None, help="only the first N files (by name)")
    a = ap.parse_args()
    cfg = Config()
    if a.data_dir:
        cfg.data_dir = Path(a.data_dir)
    summary = ingest_paths(a.paths, cfg, reset=a.reset, embed=not a.no_embed, limit=a.limit)
    print(json.dumps(summary, indent=1))


if __name__ == "__main__":
    main()
