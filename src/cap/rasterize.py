"""Rasterize ONLY the shots you pick: a paid image per selected shot, drawn from the shot's own text file (prompt + context),
NEVER from the SVG. Saved as <stem>-rasterized.png beside the SVG, and copied to resolve_media/ under the same name.

Why: most placeholder cards are not worth paying for. You tick the few that are, and only those are sent to the image provider.
Result: <stem>-rasterized.png (1920x1080, 16:9). The SVG and the PNG made from it (resolve_media/<stem>.png) are kept untouched, so you
have both versions. The next Resolve export prefers the -rasterized picture.
"""
from __future__ import annotations

import io
import json
import time
from datetime import datetime, timezone
from pathlib import Path

from . import brand_context as bc
from . import generators as gen
from . import pricing
from .gemini_client import GeminiError
from .parser import scan_folder

TARGET = (1920, 1080)
SUFFIX = "-rasterized"


def fit_16x9(data: bytes, size=TARGET) -> bytes:
    """Centre-crop to 16:9 (OpenAI returns 3:2) then resize to 1920x1080 PNG."""
    from PIL import Image
    img = Image.open(io.BytesIO(data))
    img.load()
    img = img.convert("RGB")
    w, h = img.size
    want = size[0] / size[1]
    if abs(w / h - want) > 0.01:
        if w / h > want:
            nw = int(round(h * want)); x = (w - nw) // 2
            img = img.crop((x, 0, x + nw, h))
        else:
            nh = int(round(w / want)); y = (h - nh) // 2
            img = img.crop((0, y, w, y + nh))
    if img.size != size:
        img = img.resize(size, Image.LANCZOS)
    buf = io.BytesIO()
    img.save(buf, "PNG")
    return buf.getvalue()


def read_selection(path: str | Path) -> list[str]:
    p = Path(path)
    if not p.exists():
        return []
    out = []
    for ln in p.read_text(encoding="utf-8-sig").splitlines():
        ln = ln.strip()
        if ln and not ln.startswith("#"):
            out.append(Path(ln).stem if ln.lower().endswith((".svg", ".png", ".txt")) else ln)
    return list(dict.fromkeys(out))


def _merge_meta(meta_path: Path, info: dict) -> None:
    try:
        cur = json.loads(meta_path.read_text(encoding="utf-8")) if meta_path.exists() else {}
    except (ValueError, OSError):
        cur = {}
    cur["raster"] = info
    meta_path.write_text(json.dumps(cur, indent=2), encoding="utf-8")


def run(folder: str, cfg: dict, style: dict, *, stems: list[str], out_dir: str | None = None, client=None,
        dry_run: bool = False, log=print, brand=None, series=None) -> dict:
    folder_p = Path(folder)
    out_p = Path(out_dir) if out_dir else folder_p
    shots = {s["stem"]: s for s in scan_folder(folder_p)}
    est = pricing.estimate_images(cfg, 0)
    results, fatal = [], ""
    todo = []
    for st in stems:
        key = st if st in shots else next((k for k in shots if k.split("_")[0] == st), None)
        if key is None:
            results.append({"shot": st, "status": "not_found", "error": "no shot file with that name in the folder"})
        elif not shots[key]["prompt"].strip():
            results.append({"shot": key, "status": "skipped_empty_prompt", "error": "the shot has no prompt to draw from"})
        else:
            todo.append(shots[key])
    est = pricing.estimate_images(cfg, len(todo))
    if dry_run:
        for s in todo:
            results.append({"shot": s["stem"], "status": "would_rasterize"})
        return {"dry_run": True, "results": results, "estimate": est, "counts": _counts(results)}

    if not todo:
        return {"dry_run": False, "results": results, "estimate": est, "counts": _counts(results), "abort_reason": ""}
    intent = bc.brand_enabled(style, enabled=brand)
    style_eff = bc.fresh_style(style, intent)
    from .providers import get_client
    client = client or get_client(cfg)
    out_p.mkdir(parents=True, exist_ok=True)
    pace = 0.0 if getattr(client, "no_wait", False) else float(cfg.get("image_seconds_between_requests",
                                                                   1.0 if str(cfg.get("image_provider")) == "openai" else cfg.get("seconds_between_requests", 7)))
    last = 0.0
    spent = 0.0
    limited = 0                                   # rate-limit failures in a row
    per_image = est["per_image_usd"]
    for i, shot in enumerate(todo, 1):
        stem = shot["stem"]
        rec = {"shot": stem, "status": "", "error": "", "seconds": 0.0}
        if fatal:
            rec["status"] = "skipped_after_stop"
            results.append(rec)
            continue
        wait = pace - (time.time() - last)
        if wait > 0 and last:
            time.sleep(wait)
        t0 = time.time()
        log(f"[{i}/{len(todo)}] rasterizing {stem}")
        try:
            ctx = bc.build_brand_context(shot["visual_type"], series, style=style, enabled=brand)
            prompt = gen.build_image_prompt(shot, style_eff)
            sent = (ctx["text"] + "\n\n" + prompt) if ctx["text"] else prompt
            data, usage = client.generate_image(sent)
            png = fit_16x9(data)
            name = f"{stem}{SUFFIX}.png"
            (out_p / name).write_bytes(png)
            (out_p / "resolve_media").mkdir(parents=True, exist_ok=True)
            (out_p / "resolve_media" / name).write_bytes(png)
            log(f"    saved {name} ({len(png) // 1024} KB) in the asset folder and in resolve_media")
            _merge_meta(out_p / f"{stem}{SUFFIX}.meta.json", {
                "provider": cfg.get("image_provider", "gemini"), "model": usage.get("model", ""),
                "quality": usage.get("quality", ""), "estimated_usd": per_image,
                "at": datetime.now(timezone.utc).isoformat(timespec="seconds"), "source_svg_kept": (out_p / f"{stem}.svg").exists()})
            rec["status"] = "rasterized"
            limited = 0
            rec["file"] = name
            rec["model"] = usage.get("model", "")
            spent += per_image
        except GeminiError as e:
            rec["status"], rec["error"] = "failed", f"{e.kind}: {e}"
            limited = limited + 1 if e.kind in ("rate_limit", "overloaded") else 0
            if limited >= 2 and not e.fatal and not fatal:
                provider = str(cfg.get("image_provider", "gemini"))
                fatal = (f"the {provider} image model refused {limited} shots in a row (rate limit). Nothing was saved or charged. "
                         "Free Google keys often have little or no image quota: turn on billing for the key, wait for the limit to reset, "
                         "or switch the image provider to OpenAI (Settings). Your SVGs are untouched.")
                log(f"STOPPED: {fatal}")
            elif e.fatal and not fatal:
                fatal = f"{e.kind}: {e}"
                log(f"STOPPED: {fatal}")
        except (OSError, ValueError) as e:
            rec["status"], rec["error"] = "failed", str(e)[:300]
        rec["seconds"] = round(time.time() - t0, 1)
        last = time.time()
        results.append(rec)
    return {"dry_run": False, "results": results, "estimate": est, "counts": _counts(results),
            "estimated_spent_usd": round(spent, 2), "abort_reason": fatal}


def _counts(results: list[dict]) -> dict:
    c: dict[str, int] = {}
    for r in results:
        c[r["status"]] = c.get(r["status"], 0) + 1
    return c
