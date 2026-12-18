"""Loading the fake practice dataset."""
from __future__ import annotations

import json
from pathlib import Path


def repo_root() -> Path:
    """Repository root, resolved from this file's location (not the CWD)."""
    return Path(__file__).resolve().parent.parent


def load_practice(path: str | Path | None = None) -> dict:
    """Load practice.json (default: <repo>/data/practice.json)."""
    p = Path(path) if path is not None else repo_root() / "data" / "practice.json"
    with open(p, "r", encoding="utf-8") as f:
        return json.load(f)
