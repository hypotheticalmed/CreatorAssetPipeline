"""Script -> shot list.  Takes a script (.txt .md .docx .pdf) and writes the same files you would otherwise write by hand:

    (shots and assets go in <folder>/CAP_Media; the files below go in <folder>/CAP_Processed)
    NNN_HH-MM-SS_slug.txt   one per segment (name, time, visual type, why, script, style, AI prompt)
    _style.txt              the one visual style line applied to every prompt
    master_shot_list.csv    timestamp, end, excerpt, visual type, needs sourced asset, file name, rationale, prompt
    script.txt              the script with all formatting removed, speaker tags + text only
    sources.txt             (only if the document ends with a References / Bibliography / Sources section) for fact-checking

Design rules (the original brief):
  * Wording and order are preserved EXACTLY. The model never types your script back: it only says which numbered
    lines belong together (line ranges). The excerpts are copied by code from your own text.
  * Timestamps come from word count at a speaking pace (default 150 wpm), calculated by code, not guessed by the model.
  * The model never invents facts: real logos, charts of real data, real people/places are flagged "needs sourced asset".
"""
from __future__ import annotations

import csv
import json
import re
import time
import zipfile
from pathlib import Path
from xml.etree import ElementTree as ET

from .layout import MEDIA, PROCESSED

DEFAULT_STYLE = "clean documentary style with natural lighting, steady handheld or tripod framing, and a warm, inviting tone"
DEFAULT_WPM = 150
SCRIPT_EXTS = {".txt", ".md", ".markdown", ".text", ".docx", ".pdf"}
CHUNK_UNITS = 40
LONG_LINE_WORDS = 45

VISUAL_TYPES = ["animated graphic", "on-screen text", "still image", "stock or AI-generated video", "infographic", "chart",
                "timeline", "title card", "lower third", "quote card", "website mockup", "social post", "news headline",
                "map", "diagram", "comparison", "callout", "icon"]

SYSTEM = """You are a B-roll planning assistant for video editors. You are given a script as numbered lines.
Group consecutive lines into segments of one to three lines, each covering ONE concept or message beat, in order.
For each segment pick the visual that communicates THAT line best (do not default to one format throughout) and write
a ready-to-paste AI image/video generation prompt.

Rules:
- Use every line exactly once, in order. Never reorder, skip or merge across the ranges you were given.
- Never write or rewrite the script's words. Refer to lines by number only.
- visual_type must be exactly one of: {types}.
- prompt: specific about subject, setting, camera movement or framing, lighting, mood, and a duration in seconds. Do NOT restate the overall style line; it is added separately.
- Do not invent facts. If a segment needs a real logo, a real person or place, a real website/app screenshot, a news clip or a chart of real data, put a short description of what to look for in needs_sourced_asset (otherwise an empty string) and keep the prompt generic.
- For abstract lines with no literal visual, use a metaphor or on-screen text instead of a weak literal image.
- slug: 2 to 5 lowercase words joined by hyphens, describing the segment (e.g. "core-question").
- rationale: one short plain sentence. No filler, no flattery.
Return ONLY a JSON array, no markdown fences. Each item: {{"start": int, "end": int, "visual_type": str, "rationale": str, "needs_sourced_asset": str, "slug": str, "prompt": str}}"""


class IngestError(RuntimeError):
    """A plain-language problem with the script file or the model's answer."""


# ---------------------------------------------------------------- reading ---
def read_script(path: str) -> str:
    p = Path(path)
    if not p.is_file():
        raise IngestError(f"Script file not found: {path}")
    ext = p.suffix.lower()
    if ext in {".txt", ".md", ".markdown", ".text"}:
        raw = p.read_bytes()
        for enc in ("utf-8-sig", "cp1252", "latin-1"):
            try:
                text = raw.decode(enc)
                break
            except UnicodeDecodeError:
                continue
        return clean_markdown(text) if ext in {".md", ".markdown"} else text
    if ext == ".docx":
        return _read_docx(p)
    if ext == ".pdf":
        return _read_pdf(p)
    if ext == ".doc":
        raise IngestError("Old .doc files cannot be read. In Word choose File > Save As > .docx (or .txt) and drop that instead.")
    raise IngestError(f"Cannot read '{ext}' files. Use .txt, .md, .docx or .pdf.")


