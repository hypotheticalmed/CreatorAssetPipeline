"""Command line entry point:  py -m cap <command> ...   (run from the src folder, or use run_cap.py)"""
from __future__ import annotations

import argparse
import os
import platform
import sys
from pathlib import Path

from . import ENGINE, __version__
from .config import config_dir, load_approved_sources, load_config, load_style


def _client(cfg):
    if os.environ.get("CAP_OFFLINE_DEMO"):
        from .demo import DemoClient
        return DemoClient()
    from .providers import get_client
    return get_client(cfg)


def _is_cue_file(path: str) -> bool:
    from . import ingest, scriptcues
    try:
        return scriptcues.is_cue_script(ingest.read_script_raw(path))
    except Exception:
        return False


def _print_audio_plan(r: dict) -> None:
    d, f = r["dialog"], r["fx"]
    if d["files"]:
        print(f"Dialog: {d['files']} files ({d['kept']} kept from before), about {d['est_text']} (min:sec) of speech, {d['words']} words.")
    if f["files"]:
        print(f"Sound effects: {f['files']} files, about {f['est_text']} (min:sec) of sound.")
    print("These are estimates of audio length (not credits); nothing has been sent to ElevenLabs yet.")


def _brand_flag(v):
    return None if v is None else (v == "on")


