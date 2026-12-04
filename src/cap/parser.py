"""Shot file parser. No AI, no network. Pure text in, dict out.

Accepts both layouts seen in the wild:

  A) Spec layout        "Shot Name: ...", "Visual Type: ...", "AI Prompt: ..."
  B) ChatGPT layout     first line is the shot name, then "Time: 00:00:00 - 00:00:02",
                        "Visual type: ...", "Why: ...", "Script:", "Style:", "AI prompt:"

The FILENAME is the source of truth for the shot identity (stem). The text inside the
file can disagree with it; that only produces a warning.
"""
from __future__ import annotations

import re
from pathlib import Path

from .visual_types import normalize_visual_type

FIELD_ALIASES = {
    "shot name": "name", "name": "name", "time": "time",
    "visual type": "visual_type", "fallback": "fallback", "why": "why",
    "script": "script", "style": "style", "ai prompt": "prompt", "prompt": "prompt",
    "facts": "facts", "sources": "sources", "notes": "notes",
}
HEADER_RE = re.compile(
    r"^\s*(shot name|name|time|visual type|fallback|why|script|style|ai prompt|prompt|facts|sources|notes)\s*:\s*(.*)$",
    re.IGNORECASE,
)
STEM_RE = re.compile(r"^(?P<index>\d+)_(?P<tc>\d{2}-\d{2}-\d{2})_(?P<slug>.+)$")
TIME_RE = re.compile(r"(\d{1,2}:\d{2}:\d{2})\s*(?:-|–|—|to)\s*(\d{1,2}:\d{2}:\d{2})")


def tc_from_stem(tc: str) -> str:
    """'00-01-35' -> '00:01:35'"""
    return tc.replace("-", ":")


def parse_shot_text(text: str, stem: str = "") -> dict:
    text = text.lstrip("\ufeff").replace("\r\n", "\n").replace("\r", "\n")
    lines = text.split("\n")
    warnings: list[str] = []
    fields: dict[str, list[str]] = {}
    current: str | None = None
    first_line_name = ""

    for i, line in enumerate(lines):
        m = HEADER_RE.match(line)
        if m:
            current = FIELD_ALIASES[m.group(1).lower()]
            fields.setdefault(current, [])
            if m.group(2).strip():
                fields[current].append(m.group(2).strip())
        elif current is None:
            if line.strip() and not first_line_name:
                first_line_name = line.strip()
        else:
            fields[current].append(line.rstrip())

    def get(key: str) -> str:
        return "\n".join(fields.get(key, [])).strip()

    sm = STEM_RE.match(stem) if stem else None
    start_tc = end_tc = ""
    tm = TIME_RE.search(get("time"))
    if tm:
        start_tc, end_tc = tm.group(1), tm.group(2)
    if not start_tc and sm:
        start_tc = tc_from_stem(sm.group("tc"))

    declared_name = get("name") or first_line_name
    if stem and declared_name and declared_name != stem:
        warnings.append(f"name inside file ('{declared_name}') differs from filename; filename wins")
    if stem and not sm:
        warnings.append("filename does not match NNN_HH-MM-SS_slug.txt; sorting/timecode may be wrong")

    raw_type = get("visual_type")
    canonical, strategy = normalize_visual_type(raw_type)
    prompt = get("prompt")
    if not raw_type:
        warnings.append("missing Visual Type")
    if not prompt:
        warnings.append("missing AI Prompt")

    return {
        "name": stem or declared_name,
        "stem": stem or declared_name,
        "index": int(sm.group("index")) if sm else None,
        "start_tc": start_tc,
        "end_tc": end_tc,
        "visual_type_raw": raw_type,
        "visual_type": canonical,
        "strategy": strategy,
        "prompt": prompt,
        "script": get("script"),
        "style": get("style"),
        "why": get("why"),
        "fallback": get("fallback"),
        "facts": get("facts"),
        "sources": get("sources"),
        "notes": get("notes"),
        "warnings": warnings,
    }


def parse_shot_file(path: str | Path) -> dict:
    p = Path(path)
    data = parse_shot_text(p.read_text(encoding="utf-8-sig"), stem=p.stem)
    data["source_path"] = str(p)
    return data


def scan_folder(folder: str | Path) -> list[dict]:
    """All *.txt shot files in a folder, sorted by filename (= by shot index)."""
    shots = []
    for p in sorted(Path(folder).glob("*.txt")):
        if STEM_RE.match(p.stem):
            shots.append(parse_shot_file(p))
    return shots


def skipped_txt_files(folder: str | Path) -> list[str]:
    """.txt files in the folder that are NOT shot files (e.g. script.txt, summary.txt)."""
    return [p.name for p in sorted(Path(folder).glob("*.txt")) if not STEM_RE.match(p.stem)]