def read_script_raw(path: str) -> str:
    """Like read_script but .md/.txt are read as written (no markdown stripping), so [CUE] lines survive."""
    p = Path(path)
    if p.suffix.lower() in {".txt", ".md", ".markdown", ".text"}:
        raw = p.read_bytes()
        for enc in ("utf-8-sig", "cp1252", "latin-1"):
            try:
                return raw.decode(enc)
            except UnicodeDecodeError:
                continue
    return read_script(path)


def _read_docx(p: Path) -> str:
    ns = "{http://schemas.openxmlformats.org/wordprocessingml/2006/main}"
    try:
        with zipfile.ZipFile(p) as z:
            root = ET.fromstring(z.read("word/document.xml"))
    except (zipfile.BadZipFile, KeyError, ET.ParseError) as exc:
        raise IngestError(f"That .docx could not be opened ({exc}). Try saving it again from Word.") from exc
    paras = []
    for para in root.iter(ns + "p"):
        out = []
        for node in para.iter():
            if node.tag == ns + "t":
                out.append(node.text or "")
            elif node.tag in (ns + "br", ns + "cr"):
                out.append("\n")
            elif node.tag == ns + "tab":
                out.append(" ")
        paras.append("".join(out))
    return "\n".join(paras)


def _auto_install(pkg: str) -> bool:
    """One-time automatic install of a small add-on (needs internet). Returns True if it can now be imported."""
    import importlib
    import subprocess
    import sys
    print(f"Installing the PDF reader ({pkg}), one time only...", flush=True)
    try:
        r = subprocess.run([sys.executable, "-m", "pip", "install", pkg], capture_output=True, text=True, timeout=240)
    except (OSError, subprocess.SubprocessError):
        return False
    importlib.invalidate_caches()
    return r.returncode == 0


def _read_pdf(p: Path) -> str:
    try:
        from pypdf import PdfReader
    except ImportError as exc:
        if not _auto_install("pypdf"):
            raise IngestError("Reading PDFs needs one small add-on and it could not be installed automatically. Run this once, then try again:  py -m pip install pypdf") from exc
        from pypdf import PdfReader
    try:
        reader = PdfReader(str(p))
        text = "\n".join((pg.extract_text() or "") for pg in reader.pages)
    except Exception as exc:  # pypdf raises many kinds
        raise IngestError(f"That PDF could not be read ({type(exc).__name__}). If it is a scan or picture, copy the text into a .txt first.") from exc
    if len(text.split()) < 3:
        raise IngestError("No text found in that PDF (it may be a scan). Copy the text into a .txt and drop that instead.")
    return text


_REF_HEAD = re.compile(r"^\s*(?:#{1,6}\s*)?\**\s*(references|reference list|bibliography|works cited|sources cited|sources|citations|endnotes|further reading)\s*\**\s*:?\s*$", re.I)


def split_references(text: str) -> tuple[str, str]:
    """(script body, bibliography). A References/Bibliography/Sources heading in the last 60% of the document starts the
    bibliography, so citations are not planned as shots and can be exported for fact-checking."""
    lines = text.replace("\r\n", "\n").split("\n")
    for i in range(len(lines) - 1, -1, -1):
        if _REF_HEAD.match(lines[i]) and i >= len(lines) * 0.4:
            refs = [l for l in lines[i + 1:] if l.strip()]
            body = "\n".join(lines[:i])
            if len(refs) >= 2 and len(body.split()) >= 5:
                return body, "\n".join(lines[i + 1:]).strip()
            break
    return text, ""


def write_sources(refs: str, script_name: str, out: Path) -> int:
    urls = list(dict.fromkeys(re.findall(r"https?://[^\s<>\"')\]]+", refs)))
    body = ["SOURCES / BIBLIOGRAPHY", f"Found at the end of: {script_name}",
            "Use this to fact-check the script. Nothing here has been verified by this tool.", "", "--- as written ---", refs.strip(), ""]
    if urls:
        body += ["--- links found ---"] + urls + [""]
    (out / "sources.txt").write_text("\n".join(body), encoding="utf-8")
    return len([l for l in refs.splitlines() if l.strip()])