def build_parser() -> argparse.ArgumentParser:
    ap = argparse.ArgumentParser(prog="cap", description="Creator Asset Pipeline (Python engine)")
    sub = ap.add_subparsers(dest="cmd", required=True)

    sub.add_parser("version", help="print engine type and version (how to tell which engine you have)")
    sub.add_parser("doctor", help="check Python, packages, key, config and folders; tells you what to fix")
    p = sub.add_parser("selftest", help="end-to-end test with NO key and NO network (uses the offline demo client)")
    p.add_argument("--keep", action="store_true", help="keep the test folder and print its path")
    p = sub.add_parser("check-key", help="1 tiny TEXT call to prove a key works (costs a fraction of a cent)")
    p.add_argument("--provider", choices=["gemini", "anthropic", "openai"], default=None, help="test this provider instead of the configured text provider")

    p = sub.add_parser("ingest", help="turn a script (.txt .md .docx .pdf) into shot files + _style.txt + master_shot_list.csv + script.txt")
    p.add_argument("script")
    p.add_argument("--out", default=None, help="folder for the shot files (default: <script name>_shots beside the script)")
    p.add_argument("--wpm", type=int, default=150, help="speaking pace used for timestamps (default 150)")
    p.add_argument("--style", default="", help="the one visual style line applied to every prompt")
    p.add_argument("--force", action="store_true", help="overwrite an output folder that already has shot files")

    p.add_argument("--dialog", action="store_true", help="also write one dialog text file per speaker turn (CAP_Media/dialog)")
    p.add_argument("--fx", action="store_true", help="also write sound-effect text files (CAP_Media/fx)")

    p = sub.add_parser("cues-preview", help="read a cue script and print its shots, cues and warnings (one JSON line: CAP_CUES). No AI.")
    p.add_argument("script")
    p.add_argument("--wpm", type=int, default=150)
    p = sub.add_parser("cues-import", help="turn a 3-column script (Timecode | Dialog | Cue cards) in .docx, .pdf or .txt into a cue script")
    p.add_argument("source")
    p.add_argument("--out", default=None, help="write the cue script here (default: print it)")
    p.add_argument("--speaker", default="HOST")

    p = sub.add_parser("audio-parse", help="write dialog / sound-effect text files from shot files that already exist")
    p.add_argument("folder", help="the CAP_Media folder (or its project folder)")
    p.add_argument("--dialog", action="store_true")
    p.add_argument("--fx", action="store_true")
    p.add_argument("--force", action="store_true", help="rewrite files that already exist")
    p.add_argument("--no-ai", action="store_true", help="plain text files: no delivery tags and no AI sound-effect search")
    p = sub.add_parser("audio", help="make the audio (mp3) from the dialog or sound-effect text files with ElevenLabs")
    p.add_argument("folder")
    p.add_argument("--kind", choices=["dialog", "fx"], default="dialog")
    p.add_argument("--only", default="", help="comma-separated stems to (re)make; default: every file that has no audio yet")
    p.add_argument("--dry-run", action="store_true", help="count files and estimate minutes of audio; no API calls")
    p = sub.add_parser("audio-list", help="list dialog or sound-effect files and whether audio exists (one JSON line)")
    p.add_argument("folder")
    p.add_argument("--kind", choices=["dialog", "fx"], default="dialog")
    sub.add_parser("voices", help="ask ElevenLabs which voices this key can use (one JSON line: CAP_VOICES)")

    sub.add_parser("credits", help="remaining ElevenLabs credits (one JSON line: CAP_CREDITS)")

    p = sub.add_parser("storyboard", help="write the printable storyboard sheet (CAP_Processed/storyboard.html)")
    p.add_argument("folder", help="the CAP_Media folder (or its project folder)")
    p.add_argument("--out", default=None, help="folder holding the pictures (default: beside the shot files)")

    p = sub.add_parser("estimate", help="what a run would do: counts, time, cost (no API calls, prints one JSON line)")
    p.add_argument("folder")
    p.add_argument("--out", default=None)
    p.add_argument("--series", default=None)

    sub.add_parser("price", help="what ONE raster image costs with the current image provider/model/quality (JSON, no API call)")

    p = sub.add_parser("rasterize", help="make paid raster images for ONLY the shots you name (saved beside the SVG as <stem>.png)")
    p.add_argument("folder")
    p.add_argument("--out", default=None, help="folder holding the SVGs (default: the shot folder)")
    p.add_argument("--only", default=None, help="comma-separated shot stems or numbers")
    p.add_argument("--only-file", default=None, help="text file with one shot stem per line (the dashboard writes raster_selection.txt)")
    p.add_argument("--dry-run", action="store_true", help="no API calls: print the image count and estimated price as JSON")
    p.add_argument("--series", default=None)
    p.add_argument("--brand", choices=["on", "off"], default=None)

    p = sub.add_parser("models", help="ask a provider which models your key can use; pick one")
    p.add_argument("--provider", choices=["gemini", "anthropic", "openai"], default=None, help="list another provider's models (default gemini)")
    p.add_argument("--json", action="store_true", help="machine-readable output (used by the app)")
    p.add_argument("--refresh", action="store_true", help="ignore the saved list and ask Google again")
    p.add_argument("--probe", action="store_true", help="test the top models with one tiny call each (shows which really work on your plan)")
    p.add_argument("--test", metavar="NAME", help="test one model by name")
    p.add_argument("--pick", metavar="NAME", help="save a model in config/config.json ('auto' = let the engine choose)")
    p.add_argument("--pick-image", metavar="NAME", help="save an image model (Nano Banana) in config/config.json ('auto' = let the engine choose)")

    p = sub.add_parser("import-csv", help="master_shot_list.csv -> per-shot .txt files")
    p.add_argument("csv"); p.add_argument("out"); p.add_argument("--overwrite", action="store_true")

    p = sub.add_parser("parse", help="parse only (no AI): print what the parser sees")
    p.add_argument("folder")

    p = sub.add_parser("scan", help="generate assets (beside the shot files, or into --out)")
    p.add_argument("folder")
    p.add_argument("--out", help="write assets + sidecars here instead of beside the shot files")
    p.add_argument("--dry-run", action="store_true", help="plan + cost estimate, no API calls")
    p.add_argument("--limit", type=int, help="max assets to generate this run")
    p.add_argument("--only", help="comma list of shot numbers, e.g. 002,005")
    p.add_argument("--force", action="store_true", help="regenerate even if output exists")
    p.add_argument("--brand", choices=["on", "off"], help="style context: on = use brand card, off = fresh (default: env / project_style.json)")
    p.add_argument("--series", help="brand series id, e.g. cannabliss (see config/brand/brand_card.json)")

    p = sub.add_parser("meta", help="Resolve metadata: timeline.csv, markers.csv, markers.edl, subtitle.srt")
    p.add_argument("folder"); p.add_argument("--keep-speaker", action="store_true")
    p.add_argument("--out", help="folder holding the generated assets (default: beside the shot files)")
    p.add_argument("--export-dir", help="write the files here (default: the shot folder)")
    p.add_argument("--media-dir", help="folder of PNGs Resolve can import (the dashboard fills it by converting SVGs)")
    p.add_argument("--stretch-audio", action="store_true", help="make each shot as long as its recorded dialog (picture follows voice)")
    p.add_argument("--captions-ai", action="store_true", help="one AI pass to keep only spoken words in subtitle.srt (falls back to rules if unavailable)")

    p = sub.add_parser("settings", help="write a Resolve MultiText .setting beside each text-style SVG (on-screen-text, lower-third, ...)")
    p.add_argument("folder", help="folder holding the generated SVGs")
    p.add_argument("--force", action="store_true", help="overwrite .setting files even if CAP wrote them earlier (hand-edited ones are never touched)")

    p = sub.add_parser("factcheck", help="(experimental) check Facts fields against approved sources")
    p.add_argument("folder"); p.add_argument("--offline", action="store_true", help="only audit declared Sources")

    p = sub.add_parser("feedback", help="import a Resolve EDL, mark assets used/unused")
    p.add_argument("folder"); p.add_argument("edl"); p.add_argument("--out", help="folder holding the generated assets")

    p = sub.add_parser("report", help="cost/speed/failure/duplicate/bad-prompt summary")
    p.add_argument("folder"); p.add_argument("--out", help="folder holding the run log and assets")
    return ap


