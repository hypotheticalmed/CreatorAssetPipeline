"""Folder scan -> generate -> sidecars -> run log.

Cost controls built in: --dry-run, --limit, --only, skip-existing, duplicate-prompt skip,
prompt lint, stop-on-fatal (quota 0 / bad key stops the run after ONE failure)."""
from __future__ import annotations

import json
import os
import time
from datetime import datetime, timezone
from pathlib import Path

from . import generators as gen
from .filenames import output_path, sidecar_path
from . import brand_context as bc
from .gemini_client import GeminiError
from .providers import get_client
from . import pricing as _pricing
from .lint import lint_prompt
from .parser import scan_folder, skipped_txt_files
from .sidecar import ensure_score_template, prompt_hash, read_json, write_meta

LOG_NAME = "cap_run_log.jsonl"


def _existing_hashes(folder: Path) -> dict[str, str]:
    seen = {}
    for m in folder.glob("*.meta.json"):
        h = read_json(m).get("prompt_hash")
        if h:
            seen[h] = m.name.replace(".meta.json", "")
    return seen


PLACEHOLDER_TYPES = {"animated-background", "video", "stock-footage", "b-roll", "unknown"}


def run(folder: str, cfg: dict, style: dict, *, dry_run=False, limit=None, only=None,
        force=False, client=None, log=print, out_dir=None, brand=None, series=None) -> dict:
    # brand: True/False forces the style-context switch; None -> env CAP_BRAND_CONTEXT, then project_style.json, default on
    intent = bc.brand_enabled(style, enabled=brand)
    style_eff = bc.fresh_style(style, intent)
    if client is None and os.environ.get('CAP_OFFLINE_DEMO'):
        from .demo import DemoClient
        client = DemoClient()
        cfg = {**cfg, 'has_key': True}
    folder_p = Path(folder)
    out_p = Path(out_dir) if out_dir else folder_p
    if not dry_run:
        out_p.mkdir(parents=True, exist_ok=True)
    pre_abort = None
    if not dry_run:           # prove the output folder is writable BEFORE spending any API calls
        try:
            probe_file = out_p / ".cap_write_test"
            probe_file.write_text("ok", encoding="utf-8")
            probe_file.unlink()
        except OSError as e:
            pre_abort = (f"Cannot write files to the output folder '{out_p}' ({type(e).__name__}: {e}). Nothing was sent to Gemini. "
                         "Choose a different output folder (for example one on your C: drive), check the drive is connected and not read-only, "
                         "and that no security software blocks the app.")
    shots = scan_folder(folder_p)
    for name in skipped_txt_files(folder_p):
        log(f"  (ignored non-shot file: {name})")
    if only:
        wanted = {x.strip() for x in only}
        shots = [s for s in shots if s["stem"].split("_")[0] in wanted or s["stem"] in wanted]

    seen = _existing_hashes(out_p)
    results, api_calls, est_cost = [], 0, 0.0
    abort_reason = pre_abort
    fail_streak = 0
    log_path = out_p / LOG_NAME
    last_call = 0.0
    attempts = 0          # --limit counts tries, so failures cannot run past it
    busy_streak = 0
    same_fail, same_count = "", 0

    every = bool(cfg.get("generate_every_shot", True))
    images_off = False        # set when Google says images have no quota on this plan: later image shots become SVG placeholders
    pending = list(shots)
    while pending:
        shot = pending.pop(0)
        orig_shot = shot
        stem, strat = shot["stem"], shot["strategy"]
        orig_strat = strat
        # Placeholder rule: footage / photo / video shots get a flat SVG still of the final frame instead of being skipped
        placeholder = False
        if every and ((strat == "none" and shot["visual_type"] in PLACEHOLDER_TYPES)
                      or (strat == "image" and (not cfg.get("image_generation_enabled") or images_off))):
            strat, placeholder = "svg", True
        shot = {**shot, "strategy": strat, "placeholder": placeholder}
        if every and not shot["prompt"].strip():
            shot["prompt"] = " ".join(x for x in (shot.get("why", ""), (shot.get("script") or "")[:300]) if x).strip()
        rec = {"shot": stem, "visual_type": shot["visual_type"], "strategy": strat, "placeholder": placeholder,
               "status": "", "seconds": 0.0, "error": "", "lint": []}
        rec["lint"] = lint_prompt(shot) + shot["warnings"]
        if placeholder:
            rec["lint"].append("placeholder frame (swap in real footage later)")

        if abort_reason:
            rec["status"] = "aborted"
        elif strat == "none":
            rec["status"] = "skipped_no_generation"
        elif strat == "image" and not cfg.get("image_generation_enabled"):
            rec["status"] = "skipped_image_disabled"
        elif not shot["prompt"]:
            rec["status"] = "skipped_empty_prompt"
        elif len(shot["prompt"].split()) < 6 and not force and not every:
            rec["status"] = "skipped_bad_prompt"
            rec["error"] = "prompt under 6 words; fix it or use --force"
        else:
            ext = "png" if strat == "image" else "svg"
            out = output_path(shot["source_path"], ext, out_dir)
            h = prompt_hash(shot["prompt"])
            if out.exists() and not force:
                rec["status"] = "skipped_exists"
            elif h in seen and seen[h] != stem:
                rec["status"] = "skipped_duplicate_prompt"
                rec["error"] = f"identical prompt already used by {seen[h]}"
            elif limit is not None and attempts >= limit:
                rec["status"] = "skipped_limit"
            elif dry_run:
                rec["status"] = "would_generate"
                if strat == "image":
                    est_cost += _pricing.per_image_usd(cfg)[0]
                attempts += 1
            else:
                attempts += 1
                try:
                    client = client or get_client(cfg)
                    wait = float(cfg.get("seconds_between_requests", 0)) - (time.time() - last_call)
                    if wait > 0 and api_calls and not getattr(client, 'no_wait', False):
                        time.sleep(wait)
                    t0 = time.time()
                    ctx = bc.build_brand_context(shot["visual_type"], series, style=style, enabled=brand)
                    if strat == "image":
                        final_prompt = gen.build_image_prompt(shot, style_eff)
                        sent = (ctx["text"] + "\n\n" + final_prompt) if ctx["text"] else final_prompt
                        data, usage = client.generate_image(sent)
                        out.write_bytes(gen.to_png(data, style_eff.get("target_resolution") if cfg.get("upscale_to_target") else None))
                        est_cost += _pricing.per_image_usd(cfg)[0]
                    else:
                        final_prompt = gen.build_svg_prompt(shot, style_eff)
                        system = gen.SVG_SYSTEM + ("\n\n" + ctx["text"] if ctx["text"] else "")
                        text, usage, _ = client.generate_text(final_prompt, system=system)
                        try:
                            svg = gen.extract_svg(text)
                        except gen.SvgInvalid as bad:
                            log(f"  {stem}: the drawing came back unusable ({bad}). Asking once more.")
                            text, usage, _ = client.generate_text(
                                final_prompt + "\n\nYour previous answer could not be used: " + str(bad)[:200]
                                + ". Return ONE complete, well-formed SVG only. Inside <text>, write & as &amp; and < as &lt;.", system=system)
                            try:
                                svg = gen.extract_svg(text)
                            except gen.SvgInvalid as bad2:
                                svg = gen.fallback_svg(stem, shot["prompt"])
                                rec["fallback"] = True
                                rec["lint"] = list(rec["lint"]) + [f"AI drawing unusable twice ({str(bad2)[:80]}); simple fallback card written"]
                        out.write_text(svg, encoding="utf-8")
                        if not placeholder and not rec.get("fallback"):
                            from .settings_file import eligible, write_mate
                            if eligible(shot["visual_type"], cfg):
                                try:
                                    if write_mate(out, cfg):
                                        rec["setting"] = True
                                except Exception as exc:      # a bad .setting must never fail the shot
                                    rec["lint"] = list(rec["lint"]) + [f".setting not written ({type(exc).__name__})"]
                    model = (usage or {}).get("model") or (cfg["image_model"] if strat == "image" else cfg["text_model"])
                    last_call = time.time()
                    api_calls += 1
                    rec["seconds"] = round(time.time() - t0, 2)
                    write_meta(shot["source_path"], {
                        "stem": stem, "output_file": out.name, "generator": "gemini", "model": model,
                        "visual_type": shot["visual_type"], "visual_type_raw": shot["visual_type_raw"],
                        "strategy": strat, "placeholder": placeholder, "original_strategy": orig_strat, "source_prompt": shot["prompt"], "final_prompt": final_prompt,
                        "prompt_hash": h, "style": shot["style"], "seconds": rec["seconds"],
                        "usage": usage, "lint": rec["lint"],
                        "brand_context": bc.describe_for_sidecar(ctx)}, out_dir)
                    ensure_score_template(shot["source_path"], out_dir)
                    seen[h] = stem
                    rec["status"] = "generated"
                    rec["model"] = model
                    busy_streak = 0
                    fail_streak = 0
                    same_fail, same_count = "", 0
                except (GeminiError, ValueError, OSError) as exc:
                    if (isinstance(exc, GeminiError) and exc.kind == "quota_zero" and strat == "image"
                            and every and not images_off):
                        images_off = True
                        log(f"  Images have no quota on your plan (limit: 0), so image generation is switched off for this run. "
                            f"{stem} and any later photo shots become SVG placeholders instead.")
                        pending.insert(0, orig_shot)
                        continue
                    rec["status"] = "failed"
                    if isinstance(exc, OSError) and not abort_reason:
                        abort_reason = (f"Could not save the result to '{out_p}' ({type(exc).__name__}: {exc}). "
                                        "Stopped so no more Gemini calls are wasted. Choose a different output folder and run again.")
                    fail_streak += 1
                    if fail_streak >= 4 and not abort_reason:
                        abort_reason = "4 shots in a row failed, so the run was stopped to save time and quota. See the errors above; finished shots are kept."
                    rec["error"] = f"{getattr(exc, 'kind', type(exc).__name__)}: {exc}"
                    if isinstance(exc, GeminiError) and exc.fatal:
                        abort_reason = rec["error"]
                    kind = getattr(exc, "kind", "")
                    sig = f"{kind}:{str(exc)[:80]}"
                    same_count = same_count + 1 if sig == same_fail else 1
                    same_fail = sig
                    if same_count >= 3 and kind not in ("safety", "empty") and not abort_reason:
                        abort_reason = ("The same error happened 3 times in a row, so the run was stopped before it wasted more time: "
                                        + rec["error"][:200])
                    busy_streak = busy_streak + 1 if isinstance(exc, GeminiError) and exc.transient else 0
                    if busy_streak >= 3 and not abort_reason:
                        abort_reason = ("Gemini stayed busy for 3 shots in a row, so the run was stopped to save time. "
                                        "This is temporary and not a key problem: run the same command again later; finished shots are skipped.")
        results.append(rec)
        flag = f"  ! {'; '.join(rec['lint'])}" if rec["lint"] else ""
        log(f"{stem:<48} {strat:<5} {rec['status']}{(' - ' + rec['error']) if rec['error'] else ''}{flag}")

    if not dry_run and results:
        with log_path.open("a", encoding="utf-8") as f:
            ts = datetime.now(timezone.utc).isoformat(timespec="seconds")
            for r in results:
                f.write(json.dumps({"ts": ts, **r}, ensure_ascii=False) + "\n")
    counts: dict[str, int] = {}
    for r in results:
        counts[r["status"]] = counts.get(r["status"], 0) + 1
    return {"results": results, "counts": counts, "est_cost_usd": round(est_cost, 3),
            "abort_reason": abort_reason}


