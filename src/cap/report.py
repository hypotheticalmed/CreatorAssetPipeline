"""Real-world test report from cap_run_log.jsonl + sidecars: cost, speed, failures, duplicates, bad prompts."""
from __future__ import annotations

import json
from collections import Counter
from pathlib import Path

from .sidecar import read_json


def build_report(folder: str, cfg: dict, out_dir=None) -> str:
    fp = Path(out_dir) if out_dir else Path(folder)
    log = fp / "cap_run_log.jsonl"
    recs = [json.loads(l) for l in log.read_text(encoding="utf-8").splitlines() if l.strip()] if log.exists() else []
    gen = [r for r in recs if r["status"] == "generated"]
    fail = [r for r in recs if r["status"] == "failed"]
    dup = [r for r in recs if r["status"] == "skipped_duplicate_prompt"]
    linted = {}
    for r in recs:
        if r["lint"]:
            linted[r["shot"]] = r["lint"]
    imgs = sum(1 for r in gen if r["strategy"] == "image")
    secs = [r["seconds"] for r in gen]
    lines = [f"CAP test report for {fp}", "",
             f"Generated: {len(gen)} ({imgs} images, {len(gen) - imgs} SVG)  | Failed: {len(fail)}  | Duplicate-skipped: {len(dup)}",
             f"Estimated image spend: ${imgs * float(cfg.get('cost_per_image_usd', 0)):.2f} (SVG/text calls: $0 on free tier)",
             f"Speed: avg {sum(secs) / len(secs):.1f}s, max {max(secs):.1f}s per asset" if secs else "Speed: no generated assets logged",
             "", "Failures:"]
    kinds = Counter(r["error"].split(":")[0] for r in fail)
    lines += [f"  {k}: {n}" for k, n in kinds.items()] or ["  none"]
    lines += ["", "Duplicate prompts:"] + ([f"  {r['shot']}: {r['error']}" for r in dup] or ["  none"])
    lines += ["", "Prompt lint (fix these before spending more):"]
    lines += [f"  {s}: {'; '.join(v)}" for s, v in sorted(linted.items())] or ["  none"]
    rated = [(m.name, read_json(m.with_name(m.name.replace('.meta.', '.score.')))) for m in fp.glob("*.meta.json")]
    scores = [(n, s["rating"]) for n, s in rated if s.get("rating")]
    if scores:
        lines += ["", f"Ratings entered: {len(scores)}, average {sum(r for _, r in scores) / len(scores):.1f}"]
    return "\n".join(lines)