def cmd_version():
    print(f"Creator Asset Pipeline engine: {ENGINE} v{__version__}")
    print(f"python {platform.python_version()} on {platform.system()} | config folder: {config_dir()}")


def cmd_doctor() -> int:
    ok = True

    def line(level, msg, fix=""):
        nonlocal ok
        if level == "FAIL":
            ok = False
        print(f"{level:<4} {msg}" + (f"\n     fix: {fix}" if fix else ""))

    line("PASS", f"engine: {ENGINE} v{__version__}")
    v = sys.version_info
    line("PASS" if v >= (3, 10) else "FAIL", f"python {platform.python_version()}", "" if v >= (3, 10) else "install Python 3.10 or newer from python.org")
    for mod, pip in (("PIL", "Pillow"), ("google.genai", "google-genai")):
        try:
            __import__(mod)
            line("PASS", f"package {pip} installed")
        except ImportError:
            line("FAIL", f"package {pip} missing", "py -m pip install -r requirements.txt")
    cd = config_dir()
    line("PASS" if cd.exists() else "FAIL", f"config folder: {cd}", "" if cd.exists() else "run from the project folder, or set CAP_WORKSPACE")
    for name in ("project_style.json", "approved_sources.json", "visual_types.json"):
        line("PASS" if (cd / name).exists() else "WARN", f"config/{name}", "" if (cd / name).exists() else "optional; defaults are built in" if name == "visual_types.json" else "copy it from the project zip")
    from .brand_context import load_card
    card, invalid = load_card()
    line("PASS" if card else "WARN", f"brand card: {'v' + str(card.get('version')) if card else ('invalid JSON' if invalid else 'not found (style context stays off)')}")
    cfg = load_config()
    line("PASS" if cfg["has_key"] else "WARN", "API key: " + ("found" if cfg["has_key"] else "not set (needed only to generate; set GEMINI_API_KEY or config/config.json)"),
         "" if cfg["has_key"] else "copy config/config.example.json to config/config.json and paste your key")
    from . import models as modeldb
    chosen = modeldb.cached_text_model()
    shown = cfg["text_model"] + (f" (last working: {chosen})" if cfg["text_model"] == "auto" and chosen else "")
    ishown = cfg["image_model"] + (f" (last working: {modeldb.cached_image_model()})" if cfg["image_model"] == "auto" and modeldb.cached_image_model() else "")
    line("PASS" if cfg.get("has_image_key") or not cfg["image_generation_enabled"] else "WARN",
         f"text provider: {cfg['provider']}   image provider: {cfg.get('image_provider')}   image key: {'found' if cfg.get('has_image_key') else 'not set'}")
    line("PASS", f"provider: {cfg['provider']}   models: text={shown}  image={ishown}  images={'ON' if cfg['image_generation_enabled'] else 'off (SVG only, free tier friendly)'}")
    line("PASS", "tip: `py run_cap.py models` lists what Google offers your key; `models --probe` tests them")
    print("\nAll required checks passed." if ok else "\nFix the FAIL lines above, then run doctor again.")
    return 0 if ok else 1


