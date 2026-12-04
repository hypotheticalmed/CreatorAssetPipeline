"""Sidecar files. Every asset X.png gets X.meta.json (what made it) and X.score.json (what you thought)."""
from __future__ import annotations

import hashlib
import json
from datetime import datetime, timezone
from pathlib import Path

from .filenames import sidecar_path

SCHEMA_VERSION = 1


def prompt_hash(prompt: str) -> str:
    norm = " ".join(prompt.lower().split())
    return hashlib.sha256(norm.encode("utf-8")).hexdigest()[:16]


def write_json(path: Path, data: dict) -> None:
    path.write_text(json.dumps(data, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")


def write_meta(shot_path: str, meta: dict, out_dir=None) -> Path:
    meta = {"schema_version": SCHEMA_VERSION,
            "date": datetime.now(timezone.utc).isoformat(timespec="seconds"), **meta}
    p = sidecar_path(shot_path, "meta", out_dir)
    p.parent.mkdir(parents=True, exist_ok=True)
    write_json(p, meta)
    return p


def ensure_score_template(shot_path: str, out_dir=None) -> Path:
    """Defines the score format. Never overwrites a score you already filled in."""
    p = sidecar_path(shot_path, "score", out_dir)
    p.parent.mkdir(parents=True, exist_ok=True)
    if not p.exists():
        write_json(p, {"rating": None, "used": None, "screen_time_sec": None, "notes": ""})
    return p


def read_json(path: Path) -> dict:
    return json.loads(path.read_text(encoding="utf-8")) if path.exists() else {}
