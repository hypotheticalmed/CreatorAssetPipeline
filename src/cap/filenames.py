"""Filename preservation. Output = input stem + new extension. Nothing else ever changes.

out_dir=None  -> files go BESIDE the shot file (default, best for Resolve).
out_dir=<dir> -> same file names, written into that folder instead."""
from __future__ import annotations

from pathlib import Path


def _dir(p: Path, out_dir) -> Path:
    return Path(out_dir) if out_dir else p.parent


def output_path(shot_path: str | Path, ext: str, out_dir: str | Path | None = None) -> Path:
    p = Path(shot_path)
    return _dir(p, out_dir) / (p.stem + "." + ext.lstrip("."))


def sidecar_path(shot_path: str | Path, kind: str, out_dir: str | Path | None = None) -> Path:
    """kind: 'meta' -> X.meta.json, 'score' -> X.score.json"""
    p = Path(shot_path)
    return _dir(p, out_dir) / f"{p.stem}.{kind}.json"