def cmd_models(a, cfg) -> int:
    import json as _json
    from . import models as modeldb
    out = {"ok": False, "text": [], "image": [], "current": cfg["text_model"], "current_image": cfg["image_model"],
           "last_working_image": modeldb.cached_image_model(), "last_working": modeldb.cached_text_model(),
           "source": "none", "error": "", "probe": []}
    if os.environ.get("CAP_OFFLINE_DEMO"):
        out.update(ok=True, source="demo", text=[{"name": "demo-model", "displayName": "Offline demo", "preview": False}])
    elif not cfg["has_key"]:
        out["error"] = "No API key yet. Add it in config/config.json or in the app, then try again."
    else:
        key = cfg["gemini_api_key"]
        found = modeldb.discover(key, refresh=a.refresh)
        out.update(text=found["text"], image=found["image"], source=found["source"], error=found["error"], ok=bool(found["text"]))
        names = [m["name"] for m in found["text"]]
        if a.test:
            out["probe"] = [modeldb.probe(key, a.test)]
        elif a.probe and names:
            for n in names[:4]:
                out["probe"].append(modeldb.probe(key, n))
        if a.pick_image:
            inames = [m["name"] for m in found["image"]]
            if a.pick_image != "auto" and inames and a.pick_image not in inames:
                out.update(ok=False, error=f"'{a.pick_image}' is not an image model in the list Google gave your key.")
            else:
                _pick(a.pick_image, "image_model")
                out["current_image"] = a.pick_image
        if a.pick:
            if a.pick != "auto" and names and a.pick not in names:
                out.update(ok=False, error=f"'{a.pick}' is not in the list Google gave your key.")
            else:
                _pick(a.pick)
                out["current"] = a.pick
    if a.json:
        print(_json.dumps(out))
        return 0 if out["ok"] else 1
    if out["error"]:
        print("Note:", out["error"])
    print(f"Source: {out['source']}   current setting: {out['current']}" + (f"   last working: {out['last_working']}" if out["last_working"] else ""))
    status = {p["model"]: p for p in out["probe"]}
    for i, m in enumerate(out["text"][:12]):
        pr = status.get(m["name"])
        mark = f"  [{pr['status']}]" if pr else ""
        print(f"{'*' if i == 0 else ' '} {m['name']:<36}{' (preview)' if m.get('preview') else ''}{mark}")
    for pr in out["probe"]:
        if pr["model"] not in [m["name"] for m in out["text"][:12]]:
            print(f"  {pr['model']:<36}  [{pr['status']}] {pr['detail']}")
    if out["text"]:
        print("\n* = what 'auto' tries first. Use --probe to see which really work on your plan, --pick NAME to choose one.")
    return 0 if out["ok"] else 1


def cmd_models_other(a, cfg) -> int:
    import json as _json
    from .providers import _build, has_key
    out = {"ok": False, "provider": a.provider, "text": [], "image": [], "error": ""}
    if not has_key(cfg, a.provider):
        out["error"] = f"No {a.provider} key yet. Add it in Settings."
    else:
        try:
            ids = _build(a.provider, cfg, "text").list_models()
            out["text"] = [{"name": i} for i in ids if not i.startswith(("gpt-image", "dall-e", "whisper", "tts", "text-embedding", "omni-moderation"))]
            out["image"] = [{"name": i} for i in ids if i.startswith("gpt-image")]
            out["ok"] = bool(ids)
        except Exception as exc:
            out["error"] = str(exc)[:300]
    if a.json:
        print(_json.dumps(out))
    else:
        print(out["error"] or "\n".join(m["name"] for m in out["text"] + out["image"]))
    return 0 if out["ok"] else 1


def _pick(name: str, field: str = "text_model") -> None:
    import json as _json
    cd = config_dir()
    cd.mkdir(parents=True, exist_ok=True)
    p = cd / "config.json"
    data = _json.loads(p.read_text(encoding="utf-8-sig")) if p.exists() else {}
    data[field] = name
    p.write_text(_json.dumps(data, indent=2), encoding="utf-8")
    print(f"Saved {field} = {name} in {p}")