def summarize(res: dict, seconds: float = 0.0, cfg: dict | None = None) -> dict:
    """Small machine-readable run summary (printed as 'CAP_SUMMARY {...}' for the dashboard's summary card)."""
    rs = res["results"]
    gen = [r for r in rs if r["status"] == "generated"]
    models: dict[str, int] = {}
    for r in gen:
        models[r.get("model", "?")] = models.get(r.get("model", "?"), 0) + 1
    return {"counts": res["counts"], "total": len(rs), "generated": len(gen),
            "placeholders": sum(1 for r in gen if r.get("placeholder")),
            "images": sum(1 for r in gen if r["strategy"] == "image"),
            "failed": sum(1 for r in rs if r["status"] == "failed"),
            "fallback_cards": sum(1 for r in rs if r.get("fallback")),
            "aborted": sum(1 for r in rs if r["status"] == "aborted"),
            "skipped_exists": sum(1 for r in rs if r["status"] == "skipped_exists"),
            "models": models, "est_image_cost_usd": res["est_cost_usd"], "seconds": round(seconds, 1),
            "abort_reason": res["abort_reason"] or "",
            "failed_shots": [r["shot"] for r in rs if r["status"] in ("failed", "aborted")]}


def estimate(res: dict, cfg: dict) -> dict:
    """What a real run would do, from a dry run: no API calls, no cost."""
    rs = res["results"]
    todo = [r for r in rs if r["status"] == "would_generate"]
    pace = float(cfg.get("seconds_between_requests", 7)) + 6.0        # ~6 s for the model to answer
    return {"shots": len(rs), "would_generate": len(todo),
            "placeholders": sum(1 for r in todo if r.get("placeholder")),
            "images": sum(1 for r in todo if r["strategy"] == "image"),
            "already_done": sum(1 for r in rs if r["status"] == "skipped_exists"),
            "nothing_to_draw": sum(1 for r in rs if r["status"] == "skipped_no_generation"),
            "other_skipped": sum(1 for r in rs if r["status"].startswith("skipped") and r["status"] not in ("skipped_exists", "skipped_no_generation")),
            "est_seconds": int(len(todo) * pace), "est_image_cost_usd": res["est_cost_usd"]}