def clean_markdown(text: str) -> str:
    t = re.sub(r"<!--.*?-->", "", text, flags=re.S)
    t = re.sub(r"```.*?```", "", t, flags=re.S)
    t = re.sub(r"^\s{0,3}#{1,6}\s*", "", t, flags=re.M)
    t = re.sub(r"^\s{0,3}>\s?", "", t, flags=re.M)
    t = re.sub(r"^\s*(?:[-*+]|\d+[.)])\s+", "", t, flags=re.M)
    t = re.sub(r"^\s*(?:-{3,}|\*{3,}|_{3,})\s*$", "", t, flags=re.M)
    t = re.sub(r"!\[[^\]]*\]\([^)]*\)", "", t)
    t = re.sub(r"\[([^\]]+)\]\((?:[^)]*)\)", r"\1", t)
    t = re.sub(r"(\*\*|__)(.+?)\1", r"\2", t)
    t = re.sub(r"(?<![\w*])[*_](?!\s)(.+?)(?<!\s)[*_](?![\w*])", r"\1", t)
    return t.replace("`", "")


# --------------------------------------------------------------- parsing ---
_SPEAKER_BRACKET = re.compile(r"^\s*[\[(]\s*([A-Za-z][\w .'&/-]{0,28}?)\s*[\])]\s*:?\s*(.*)$")
_SPEAKER_COLON = re.compile(r"^\s*([A-Z][A-Z0-9 .'&/-]{1,24}?)\s*:\s*(.*)$")
_SENT = re.compile(r"(?<=[.!?…])[\"'”’)\]]*\s+(?=[\"'“‘(\[]?[A-Z0-9])")


def split_units(text: str) -> list[dict]:
    """[{speaker, text, words}] in script order. A unit is one line, or one sentence of a very long line."""
    text = text.replace("\r\n", "\n").replace("\r", "\n").replace(" ", " ")
    units, speaker = [], ""
    for raw in text.split("\n"):
        line = raw.strip()
        if not line:
            continue
        m = _SPEAKER_BRACKET.match(line) or _SPEAKER_COLON.match(line)
        if m:
            speaker = m.group(1).strip().upper()
            line = m.group(2).strip()
            if not line:
                continue
        pieces = [line]
        if len(line.split()) > LONG_LINE_WORDS:
            pieces = [s.strip() for s in _SENT.split(line) if s.strip()]
            merged: list[str] = []
            for s in pieces:                       # glue tiny fragments onto their neighbour
                if merged and len(s.split()) < 4:
                    merged[-1] += " " + s
                else:
                    merged.append(s)
            pieces = merged
        for s in pieces:
            units.append({"speaker": speaker, "text": s, "words": len(s.split())})
    if not units:
        raise IngestError("The script has no text in it.")
    return units


def render_units(units: list[dict], prev_speaker: str = "") -> str:
    """Script text with speaker tags shown when the speaker changes."""
    out, last = [], prev_speaker
    for u in units:
        if u["speaker"] and u["speaker"] != last:
            out.append(f"[{u['speaker']}]")
            last = u["speaker"]
        out.append(u["text"])
    return "\n".join(out)