def cmd_selftest(keep: bool) -> int:
    """Parse -> dry-run -> demo generate -> meta -> EDL feedback -> report, in a temp folder, offline."""
    import shutil
    import tempfile
    from pathlib import Path

    from .feedback import import_edl
    from .parser import scan_folder
    from .pipeline import run
    from .report import build_report
    from .resolve_meta import write_metadata

    here = Path(__file__).resolve().parents[2] / "sample_shots"
    if not here.exists():
        print("sample_shots folder not found next to the engine; run selftest from the project folder.")
        return 1
    tmp = Path(tempfile.mkdtemp(prefix="cap-selftest-"))
    shots, out, exports = tmp / "shots", tmp / "assets", tmp / "resolve_exports"
    shutil.copytree(here, shots)
    os.environ["CAP_OFFLINE_DEMO"] = "1"
    cfg, style = {**load_config(), "seconds_between_requests": 0, "image_generation_enabled": True, "has_key": True}, load_style()
    checks = []

    def check(name, cond, detail=""):
        checks.append(cond)
        print(f"{'PASS' if cond else 'FAIL'} {name}{'  ' + str(detail) if (detail and not cond) else ''}")

    n = len(scan_folder(shots))
    check("parse: shot files found", n >= 10, n)
    res = run(str(shots), cfg, style, out_dir=str(out), log=lambda *_: None, brand=True)
    c = res["counts"]
    check("generate: assets created in the output folder", c.get("generated", 0) >= 9 and len(list(out.glob("*.svg"))) >= 8, c)
    check("generate: filenames preserved", (out / "004_00-00-36_collaboration-steps.svg").exists())
    check("generate: sidecars written", (out / "004_00-00-36_collaboration-steps.meta.json").exists() and (out / "004_00-00-36_collaboration-steps.score.json").exists())
    check("brand context ON reaches the generator (brand green in SVG)", "#119B15" in (out / "004_00-00-36_collaboration-steps.svg").read_text(encoding="utf-8"))
    fresh = run(str(shots), cfg, style, out_dir=str(tmp / "fresh"), log=lambda *_: None, brand=False)
    f_svg = (tmp / "fresh" / "004_00-00-36_collaboration-steps.svg").read_text(encoding="utf-8")
    check("brand context OFF = fresh (no brand colour)", "#119B15" not in f_svg and fresh["counts"].get("generated", 0) >= 9)
    again = run(str(shots), cfg, style, out_dir=str(out), log=lambda *_: None, brand=True)
    check("re-run skips finished shots (no repeat cost)", again["counts"].get("generated", 0) == 0 and again["counts"].get("skipped_exists", 0) >= 9, again["counts"])
    meta = write_metadata(str(shots), style, out_dir=str(out), export_dir=str(exports))
    check("resolve: timeline.csv, markers.csv, markers.edl, subtitle.srt", all((exports / f).exists() for f in ("timeline.csv", "markers.csv", "markers.edl", "subtitle.srt")), meta)
    edl = tmp / "cut.edl"
    edl.write_text("TITLE: t\nFCM: NON-DROP FRAME\n\n001  AX  V  C  00:00:00:00 00:00:03:00 01:00:00:00 01:00:03:00\n"
                   "* FROM CLIP NAME: 001_00-00-00_opening-question.svg\n", encoding="utf-8")
    rep = import_edl(str(shots), str(edl), int(style.get("fps", 30)), log=lambda *_: None, out_dir=str(out))
    check("feedback: EDL marks used / unused", len(rep["used"]) == 1 and len(rep["not_used"]) >= 5, {k: len(v) if isinstance(v, list) else v for k, v in rep.items()})
    text = build_report(str(shots), cfg, out_dir=str(out))
    check("report: cost / speed / failures summary", "Generated:" in text)
    print(f"\nSELFTEST: {sum(checks)}/{len(checks)} passed" + (f"   (files kept in {tmp})" if keep else ""))
    if not keep:
        shutil.rmtree(tmp, ignore_errors=True)
    return 0 if all(checks) else 1


