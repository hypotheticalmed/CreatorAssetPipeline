"""v4: Resolve feedback import (EDL first). Learns from what you actually kept on the timeline.

Matches EDL clip names to shot stems (extension ignored, case-insensitive), then writes
feedback.json and fills 'used' + 'screen_time_sec' in each asset's .score.json.
A generated asset with no matching event is marked used=false.
Export tip: Resolve > File > Export > Timeline > EDL, with all video tracks."""
from __future__ import annotations

import json
import re
from pathlib import Path

from .filenames import output_path, sidecar_path
from .parser import scan_folder
from .sidecar import ensure_score_template, read_json, write_json
from .timecode import tc_to_frames

EVENT_RE = re.compile(r"^\s*(\d+)\s+(\S+)\s+(\S+)\s+(\S+)\s+((?:\d{2}[:;]){3}\d{2})\s+((?:\d{2}[:;]){3}\d{2})\s+((?:\d{2}[:;]){3}\d{2})\s+((?:\d{2}[:;]){3}\d{2})")
CLIP_RE = re.compile(r"^\*\s*(?:FROM|TO)?\s*CLIP NAME:\s*(.+)$", re.I)
SRC_RE = re.compile(r"^\*\s*SOURCE FILE:\s*(.+)$", re.I)


def parse_edl(text: str, fps: int) -> list[dict]:
    events, cur = [], None
    for line in text.replace("\r\n", "\n").split("\n"):
        m = EVENT_RE.match(line)
        if m:
            cur = {"event": int(m.group(1)), "track": m.group(3),
                   "rec_in": m.group(7), "rec_out": m.group(8), "names": []}
            cur["rec_in_frames"] = tc_to_frames(cur["rec_in"], fps)
            cur["frames"] = tc_to_frames(cur["rec_out"], fps) - cur["rec_in_frames"]
            events.append(cur)
            continue
        if cur is not None:
            c = CLIP_RE.match(line.strip()) or SRC_RE.match(line.strip())
            if c:
                cur["names"].append(c.group(1).strip())
    return events


def match_stem(names: list[str], stems: list[str]) -> str | None:
    for raw in names:
        base = Path(raw.replace("\\", "/")).name
        base = re.sub(r"\.[A-Za-z0-9]{2,4}$", "", base).lower()
        for st in stems:
            if base == st.lower():
                return st
    return None


def import_edl(folder: str, edl_path: str, fps: int, log=print, out_dir=None) -> dict:
    fp = Path(folder)
    shots = scan_folder(fp)
    stems = [s["stem"] for s in shots]
    events = parse_edl(Path(edl_path).read_text(encoding="utf-8", errors="replace"), fps)
    t0 = min((e["rec_in_frames"] for e in events), default=0)
    used: dict[str, dict] = {}
    for e in events:
        st = match_stem(e["names"], stems)
        if st:
            d = used.setdefault(st, {"screen_time_sec": 0.0, "events": 0, "first_placement_sec": None})
            d["screen_time_sec"] = round(d["screen_time_sec"] + e["frames"] / fps, 2)
            d["events"] += 1
            place = (e["rec_in_frames"] - t0) / fps
            d["first_placement_sec"] = place if d["first_placement_sec"] is None else min(d["first_placement_sec"], place)

    report = {"events_in_edl": len(events), "used": [], "not_used": [], "no_asset": []}
    for s in shots:
        asset = next((output_path(s["source_path"], x, out_dir) for x in ("png", "svg") if output_path(s["source_path"], x, out_dir).exists()), None)
        if not asset:
            report["no_asset"].append(s["stem"])
            continue
        score_p = ensure_score_template(s["source_path"], out_dir)
        score = read_json(score_p)
        if s["stem"] in used:
            score.update({"used": True, "screen_time_sec": used[s["stem"]]["screen_time_sec"]})
            report["used"].append({"shot": s["stem"], **used[s["stem"]]})
        else:
            score.update({"used": False, "screen_time_sec": 0})
            report["not_used"].append(s["stem"])
        write_json(score_p, score)
    total = len(report["used"]) + len(report["not_used"])
    report["utilization_pct"] = round(100 * len(report["used"]) / total, 1) if total else None
    write_json((Path(out_dir) if out_dir else fp) / "feedback.json", report)
    log(f"EDL events: {len(events)} | used: {len(report['used'])} | unused: {len(report['not_used'])}")
    return report