def timecode(sec: int, sep: str = ":") -> str:
    return sep.join(f"{v:02d}" for v in (sec // 3600, sec % 3600 // 60, sec % 60))


def slugify(s: str, fallback: str = "shot") -> str:
    s = re.sub(r"[^a-z0-9]+", "-", (s or "").lower()).strip("-")
    s = "-".join(s.split("-")[:6])[:48].strip("-")
    return s or fallback


# --------------------------------------------------------- model segmentation ---
def _json_array(text: str) -> list:
    t = re.sub(r"^```(?:json)?\s*|\s*```$", "", (text or "").strip(), flags=re.I)
    a, b = t.find("["), t.rfind("]")
    if a < 0 or b <= a:
        raise ValueError("no JSON list in the answer")
    data = json.loads(t[a:b + 1])
    if not isinstance(data, list):
        raise ValueError("answer is not a list")
    return data


def _normalise(items: list, lo: int, hi: int) -> list[dict]:
    """Keep ranges inside [lo, hi], in order, with no overlaps and NO gaps (every line is used once)."""
    segs = []
    for it in items:
        try:
            s, e = int(it["start"]), int(it["end"])
        except (KeyError, TypeError, ValueError):
            continue
        segs.append({"start": s, "end": max(s, e), "visual_type": str(it.get("visual_type", "")).strip(),
                     "rationale": str(it.get("rationale", "")).strip(), "slug": str(it.get("slug", "")).strip(),
                     "needs": str(it.get("needs_sourced_asset", "") or "").strip(), "prompt": str(it.get("prompt", "")).strip()})
    segs.sort(key=lambda x: x["start"])
    fixed, nxt = [], lo
    for sg in segs:
        sg["start"] = max(sg["start"], nxt)
        sg["end"] = min(sg["end"], hi)
        if sg["start"] > sg["end"]:
            continue
        if sg["start"] > nxt and fixed:           # gap: the previous segment takes the missing lines
            fixed[-1]["end"] = sg["start"] - 1
        elif sg["start"] > nxt:
            sg["start"] = nxt
        fixed.append(sg)
        nxt = sg["end"] + 1
    if not fixed:
        raise ValueError("no usable segments")
    if nxt <= hi:
        fixed[-1]["end"] = hi
    return fixed


def segment(units: list[dict], client, *, style: str, log=print, pause: float = 0.0, tries: int = 3) -> list[dict]:
    """Ask the model which lines go together. Returns segments with 0-based unit ranges (start..end inclusive)."""
    segments: list[dict] = []
    recent: list[str] = []
    total = len(units)
    for lo0 in range(0, total, CHUNK_UNITS):
        hi0 = min(lo0 + CHUNK_UNITS, total) - 1
        lo, hi = lo0 + 1, hi0 + 1
        lines, last = [], ""
        for i in range(lo0, hi0 + 1):
            u = units[i]
            tag = f" ({u['speaker']})" if u["speaker"] else ""
            lines.append(f"[{i + 1}]{tag} {u['text']}")
        prompt = ("TASK: SEGMENT SCRIPT\n"
                  f"Overall visual style (applied separately, do not repeat it): {style}\n"
                  + (f"Visual types already used just before these lines (vary them): {', '.join(recent[-4:])}\n" if recent else "")
                  + f"Use lines {lo} to {hi}, each exactly once.\n\nSCRIPT LINES:\n" + "\n".join(lines))
        chunk = None
        err = ""
        for attempt in range(tries):
            if pause and (segments or attempt):
                time.sleep(pause)
            ask = prompt if not err else prompt + f"\n\nYour previous answer was rejected ({err}). Return ONLY the JSON list."
            text, _usage, _ = client.generate_text(ask, system=SYSTEM.format(types=", ".join(VISUAL_TYPES)))
            try:
                chunk = _normalise(_json_array(text), lo, hi)
                break
            except (ValueError, json.JSONDecodeError) as exc:
                err = str(exc)[:120]
                log(f"  The AI's answer for lines {lo}-{hi} was not usable ({err}); asking again.")
        if chunk is None:
            raise IngestError(f"The AI did not return a usable plan for lines {lo}-{hi} after {tries} tries ({err}). "
                              "Wait a minute and run it again, or try a different model in Settings.")
        for sg in chunk:
            sg["start"] -= 1
            sg["end"] -= 1
            recent.append(sg["visual_type"])
        segments.extend(chunk)
        log(f"  Planned lines {lo}-{hi} of {total}: {len(chunk)} shots")
    return segments


# ----------------------------------------------------------------- writing ---
def build(script_path: str, out_dir: str | None, client, *, wpm: int = DEFAULT_WPM, style: str = "",
          force: bool = False, pause: float = 0.0, log=print) -> dict:
    src = Path(script_path)
    text = read_script(str(src))
    text, refs = split_references(text)
    units = split_units(text)
    style = (style or "").strip() or DEFAULT_STYLE
    root = Path(out_dir) if out_dir else src.with_name(src.stem + "_CAP")
    out, proc = root / MEDIA, root / PROCESSED          # shots + assets in CAP_Media; spreadsheets, notes and Resolve files in CAP_Processed
    existing = sorted(out.glob("[0-9][0-9][0-9]_*.txt")) if out.exists() else []
    if existing and not force:
        raise IngestError(f"'{out}' already has {len(existing)} shot files. Choose another folder, or tick 'Replace' to overwrite them.")
    try:
        out.mkdir(parents=True, exist_ok=True)
        proc.mkdir(parents=True, exist_ok=True)
        (out / ".write_test").write_text("ok")
        (out / ".write_test").unlink()
    except OSError as exc:
        raise IngestError(f"Cannot write to '{root}' ({exc}). Choose a different folder.") from exc

    words = sum(u["words"] for u in units)
    log(f"Script: {len(units)} lines, {words} words (~{timecode(round(words * 60 / max(wpm, 60)))} at {wpm} wpm). Planning shots with the AI...")
    segs = segment(units, client, style=style, log=log, pause=pause)

    rows, cursor = [], 0.0
    for n, sg in enumerate(segs, 1):
        us = units[sg["start"]:sg["end"] + 1]
        w = sum(u["words"] for u in us)
        dur = max(2, round(w * 60 / max(wpm, 60)))
        start = int(round(cursor))
        end = start + dur
        cursor += dur
        slug = slugify(sg["slug"], f"shot-{n}")
        stem = f"{n:03d}_{timecode(start, '-')}_{slug}"
        vt = sg["visual_type"] if sg["visual_type"].lower() in VISUAL_TYPES else (sg["visual_type"] or "stock or AI-generated video")
        excerpt_full = render_units(us, "")      # every shot names its speaker at the top, like the example files
        rows.append({"stem": stem, "start": start, "end": end, "vt": vt, "why": sg["rationale"], "needs": sg["needs"],
                     "prompt": sg["prompt"], "excerpt": excerpt_full, "script": excerpt_full})

    for r in rows:
        body = [r["stem"], f"Time: {timecode(r['start'])} - {timecode(r['end'])}", f"Visual type: {r['vt']}",
                f"Why: {r['why']}"]
        if r["needs"]:
            body.append(f"Notes: Needs sourced asset: {r['needs']}")
        body += ["", "Script:", r["script"], "", f"Style: {style}", "", "AI prompt:", r["prompt"], ""]
        (out / f"{r['stem']}.txt").write_text("\n".join(body), encoding="utf-8")

    (proc / "_style.txt").write_text(f"Style: {style}\n", encoding="utf-8")
    with (proc / "master_shot_list.csv").open("w", encoding="utf-8-sig", newline="") as f:
        w = csv.writer(f, quoting=csv.QUOTE_ALL)
        w.writerow(["Timestamp", "End", "Script excerpt", "Visual type", "Needs sourced asset", "File name", "Rationale", "Prompt"])
        for r in rows:
            w.writerow([timecode(r["start"]), timecode(r["end"]), r["excerpt"], r["vt"],
                        ("yes: " + r["needs"]) if r["needs"] else "no", r["stem"], r["why"], r["prompt"]])
    (proc / "script.txt").write_text(_simple_script(units), encoding="utf-8")
    ref_lines = write_sources(refs, src.name, proc) if refs else 0
    flagged = sum(1 for r in rows if r["needs"])
    log(f"Wrote {len(rows)} shot files to {out}, and _style.txt, master_shot_list.csv and script.txt to {proc}"
        + (f". Bibliography ({ref_lines} lines) saved to sources.txt for fact-checking, and kept out of the shots." if refs else ""))
    return {"folder": str(out), "root": str(root), "processed": str(proc), "shots": len(rows), "lines": len(units), "words": words, "wpm": wpm,
            "duration_seconds": rows[-1]["end"] if rows else 0, "needs_sourced": flagged, "sources_lines": ref_lines}


def _simple_script(units: list[dict]) -> str:
    """Speaker tag and text only, a blank line between speaker turns."""
    out, last = [], None
    for u in units:
        sp = u["speaker"]
        if sp != last:
            if out:
                out.append("")
            if sp:
                out.append(f"[{sp}]")
            last = sp
        out.append(u["text"])
    return "\n".join(out) + "\n"