def main(argv=None) -> int:
    from .gemini_client import GeminiError
    from .providers import ProviderNotAvailable
    from .ingest import IngestError
    try:
        return _main(argv)
    except IngestError as exc:
        print(f"\n{exc}")
        return 2
    except ProviderNotAvailable as exc:
        print(f"\n{exc}")
        return 2
    except GeminiError as exc:
        print(f"\nAI provider error ({exc.kind}): {exc}")
        if exc.kind == "no_model":
            print("Fix: py run_cap.py models --probe   (shows what Google offers your key), or choose a model in the app under Settings.")
        if exc.kind == "overloaded":
            print("This is Google's side and temporary. Wait a minute and run the same command again; finished shots are skipped.")
        return 2


def _main(argv=None) -> int:
    a = build_parser().parse_args(argv)
    if a.cmd == "version":
        cmd_version(); return 0
    if a.cmd == "doctor":
        return cmd_doctor()
    if a.cmd == "selftest":
        return cmd_selftest(a.keep)
    cfg, style = load_config(), load_style()

    if a.cmd == "models":
        if a.provider and a.provider != "gemini":
            return cmd_models_other(a, cfg)
        return cmd_models(a, cfg)
    if a.cmd == "check-key":
        if a.provider:
            cfg = {**cfg, "provider": a.provider}
            if not cfg.get("has_key") and not os.environ.get("CAP_OFFLINE_DEMO"):
                from .providers import has_key as _hk
                if not _hk(cfg, a.provider):
                    print(f"No {a.provider} key found. Add it in Settings or set its environment variable.")
                    return 2
        text, usage, _ = _client(cfg).generate_text("Reply with the single word: ready")
        print(f"Key works. Model {usage.get('model', '?')} said: {text.strip()}")
    elif a.cmd == "import-csv":
        from .csv_import import import_master_csv
        if not os.path.exists(a.csv):
            print(f"CSV not found: {a.csv}\nThis step is OPTIONAL: it only converts a master shot-list spreadsheet into shot files. "
                  "If you do not have one, put your own shot files (like 001_00-00-00_intro.txt) in a folder and skip to 'parse'.")
            return 1
        names = import_master_csv(a.csv, a.out, a.overwrite)
        print(f"Wrote {len(names)} shot files to {a.out}")
    elif a.cmd == "parse":
        from .parser import scan_folder, skipped_txt_files
        for s in scan_folder(a.folder):
            print(f"{s['stem']:<46} {s['visual_type']:<18} strat={s['strategy']:<5} {s['start_tc']}-{s['end_tc']} "
                  f"prompt={len(s['prompt'].split())}w {('WARN: ' + '; '.join(s['warnings'])) if s['warnings'] else ''}")
        for n in skipped_txt_files(a.folder):
            print(f"(ignored non-shot file: {n})")
    elif a.cmd == "scan":
        from .pipeline import run
        only = a.only.split(",") if a.only else None
        series = a.series if a.series else None
        import time as _time
        t0 = _time.time()
        res = run(a.folder, cfg, style, dry_run=a.dry_run, limit=a.limit, only=only, force=a.force,
                  out_dir=a.out, brand=_brand_flag(a.brand), series=series,
                  client=_client(cfg) if (not a.dry_run and os.environ.get("CAP_OFFLINE_DEMO")) else None)
        print("\nSummary:", res["counts"], f"| est. image cost ${res['est_cost_usd']}")
        if not a.dry_run:
            import json as _json
            from .pipeline import summarize
            print("CAP_SUMMARY " + _json.dumps(summarize(res, _time.time() - t0, cfg)))
        if res["abort_reason"]:
            print("RUN STOPPED:", res["abort_reason"])
            return 2
    elif a.cmd == "price":
        import json as _json
        from . import pricing
        print(_json.dumps(pricing.estimate_images(cfg, 1)))
    elif a.cmd == "rasterize":
        import json as _json
        from . import rasterize as rz
        stems = [x.strip() for x in (a.only or "").split(",") if x.strip()] + (rz.read_selection(a.only_file) if a.only_file else [])
        stems = list(dict.fromkeys(stems))
        if not stems:
            print("Nothing selected. Pick shots in the dashboard (Rasterize checkboxes) or pass --only 004,007.")
            return 1
        demo = bool(os.environ.get("CAP_OFFLINE_DEMO"))
        if not a.dry_run and not demo:
            if str(cfg.get("image_provider", "gemini")).lower() == "anthropic":
                print("Claude cannot generate images. Set the image provider to OpenAI or Gemini.")
                return 2
            if not cfg.get("has_image_key"):
                print(f"No API key for the image provider ({cfg.get('image_provider')}). Add it in Settings.")
                return 2
        res = rz.run(a.folder, cfg, style, stems=stems, out_dir=a.out, dry_run=a.dry_run, brand=_brand_flag(a.brand),
                     series=a.series, client=_client(cfg) if (demo and not a.dry_run) else None)
        print("CAP_RASTER " + _json.dumps(res))
        if res.get("abort_reason"):
            print("RUN STOPPED:", res["abort_reason"])
            return 2
    elif a.cmd == "cues-preview":
        import json as _json
        from . import ingest, scriptcues
        print("CAP_CUES " + _json.dumps(scriptcues.preview(ingest.read_script_raw(a.script), wpm=a.wpm)))
    elif a.cmd == "cues-import":
        import json as _json
        from . import scriptcues
        res = scriptcues.import_table(a.source, speaker=a.speaker)
        if a.out:
            Path(a.out).write_text(res["text"], encoding="utf-8")
        else:
            print(res["text"])
        print("CAP_CUEIMPORT " + _json.dumps({k: v for k, v in res.items() if k != "text"} | {"out": a.out or ""}))
    elif a.cmd == "ingest" and _is_cue_file(a.script):
        import json as _json
        from . import ingest, scriptcues
        text = ingest.read_script_raw(a.script)
        root = a.out or str(Path(a.script).with_name(Path(a.script).stem + "_CAP"))
        info = scriptcues.compile_script(text, root, wpm=a.wpm, style=a.style, force=a.force)
        if a.dialog or a.fx:
            from . import dialog
            try:
                tc = _client(cfg)
            except Exception:
                tc = None                       # no key yet: plain text files without delivery tags
            from .gemini_client import GeminiError
            try:
                info["audio"] = dialog.parse_audio_text(info["folder"], cfg, dialog=a.dialog, fx=a.fx, series=(a.style or "general")[:80],
                                                        client=tc, force=False, tags=tc is not None, log=print)
            except GeminiError as e:
                print(f"No usable AI key ({e.kind}): writing plain dialog text without delivery tags. Your [FX] cues are already saved.")
                info["audio"] = dialog.parse_audio_text(info["folder"], cfg, dialog=a.dialog, fx=a.fx, series=(a.style or "general")[:80],
                                                        client=None, force=False, tags=False, log=print)
            _print_audio_plan(info["audio"])
        print("CAP_INGEST " + _json.dumps(info))
    elif a.cmd == "ingest":
        import json as _json
        from . import ingest
        pause = 0 if os.environ.get("CAP_OFFLINE_DEMO") else float(cfg.get("seconds_between_requests", 0))
        tc = _client(cfg)
        info = ingest.build(a.script, a.out, tc, wpm=a.wpm, style=a.style, force=a.force, pause=pause)
        if a.dialog or a.fx:
            from . import dialog
            info["audio"] = dialog.parse_audio_text(info["folder"], cfg, dialog=a.dialog, fx=a.fx, series=(a.style or "general")[:80],
                                                    client=tc, force=a.force, log=print)
            _print_audio_plan(info["audio"])
        print("CAP_INGEST " + _json.dumps(info))
    elif a.cmd == "audio-parse":
        import json as _json
        from . import dialog
        if not (a.dialog or a.fx):
            print("Tick at least one of --dialog / --fx.")
            return 2
        style = ""
        try:
            from .layout import processed_dir
            style = (processed_dir(a.folder) / "_style.txt").read_text(encoding="utf-8").replace("Style:", "", 1).strip()
        except OSError:
            pass
        res = dialog.parse_audio_text(a.folder, cfg, dialog=a.dialog, fx=a.fx, series=(style or "general")[:80],
                                      client=None if a.no_ai else _client(cfg), force=a.force, log=print)
        _print_audio_plan(res)
        print("CAP_AUDIOPARSE " + _json.dumps(res))
    elif a.cmd == "audio":
        import json as _json
        from . import dialog
        client = None
        if os.environ.get("CAP_OFFLINE_DEMO"):
            from .demo import DemoAudio
            client = DemoAudio()
        res = dialog.run_audio(a.folder, cfg, kind=a.kind, only=[x for x in a.only.split(",") if x] or None, dry_run=a.dry_run, client=client)
        print(f"{res['files']} {a.kind} file(s) to make, about {res['est_text']} (min:sec) of audio"
              + (f", {res['characters']} characters" if a.kind == "dialog" else "") + (" (estimate only, nothing sent)" if a.dry_run else ""))
        print("CAP_AUDIO " + _json.dumps(res))
        if res.get("abort_reason"):
            return 2
    elif a.cmd == "credits":
        import json as _json
        if os.environ.get("CAP_OFFLINE_DEMO"):
            from .demo import DemoAudio
            c = DemoAudio().subscription()
        else:
            from .providers.elevenlabs import ElevenLabsClient
            c = ElevenLabsClient(cfg).subscription()
        print("CAP_CREDITS " + _json.dumps(c))
    elif a.cmd == "storyboard":
        from .storyboard import build as _sb
        from .layout import media_dir as _md
        path = _sb(str(_md(a.folder)), out_dir=a.out, stretch=bool(cfg.get("stretch_to_audio")), fps=int(style.get("fps", 30)))
        print(f"Storyboard sheet written: {path}")
        print("CAP_STORYBOARD " + str(path))
    elif a.cmd == "audio-list":
        import json as _json
        from . import dialog
        print("CAP_AUDIOLIST " + _json.dumps(dialog.list_audio(a.folder, a.kind)))
    elif a.cmd == "voices":
        import json as _json
        if os.environ.get("CAP_OFFLINE_DEMO"):
            from .demo import DemoAudio
            v = DemoAudio().list_voices()
        else:
            from .providers.elevenlabs import ElevenLabsClient
            v = ElevenLabsClient(cfg).list_voices()
        print(f"Voices found: {v['counts']['default_community']} default/community, {v['counts']['library']} in your Voice Lab, {v['counts']['custom']} custom clones.")
        print("CAP_VOICES " + _json.dumps(v))
    elif a.cmd == "estimate":
        import json as _json
        from .pipeline import run, estimate
        res = run(a.folder, cfg, style, dry_run=True, out_dir=a.out, series=a.series or None, log=lambda *_: None)
        est = estimate(res, cfg)
        est["image_price_note"] = __import__("cap.pricing", fromlist=["x"]).per_image_usd(cfg)[1]
        print(_json.dumps(est))
    elif a.cmd == "settings":
        import json as _json
        from .settings_file import make_for_folder
        print("CAP_SETTINGS " + _json.dumps(make_for_folder(a.folder, cfg, force=a.force)))
    elif a.cmd == "meta":
        from .resolve_meta import write_metadata
        from .settings_file import make_for_folder
        make_for_folder(a.out or a.folder, cfg)
        cl = None
        if a.captions_ai:
            try:
                cl = _client(cfg)
            except Exception as exc:                       # no key etc: rule-based captions still work
                print(f"Caption AI check skipped ({exc}); using the rule-based cleanup.")
        pause = 0 if os.environ.get("CAP_OFFLINE_DEMO") else float(cfg.get("seconds_between_requests", 0))
        print(write_metadata(a.folder, style, a.keep_speaker, out_dir=a.out, export_dir=a.export_dir,
                             media_dir=a.media_dir, client=cl, pause=pause,
                             stretch=bool(a.stretch_audio or cfg.get("stretch_to_audio"))))
    elif a.cmd == "factcheck":
        from .factcheck import run_factcheck
        run_factcheck(a.folder, load_approved_sources(), None if a.offline else _client(cfg))
    elif a.cmd == "feedback":
        from .feedback import import_edl
        import_edl(a.folder, a.edl, int(style.get("fps", 30)), out_dir=a.out)
    elif a.cmd == "report":
        from .report import build_report
        print(build_report(a.folder, cfg, out_dir=a.out))
    return 0


if __name__ == "__main__":
    sys.exit(main())
