"""Cue scripts: put the editing vision into the script itself (v1.0.78).

A cue script is a normal script plus whole-line cues in [SQUARE BRACKETS]. Nothing is sent to an AI to plan it: every cue
becomes exactly what it says, so the same script always gives the same shot list.

  [AT 00:01:10]            the next line starts here (hh:mm:ss or mm:ss). Without one, lines follow each other by word count.
  [PAUSE 2s]               silence
  [HOST]                   a speaker (any ALL-CAPS name); [VOICE name] is the same thing
  [PACE slow|normal|fast]  speaking speed for the timing estimate
  [CHAPTER name]  [SCENE name]
  [FX] text   [FX 3s] text      a sound effect at this moment (made with ElevenLabs sound generation)
  [AMBIENCE] text               a background bed (also made as a sound effect, max ~20 s)
  [MUSIC in, calm piano]  [MUSIC duck]  [MUSIC out]      music cues (markers only: CAP does not make music)
  [CARD] text   [CARD name] text   [REPEAT name]        a full-screen text card; give it a name to bring it back later
  [LOWER-THIRD] text  [CAPTION] text  [CALLOUT] text
  [BAR] A | B | C          a strip of words along the bottom edge;   [HIGHLIGHT] B   lights one (or "A & B")
  [TIP] Title | body | pinned note
  [COUNTDOWN 5-1]          the spoken numbers five..one in the lines that follow each get a numeral card
  [BROLL] idea   [TRANSITION] dissolve   [STYLE] visual style for the shots that follow
  [DISCLAIMER] text        a small reusable disclaimer card (bring it back with [REPEAT disclaimer])
  [NOTE] text  [TODO] text  [SOURCE] url              notes to yourself (never exported as pictures or audio)

Anything else on a line is spoken dialog. A cue starts a new shot at its own moment, so a card or sound lands where you wrote it.
"""
from __future__ import annotations

import csv
import json
import re
from pathlib import Path

from .layout import MEDIA, PROCESSED
from .timecode import hms_to_sec

KEYWORDS = {
    "AT", "PAUSE", "CHAPTER", "SCENE", "VOICE", "PACE", "FX", "MUSIC", "AMBIENCE", "CARD", "LOWER-THIRD", "BAR", "HIGHLIGHT", "TIP",
    "CAPTION", "CALLOUT", "BROLL", "TRANSITION", "STYLE", "REPEAT", "NOTE", "TODO", "SOURCE", "DISCLAIMER", "COUNTDOWN",
}
VISUAL = ("CARD", "LOWER-THIRD", "HIGHLIGHT", "TIP", "CAPTION", "CALLOUT", "COUNTDOWN-NUM", "DISCLAIMER", "REPEAT")
PRIORITY = ["CARD", "COUNTDOWN-NUM", "TIP", "DISCLAIMER", "REPEAT", "LOWER-THIRD", "CALLOUT", "HIGHLIGHT", "CAPTION"]
VTYPE = {"CARD": "on-screen text", "COUNTDOWN-NUM": "title card", "TIP": "callout", "DISCLAIMER": "lower third", "REPEAT": "on-screen text",
         "LOWER-THIRD": "lower third", "CALLOUT": "callout", "HIGHLIGHT": "on-screen text", "CAPTION": "on-screen text"}
PACE = {"slow": 0.8, "normal": 1.0, "fast": 1.25}
CUE_LINE = re.compile(r"^\[\s*([A-Za-z][A-Za-z-]*)(?:\s+([^\]]*?))?\s*\]\s*(.*)$")
NUMWORDS = {w: i for i, w in enumerate("zero one two three four five six seven eight nine ten eleven twelve thirteen fourteen fifteen "
                                       "sixteen seventeen eighteen nineteen twenty".split())}
GAP = 0.35            # seconds of air between spoken lines
LONG_SHOT = 24.0      # a run of plain dialog longer than this starts a new shot so the picture changes
_BEAT_TRIGGERS = {"FX", "AMBIENCE", "CHAPTER", "SCENE", "TRANSITION", "MUSIC", "BROLL"} | set(VISUAL)


class CueError(RuntimeError):
    pass


def is_cue_script(text: str) -> bool:
    """True when the script uses any cue (a whole-line [KEYWORD ...]). Plain scripts keep going through the AI planner."""
    for raw in (text or "").splitlines():
        m = CUE_LINE.match(raw.strip())
        if m and m.group(1).upper() in KEYWORDS and (m.group(2) or m.group(3)):
            return True
    return False


def _sec(arg: str) -> float:
    a = (arg or "").strip().lower().rstrip("s").strip()
    if ":" in a:
        parts = [int(p) for p in a.split(":")]
        if len(parts) == 2:
            parts = [0] + parts
        return float(parts[0] * 3600 + parts[1] * 60 + parts[2])
    return float(a)


def _tc(sec: float, sep: str = ":") -> str:
    s = int(sec)
    return sep.join(f"{v:02d}" for v in (s // 3600, s % 3600 // 60, s % 60))


def _est(text: str, wpm: float) -> float:
    from .dialog import est_seconds
    return est_seconds(text, int(max(60, wpm)))


def _slug(s: str, fallback: str) -> str:
    from .ingest import slugify
    return slugify(s, fallback)


def parse(text: str, *, wpm: int = 150, style: str = "") -> dict:
    """Cue script -> {beats, cues, warnings, end}. A beat is one future shot: a start time, its spoken lines and the cues that fire there."""
    text = (text or "").replace("\r\n", "\n").replace("\r", "\n").lstrip("\ufeff")
    # markdown niceties that do not belong to the script: fences and html comments
    text = re.sub(r"<!--.*?-->", "", text, flags=re.S)
    text = re.sub(r"```.*?```", "", text, flags=re.S)
    warnings: list[str] = []
    beats: list[dict] = []
    cues: list[dict] = []
    cursor, pace, speaker, cur_style = 0.0, 1.0, "", (style or "").strip()
    named: dict[str, dict] = {}
    bar: list[str] = []
    countdown: tuple[int, int] | None = None
    cur: dict | None = None

    def new_beat(t: float) -> dict:
        b = {"start": float(t), "lines": [], "cues": [], "style": cur_style, "run": 0.0}
        beats.append(b)
        return b

    def beat_for(t: float, boundary: bool) -> dict:
        """The beat a cue at time t belongs to. A boundary cue opens a fresh beat once the current one has spoken lines."""
        nonlocal cur
        if cur is None:
            cur = new_beat(t)
        elif boundary and (cur["lines"] or abs(cur["start"] - t) > 0.01 and (cur["cues"] or cur["lines"])):
            cur = new_beat(t)
        elif not cur["lines"] and not cur["cues"]:
            cur["start"] = t
        return cur

    def add_cue(kind: str, arg: str, rest: str, lineno: int, boundary: bool = True) -> dict:
        b = beat_for(cursor, boundary and kind in _BEAT_TRIGGERS)
        c = {"kind": kind, "arg": arg, "text": rest, "t": cursor, "line": lineno, "beat": len(beats) - 1}
        b["cues"].append(c)
        cues.append(c)
        return c

    for lineno, raw in enumerate(text.split("\n"), 1):
        line = raw.strip()
        if not line or line.startswith(("#", "//", ">")) or re.fullmatch(r"[-*_]{3,}", line):
            continue                                  # blank, markdown heading, comment, quote or rule
        m = CUE_LINE.match(line)
        if m:
            name, arg, rest = m.group(1).upper(), (m.group(2) or "").strip(), m.group(3).strip()
            if name not in KEYWORDS:
                shouted = m.group(1) == m.group(1).upper()      # [HOST] is a tag; [whispers] is a delivery tag inside the dialog
                if not shouted:
                    m = None
                elif not rest and re.sub(r"[^A-Za-z]", "", name).isupper() and len(name) <= 24:
                    speaker = (name + (" " + arg.upper() if arg else "")).strip()            # [HOST]  or  [DR SMITH]
                    continue
                elif rest:
                    warnings.append(f"Line {lineno}: unknown cue [{name}] was skipped. Known cues are in the CAP guide.")
                    continue
                m = None                      # e.g. "[whispers] hello": a delivery tag, part of the dialog
        if m:
            if name == "AT":
                try:
                    t = _sec(arg)
                except (ValueError, IndexError):
                    warnings.append(f"Line {lineno}: [AT {arg}] is not a time (use hh:mm:ss or mm:ss).")
                    continue
                if beats and t < cursor - 0.5:
                    prev = next((b for b in reversed(beats) if b["lines"]), None)
                    warnings.append(f"Line {lineno}: [AT {_tc(t)}] comes {cursor - t:.0f} s before the lines above finish at about {_tc(cursor)}"
                                    f"{' (' + prev['lines'][-1]['text'][:30] + '...)' if prev else ''}. They will be cut short on the timeline; trim words or move the time.")
                cursor = t
                if cur is not None and (cur["lines"] or cur["cues"]):
                    cur = new_beat(t)
                elif cur is not None:
                    cur["start"] = t
                continue
            if name == "PAUSE":
                try:
                    cursor += _sec(arg or rest or "1")
                except ValueError:
                    warnings.append(f"Line {lineno}: [PAUSE {arg}] is not a length like 2s.")
                continue
            if name == "PACE":
                pace = PACE.get((arg or rest).lower(), 1.0)
                if (arg or rest).lower() not in PACE:
                    warnings.append(f"Line {lineno}: [PACE {arg or rest}] unknown; use slow, normal or fast.")
                continue
            if name == "VOICE":
                speaker = (arg or rest).upper()
                continue
            if name == "STYLE":
                cur_style = rest or arg
                continue
            if name == "BAR":
                bar = [w.strip() for w in (rest or arg).split("|") if w.strip()]
                continue
            if name == "COUNTDOWN":
                mm = re.match(r"(\d+)\s*[-–to]+\s*(\d+)", arg or rest)
                if mm:
                    countdown = (max(int(mm.group(1)), int(mm.group(2))), min(int(mm.group(1)), int(mm.group(2))))
                else:
                    warnings.append(f"Line {lineno}: [COUNTDOWN {arg}] needs a range like 5-1.")
                continue
            if name in ("NOTE", "TODO", "SOURCE"):
                c = add_cue(name, arg, rest or arg, lineno, False)
                if name == "TODO":
                    warnings.append(f"TODO at line {lineno}: {rest or arg}")
                continue
            if name == "CARD" and arg:
                named[arg.lower()] = {"kind": "CARD", "text": rest}
            if name == "DISCLAIMER":
                named["disclaimer"] = {"kind": "DISCLAIMER", "text": rest or arg}
            if name == "REPEAT":
                key = (arg or rest).lower()
                if key not in named:
                    warnings.append(f"Line {lineno}: [REPEAT {arg or rest}] has no earlier [CARD {arg or rest}] to repeat.")
                    continue
                c = add_cue("REPEAT", arg or rest, named[key]["text"], lineno)
                c["of"] = named[key]["kind"]
                continue
            if name == "HIGHLIGHT" and not bar:
                warnings.append(f"Line {lineno}: [HIGHLIGHT] needs a [BAR] A | B | C defined above it.")
            if name == "FX":
                dur = 0.0
                if arg:
                    try:
                        dur = _sec(arg)
                    except ValueError:
                        rest = (arg + " " + rest).strip()
            elif name in ("MUSIC", "TRANSITION"):
                rest = (arg + (", " + rest if rest else "")).strip(", ") if name == "MUSIC" else (rest or arg)
            elif name in ("CHAPTER", "SCENE"):
                rest = rest or arg
            if not (rest or arg) and name not in ("MUSIC",):
                warnings.append(f"Line {lineno}: [{name}] has no text.")
                continue
            c = add_cue(name, arg if name in ("CARD",) else "", rest or arg, lineno)
            if name == "HIGHLIGHT":
                c["bar"] = list(bar)
            if name == "FX":
                c["dur"] = dur
            continue

        # ------- spoken dialog -------
        spoken = line
        if countdown:
            word = re.sub(r"[^a-z]", "", spoken.lower())
            n = NUMWORDS.get(word)
            if n is not None and countdown[1] <= n <= countdown[0]:
                add_cue("COUNTDOWN-NUM", str(n), str(n), lineno)
        b = beat_for(cursor, False)
        if b["lines"] and b["run"] + 0 > LONG_SHOT:
            cur = b = new_beat(cursor)
        dur = _est(spoken, wpm * pace)
        b["lines"].append({"speaker": speaker, "text": spoken, "t": cursor, "dur": dur, "tag": False, "line": lineno})
        b["run"] += dur + GAP
        cursor += dur + GAP
    end = cursor
    beats = [b for b in beats if b["lines"] or any(c["kind"] not in ("NOTE", "TODO", "SOURCE") for c in b["cues"])]
    for i, b in enumerate(beats):
        b["end"] = beats[i + 1]["start"] if i + 1 < len(beats) else max(end, b["start"] + 3)
        spoken_end = max([ln["t"] + ln["dur"] for ln in b["lines"] if not ln["tag"]] or [b["start"]])
        b["speech_end"] = spoken_end
        if i + 1 < len(beats) and spoken_end > b["end"] + 1.0:
            warnings.append(f"Shot at {_tc(b['start'])}: its lines need about {spoken_end - b['start']:.0f} s but the next cue is {b['end'] - b['start']:.0f} s away.")
    return {"beats": beats, "cues": cues, "warnings": warnings, "end": end, "style": style}


# ------------------------------------------------------------------ compile ---
def _primary(b: dict) -> tuple[dict | None, list[dict]]:
    vis = [c for c in b["cues"] if c["kind"] in VISUAL]
    if not vis:
        return None, []
    vis.sort(key=lambda c: PRIORITY.index(c["kind"]))
    return vis[0], vis[1:]


def _visual_prompt(c: dict, extras: list[dict], style: str) -> str:
    def one(cu: dict) -> str:
        k, t = cu["kind"], cu["text"]
        if k in ("CARD", "REPEAT") and cu.get("of") != "DISCLAIMER":
            return f'a clean full-screen text card with this text, word for word and nothing else: "{t}"'
        if k == "DISCLAIMER" or cu.get("of") == "DISCLAIMER":
            return f'a small, quiet disclaimer line near the bottom of the frame, word for word: "{t}"'
        if k == "COUNTDOWN-NUM":
            return f'one very large centered numeral "{t}", calm and uncluttered'
        if k == "TIP":
            parts = [p.strip() for p in t.split("|")]
            s = f'a tip card titled "{parts[0]}"'
            if len(parts) > 1 and parts[1]:
                s += f' with this body text: "{parts[1]}"'
            if len(parts) > 2 and parts[2]:
                s += f' and a small pinned footnote: "{parts[2]}"'
            return s
        if k == "LOWER-THIRD":
            return f'a lower-third banner in the bottom left with this text: "{t}"'
        if k == "CALLOUT":
            return f'a callout label with this text: "{t}"'
        if k == "CAPTION":
            return f'a caption centered near the bottom with this text: "{t}"'
        if k == "HIGHLIGHT":
            bar = cu.get("bar") or []
            lit = [w.strip().lower() for w in re.split(r"&|,|\band\b", t) if w.strip()]
            words = " | ".join(bar) if bar else t
            return (f'a thin strip along the bottom edge on a black frame listing the words {words}, dark text so they are barely visible, '
                    f'with only {t} lit up brightly')
        return t
    p = "Make a 1920x1080 graphic: " + one(c) + "."
    if extras:
        p += " Also show: " + "; ".join(one(e) for e in extras) + "."
    p += f" Keep it simple, high contrast and easy to read. {style}".rstrip()
    return p


def build_beats(parsed: dict, *, style: str) -> list[dict]:
    rows: list[dict] = []
    last_t = -1
    for n, b in enumerate(parsed["beats"], 1):
        start = int(b["start"])
        if start <= last_t:
            start = last_t + 1
        last_t = start
        prim, extras = _primary(b)
        spoken = [ln for ln in b["lines"]]
        first_text = next((ln["text"] for ln in spoken if ln["text"]), "")
        broll = next((c for c in b["cues"] if c["kind"] == "BROLL"), None)
        chapter = next((c for c in b["cues"] if c["kind"] in ("CHAPTER", "SCENE")), None)
        plabel = ""
        if prim:
            plabel = prim["text"].split("|")[0] if prim["kind"] == "TIP" else prim["text"]
            if prim["kind"] in ("COUNTDOWN-NUM", "HIGHLIGHT"):
                plabel = f"{prim['kind'].split('-')[0].lower()} {plabel}"
        label = plabel or (broll["text"] if broll else "") or (chapter["text"] if chapter else "") or first_text
        slug = _slug(label, f"shot-{n}")
        bstyle = b["style"] or style
        if prim:
            vt = VTYPE[prim["kind"]]
            prompt = _visual_prompt(prim, extras, bstyle)
            why = f"Cue in the script: [{prim['kind'] if prim['kind'] != 'COUNTDOWN-NUM' else 'COUNTDOWN'}]"
        elif broll:
            vt, prompt, why = "b-roll", broll["text"], "[BROLL] in the script"
        else:
            vt, prompt, why = "animated background", f"A calm held background plate. {bstyle}".strip(), "Dialog only: no picture cue in the script"
        script_lines: list[str] = []
        last_sp = None
        for ln in spoken:
            if ln["speaker"] and ln["speaker"] != last_sp:
                script_lines.append(f"[{ln['speaker']}]")
                last_sp = ln["speaker"]
            script_lines.append(ln["text"])
        script = "\n".join(script_lines)
        notes = [f"{c['kind']}: {c['text']}" for c in b["cues"] if c["kind"] in ("MUSIC", "TRANSITION", "NOTE", "TODO", "AMBIENCE", "FX", "CHAPTER", "SCENE")]
        notes += [f"Also on screen: {e['kind']} {e['text']}" for e in extras]
        rows.append({"n": n, "stem": f"{n:03d}_{_tc(start, '-')}_{slug}", "start": start, "end": max(start + 1, int(b["end"])), "vt": vt, "why": why,
                     "prompt": prompt, "script": script, "style": bstyle, "notes": notes, "beat": b})
    for i, r in enumerate(rows):
        if i + 1 < len(rows):
            r["end"] = max(r["start"] + 1, rows[i + 1]["start"])
    return rows


def compile_script(text: str, out_dir: str, *, wpm: int = 150, style: str = "", force: bool = False, log=print) -> dict:
    """Write the shot files, FX text files and the cue sheets for a cue script. No AI, no network."""
    from .dialog import _header
    root = Path(out_dir)
    media, proc = root / MEDIA, root / PROCESSED
    existing = sorted(media.glob("[0-9][0-9][0-9]_*.txt")) if media.exists() else []
    if existing and not force:
        raise CueError(f"'{media}' already has {len(existing)} shot files. Choose another folder, or tick 'Replace' to overwrite them.")
    parsed = parse(text, wpm=wpm, style=style)
    if not parsed["beats"]:
        raise CueError("No shots found: the script is empty after the cues were read.")
    style = (style or "").strip() or "clean, calm, high-contrast visuals"
    rows = build_beats(parsed, style=style)
    try:
        for d in (media, proc, media / "fx"):
            d.mkdir(parents=True, exist_ok=True)
    except OSError as exc:
        raise CueError(f"Cannot write to '{root}' ({exc}). Choose a different folder.") from exc
    if force:
        for p in existing:
            p.unlink()
        for p in (media / "fx").glob("*.txt"):
            p.unlink()
    fx_made = 0
    cue_rows: list[dict] = []
    for r in rows:
        body = [r["stem"], f"Time: {_tc(r['start'])} - {_tc(r['end'])}", f"Visual type: {r['vt']}", f"Why: {r['why']}"]
        if r["notes"]:
            body.append("Notes: " + " | ".join(r["notes"]))
        body += ["", "Script:", r["script"], "", f"Style: {r['style']}", "", "AI prompt:", r["prompt"], ""]
        (media / f"{r['stem']}.txt").write_text("\n".join(body), encoding="utf-8")
        fx = next((c for c in r["beat"]["cues"] if c["kind"] == "FX"), None) or next((c for c in r["beat"]["cues"] if c["kind"] == "AMBIENCE"), None)
        if fx:
            sec = fx.get("dur") or (min(parsed_len(r), 20.0) if fx["kind"] == "AMBIENCE" else 4.0)
            (media / "fx" / f"{r['stem']}.txt").write_text(
                _header("fx", {"stem": r["stem"], "start_tc": _tc(r["start"]), "end_tc": _tc(r["end"])}, "Written in the script as a cue.", [f"Duration: {sec:g}"])
                + "Sound effect:\n" + fx["text"] + "\n", encoding="utf-8")
            fx_made += 1
        for c in r["beat"]["cues"]:
            cue_rows.append({"time": _tc(r["start"]), "sec": r["start"], "kind": ("COUNTDOWN" if c["kind"] == "COUNTDOWN-NUM" else c["kind"]), "text": c["text"], "shot": r["stem"]})
    # sheets
    (proc / "_style.txt").write_text(f"Style: {style}\n", encoding="utf-8")
    with (proc / "master_shot_list.csv").open("w", encoding="utf-8-sig", newline="") as f:
        w = csv.writer(f, quoting=csv.QUOTE_ALL)
        w.writerow(["Timestamp", "End", "Script excerpt", "Visual type", "Needs sourced asset", "File name", "Rationale", "Prompt"])
        for r in rows:
            w.writerow([_tc(r["start"]), _tc(r["end"]), r["script"], r["vt"], "yes: b-roll" if r["vt"] == "b-roll" else "no", r["stem"], r["why"], r["prompt"]])
    with (proc / "cue_sheet.csv").open("w", encoding="utf-8-sig", newline="") as f:
        w = csv.writer(f)
        w.writerow(["time", "kind", "text", "shot"])
        for c in cue_rows:
            w.writerow([c["time"], c["kind"], c["text"], c["shot"]])
    (proc / "cues.json").write_text(json.dumps([c for c in cue_rows if c["kind"] in ("MUSIC", "CHAPTER", "SCENE", "TRANSITION", "NOTE", "TODO", "FX", "AMBIENCE")], indent=1), encoding="utf-8")
    plain = "\n".join(r["script"] for r in rows if r["script"]).strip() + "\n"
    (proc / "script.txt").write_text(plain, encoding="utf-8")
    chapters = [(c["sec"], c["text"]) for c in cue_rows if c["kind"] == "CHAPTER"]
    if chapters:
        if chapters[0][0] > 0:
            chapters.insert(0, (0, "Intro"))
        (proc / "chapters.txt").write_text("\n".join(f"{_tc(s)[3:] if s < 3600 else _tc(s)} {t}" for s, t in chapters) + "\n", encoding="utf-8")
    srcs = [c["text"] for c in parsed["cues"] if c["kind"] == "SOURCE"]
    if srcs:
        (proc / "sources.txt").write_text("\n".join(srcs) + "\n", encoding="utf-8")
    with (proc / "recording_sheet.csv").open("w", encoding="utf-8-sig", newline="") as f:
        w = csv.writer(f)
        w.writerow(["time", "speaker", "text", "save your recording as (in CAP_Media/dialog)"])
        for r in rows:
            sp_n = 0
            cur_sp, first = "", True
            for t in _turns(r["script"]):
                sp_n += 1
                w.writerow([_tc(r["start"]), t["speaker"] or "NARRATOR", t["text"], f"{r['stem']}{'' if sp_n == 1 else f'_p{sp_n}'}.wav"])
    if parsed["warnings"]:
        (proc / "cue_warnings.txt").write_text("\n".join(parsed["warnings"]) + "\n", encoding="utf-8")
    counts: dict[str, int] = {}
    for c in cue_rows:
        counts[c["kind"]] = counts.get(c["kind"], 0) + 1
    words = sum(len(ln["text"].split()) for r in rows for ln in r["beat"]["lines"])
    log(f"Cue script: {len(rows)} shots from {len(parsed['cues'])} cues, {words} words, runs about {_tc(rows[-1]['end'])}. No AI was used to plan it.")
    for w_ in parsed["warnings"]:
        log("WARNING: " + w_)
    return {"folder": str(media), "root": str(root), "processed": str(proc), "shots": len(rows), "lines": sum(len(r["beat"]["lines"]) for r in rows), "words": words,
            "wpm": wpm, "duration_seconds": rows[-1]["end"], "needs_sourced": sum(1 for r in rows if r["vt"] == "b-roll"), "sources_lines": len(srcs),
            "cues": counts, "warnings": parsed["warnings"], "fx_files": fx_made, "cue_script": True}


def parsed_len(r: dict) -> float:
    return max(1.0, r["end"] - r["start"])


def _turns(script: str) -> list[dict]:
    from .dialog import split_script
    return split_script(script)[0]


def preview(text: str, *, wpm: int = 150) -> dict:
    """What the Script tab shows: one row per shot with time, dialog and cues, plus warnings and totals."""
    parsed = parse(text, wpm=wpm)
    rows = build_beats(parsed, style="") if parsed["beats"] else []
    out = []
    counts: dict[str, int] = {}
    for r in rows:
        cues = []
        for c in r["beat"]["cues"]:
            k = "COUNTDOWN" if c["kind"] == "COUNTDOWN-NUM" else c["kind"]
            counts[k] = counts.get(k, 0) + 1
            cues.append({"kind": k, "text": c["text"]})
        dlg = " ".join(ln["text"] for ln in r["beat"]["lines"] if ln["text"])
        out.append({"time": _tc(r["start"]), "sec": r["start"], "end": r["end"], "dialog": dlg, "cues": cues, "visual": r["vt"],
                    "speaker": next((ln["speaker"] for ln in r["beat"]["lines"] if ln["speaker"]), ""), "stem": r["stem"]})
    words = sum(len(r["dialog"].split()) for r in out)
    return {"rows": out, "warnings": parsed["warnings"], "cueCounts": counts, "words": words, "shots": len(out),
            "dialogSeconds": round(sum(ln["dur"] for r in rows for ln in r["beat"]["lines"]), 1), "runSeconds": round(rows[-1]["end"]) if rows else 0}


# ------------------------------------------------------------ 3-column import ---
TC_RE = re.compile(r"^\s*(?:[A-Za-z]{1,3}\s?\d{1,3}?\s*)?(?:(\d+):)?(\d{1,2}):(\d{2})\s*$")
STARTERS = re.compile(r"^\s*(?:CUE\s*,?\s*(?:SMALL|HIGHLIGHT|High\s*-?\s*Powered\s*Tip|Tip)?\s*:?|ADD\s*CARD\s*:|CARD\s*:|IDEA\s*:|NOTE\s*:|SFX\s*:|FX\s*:|MUSIC\s*:)", re.I)


def _clean_cell_text(s: str) -> str:
    return re.sub(r"\s+", " ", (s or "").replace("\u00a0", " ")).strip()


def _cue_to_construct(c: str) -> str:
    """One cue-card cell entry, as written in a typical 3-column script, -> a CAP cue line."""
    c = _clean_cell_text(c)
    m = re.match(r"(?i)^cue\s*,?\s*highlight\s*:\s*(.+)$", c)
    if m:
        return f"[HIGHLIGHT] {m.group(1).strip()}"
    m = re.match(r"(?i)^cue\s*,?\s*high\s*-?\s*powered\s*tip\s*:\s*(.+)$", c) or re.match(r"(?i)^cue\s*,?\s*tip\s*:\s*(.+)$", c)
    if m:
        body = m.group(1).strip()
        note = ""
        if "📌" in body:
            body, _, note = body.partition("📌")
        bits = re.split(r"(?<=\))\s*-\s*|\s+-\s+", body, maxsplit=1)
        parts = [bits[0].strip(), (bits[1] if len(bits) > 1 else "").strip(), note.strip()]
        return "[TIP] " + " | ".join(parts).rstrip(" |")
    m = re.match(r"(?i)^cue\s*,\s*small\s*:\s*(.+)$", c)
    if m:
        return f"[LOWER-THIRD] {m.group(1).strip()}"
    m = re.match(r"(?i)^(?:add\s*card|card)\s*:\s*(.+)$", c)
    if m:
        return f"[CARD] {m.group(1).strip()}"
    m = re.match(r"(?i)^(?:idea|note)\s*:\s*(.+)$", c)
    if m:
        return f"[NOTE] {m.group(1).strip()}"
    m = re.match(r"(?i)^(?:sfx|fx)\s*:\s*(.+)$", c)
    if m:
        return f"[FX] {m.group(1).strip()}"
    m = re.match(r"(?i)^music\s*:\s*(.+)$", c)
    if m:
        return f"[MUSIC] {m.group(1).strip()}"
    m = re.match(r"(?i)^cue\s*:?\s*(.+)$", c)
    return f"[NOTE] {m.group(1).strip()}" if m else f"[NOTE] {c}"


def _tc_candidates(cell: str) -> list[tuple[int | None, float]]:
    """All readings of a timecode cell as (chapter number or None, seconds). 'C117:23' could be C11 7:23 or C1 17:23: the caller picks."""
    c = (cell or "").strip()
    out: list[tuple[int | None, float]] = []
    m = re.fullmatch(r"(?:(\d+):)?(\d{1,2}):(\d{2})", c)
    if m:
        return [(None, float(int(m.group(1) or 0) * 3600 + int(m.group(2)) * 60 + int(m.group(3))))]
    m = re.fullmatch(r"[A-Za-z]{1,3}\s?(\d+)\s*((?:\d+:)?\d{1,2}):(\d{2})", c)
    if m:
        digits, rest, ss = m.group(1), m.group(2), m.group(3)
        if " " in c or len(digits) == 0:
            pass
        # split the digit run between chapter number and minutes
        run = re.fullmatch(r"[A-Za-z]{1,3}\s?(\d+)(\s*)(\d+:)?(\d{1,2}):(\d{2})", c)
        if run:
            d, gap, hh, mm, sec = run.group(1), run.group(2), run.group(3), run.group(4), run.group(5)
            if gap:
                out.append((int(d), float(int(hh[:-1]) * 3600 if hh else 0) + int(mm) * 60 + int(sec)))
            else:
                for k in range(1, len(d) + 1):
                    num, mins = d[:k], d[k:] + mm
                    if mins and len(mins) <= 2 and not hh:
                        out.append((int(num), float(int(mins) * 60 + int(sec))))
                if not out:
                    out.append((int(d), float(int(mm) * 60 + int(sec))))
    return out


def _tc_text(cell: str) -> float | None:
    c = _tc_candidates(cell)
    return c[0][1] if c else None


def rows_to_script(rows: list[dict], *, speaker: str = "HOST", title: str = "") -> str:
    """rows: [{time: seconds|None, lines: [str], cues: [str]}] -> cue script text."""
    out = []
    if title:
        out += [f"[NOTE] Imported from a 3-column script: {title}", ""]
    out += [f"[{speaker}]", ""]
    for r in rows:
        if r.get("time") is not None:
            out.append(f"[AT {_tc(r['time'])}]")
        for c in r.get("cues", []):
            out.append(_cue_to_construct(c))
        out.extend(r.get("lines", []))
        out.append("")
    return "\n".join(out).rstrip() + "\n"


def assign_rows(lines: list[dict]) -> list[dict]:
    """Core of the PDF import. `lines` are text lines already sorted into columns: {"col": "tc"|"dlg"|"cue", "y": float, "text": str},
    with y measured down the whole document as if the pages were joined.

    Word draws a timecode (and its cue-card cell) vertically CENTRED in its table row, but the PDF does not say where one row ends and
    the next begins. So the paragraphs are split into one run per timecode by dynamic programming, scoring each possible split on two
    things: how close the run's middle is to the timecode, and whether the time until the next timecode is a believable time to say
    those words (about 1.0 to 2.2 times the speaking time, because scripts leave breathing room). Review the result: it is a draft."""
    import math
    dlg = sorted((l["y"], l["text"].strip()) for l in lines if l["col"] == "dlg" and l["text"].strip())
    tcs = []
    prev_num, prev_t = None, -1.0
    for y, cands in sorted((l["y"], _tc_candidates(l["text"])) for l in lines if l["col"] == "tc"):
        if not cands:
            continue
        pick = next((c for c in cands if prev_num is not None and c[0] == prev_num + 1 and c[1] >= prev_t), None) \
            or next((c for c in cands if c[1] >= prev_t), cands[0])
        prev_num, prev_t = pick[0], pick[1]
        tcs.append((y + 7, pick[1]))
    if not tcs:
        return []
    paras: list[list] = []                      # [top, bottom, text]
    for y, t in dlg:
        if paras and y - paras[-1][1] < 22:
            paras[-1][1] = y
            paras[-1][2] += " " + t
        else:
            paras.append([y, y, t])
    merged: list[list] = []                     # a paragraph that runs over a page break is one paragraph
    for a_, b_, t in paras:
        if merged and a_ % PAGE_H < 12 and merged[-1][1] % PAGE_H > PAGE_H - 40 and a_ - merged[-1][1] < PAGE_H and not re.search(r"[.!?\"”’:)]$", merged[-1][2].rstrip()):
            merged[-1][1] = b_
            merged[-1][2] += " " + t
        else:
            merged.append([a_, b_, t])
    paras = merged
    n, m = len(paras), len(tcs)
    words = [len(p[2].split()) for p in paras]
    INF = float("inf")
    MAXRUN = 14

    def cost(i: int, j: int, k: int) -> float:
        """Row i takes paragraphs j..k-1."""
        c_tc = tcs[i][0]
        if k == j:
            return 4.2
        centre = (paras[j][0] + paras[k - 1][1] + 14) / 2
        g = ((centre - c_tc) / 22.0) ** 2
        t = 0.0
        if i + 1 < m:
            w = sum(words[j:k])
            est = w * 60.0 / 150
            delta = tcs[i + 1][1] - tcs[i][1]
            if est > 0 and delta > 0:
                t = (math.log(delta / est / 1.45) / 0.55) ** 2
        return g + t
    dp = [[INF] * (n + 1) for _ in range(m + 1)]
    back = [[0] * (n + 1) for _ in range(m + 1)]
    dp[0][0] = 0.0
    for i in range(m):
        for j in range(n + 1):
            if dp[i][j] == INF:
                continue
            for k in range(j, min(n, j + MAXRUN) + 1):
                v = dp[i][j] + cost(i, j, k)
                if v < dp[i + 1][k]:
                    dp[i + 1][k] = v
                    back[i + 1][k] = j
    end = n if dp[m][n] < INF else min(range(n + 1), key=lambda q: dp[m][q])
    cuts, k = [], end
    for i in range(m, 0, -1):
        j = back[i][k]
        cuts.append((j, k))
        k = j
    cuts.reverse()
    rows = []
    for i, (j, k) in enumerate(cuts):
        rows.append({"time": tcs[i][1], "lines": [_clean_cell_text(p[2]) for p in paras[j:k]], "cues": [], "centre": tcs[i][0]})
    if end < n:
        rows[-1]["lines"] += [_clean_cell_text(p[2]) for p in paras[end:]]
    # cue cells are centred in their row too: group lines into cells, give each cell to the row with the nearest centre
    cue = sorted((l["y"], l["text"].strip()) for l in lines if l["col"] == "cue" and l["text"].strip())
    cells: list[list] = []
    for y, t in cue:
        if cells and y - cells[-1][-1][0] < 40:
            cells[-1].append((y, t))
        else:
            cells.append([(y, t)])
    for cell in cells:
        mid = (cell[0][0] + cell[-1][0] + 14) / 2
        row = min(rows, key=lambda r: abs(r["centre"] - mid))
        entries: list[str] = []
        for _y, t in cell:
            if STARTERS.match(t) or not entries:
                entries.append(t)
            else:
                entries[-1] += " " + t
        row["cues"].extend(_clean_cell_text(e) for e in entries)
    for r in rows:
        r.pop("centre", None)
    return rows


PAGE_H = 468.0          # printable height of a landscape letter page with 1 inch margins


def _page_top(y: float) -> float:
    return int(y // PAGE_H) * PAGE_H


def _join_fragments(parts: list[str]) -> str:
    """Pieces of one printed line, left to right. A piece that starts or ends with a hyphen is glued on without a space (re|-focusing)."""
    out = ""
    for p in parts:
        p = p.strip()
        if not p:
            continue
        if out and not (p.startswith("-") or out.endswith("-") or out.endswith("--")):
            out += " "
        out += p
    return re.sub(r"\s+", " ", out)


def _pdf_lines(path: str) -> list[dict]:
    try:
        from pypdf import PdfReader
    except ImportError as exc:
        raise CueError("Reading PDFs needs the pypdf add-on:  py -m pip install pypdf") from exc
    reader = PdfReader(path)
    out: list[dict] = []
    for pi, pg in enumerate(reader.pages):
        h = float(pg.mediabox.height)
        frags: list[tuple[float, float, str, float]] = []

        def visit(text, cm, tm, font_dict, font_size):
            if text and text.strip():
                cm = cm or [1, 0, 0, 1, 0, 0]
                frags.append((tm[4] * cm[0] + tm[5] * cm[2] + cm[4], h - (tm[4] * cm[1] + tm[5] * cm[3] + cm[5]), text, float(font_size or 12)))
        pg.extract_text(visitor_text=visit)
        body = [f for f in frags if f[3] >= 11]
        if not body:
            continue
        dialog_x = min((f[0] for f in body if f[0] > 100), default=112.0)
        cols: dict[str, list] = {"tc": [], "dlg": [], "cue": []}
        for x, y, t, fs in frags:
            if pi == 0 and y < 125:
                continue                                   # the title and the column headings
            if x < dialog_x - 30:
                cols["tc"].append((y, x, t))
            elif fs < 11 and x > dialog_x + 250:
                cols["cue"].append((y, x, t))
            else:
                cols["dlg"].append((y, x, t))
        for col, fr in cols.items():
            fr.sort()
            groups: list[list] = []
            for f in fr:
                if groups and f[0] - groups[-1][-1][0] <= 5.0:
                    groups[-1].append(f)
                else:
                    groups.append([f])
            for g in groups:
                g.sort(key=lambda f: f[1])
                text = "".join(f[2] for f in g) if col in ("tc", "cue") else _join_fragments([f[2] for f in g])
                out.append({"col": col, "y": g[0][0] - 83.3 + pi * PAGE_H, "text": text})
    return out


def import_table(path: str, *, speaker: str = "HOST") -> dict:
    """A 3-column script (Timecode | Dialog | Cue cards) as .docx, .pdf or pasted text -> cue script text. Always review the result."""
    p = Path(path)
    ext = p.suffix.lower()
    title = p.stem
    if ext == ".docx":
        import zipfile
        import xml.etree.ElementTree as ET
        ns = "{http://schemas.openxmlformats.org/wordprocessingml/2006/main}"
        try:
            with zipfile.ZipFile(p) as z:
                root = ET.fromstring(z.read("word/document.xml"))
        except (zipfile.BadZipFile, KeyError, ET.ParseError) as exc:
            raise CueError(f"That .docx could not be opened ({exc}).") from exc

        def cell_paras(tc) -> list[str]:
            res = []
            for para in tc.iter(ns + "p"):
                s = "".join((n.text or "") if n.tag == ns + "t" else "\n" if n.tag in (ns + "br", ns + "cr") else " " if n.tag == ns + "tab" else "" for n in para.iter())
                for piece in s.split("\n"):
                    if piece.strip():
                        res.append(_clean_cell_text(piece))
            return res
        rows = []
        for tr in root.iter(ns + "tr"):
            cells = [tc for tc in tr if tc.tag == ns + "tc"]
            if len(cells) < 2:
                continue
            c0 = " ".join(cell_paras(cells[0]))
            t = _tc_text(c0)
            if t is None and not (c0 == "" and rows):
                continue                              # the header row or something else
            lines = cell_paras(cells[1])
            cues = []
            for cl in cell_paras(cells[2]) if len(cells) > 2 else []:
                if STARTERS.match(cl) or not cues:
                    cues.append(cl)
                else:
                    cues[-1] += " " + cl
            rows.append({"time": t, "lines": lines, "cues": cues})
    elif ext == ".pdf":
        rows = assign_rows(_pdf_lines(str(p)))
    elif ext in (".txt", ".md"):
        rows = []
        for blk in re.split(r"\n\s*\n", p.read_text(encoding="utf-8-sig")):
            cells = [c for c in re.split(r"\t+|\s{3,}", blk.strip()) if c]
            t = _tc_text(cells[0]) if cells else None
            if t is not None and len(cells) > 1:
                rows.append({"time": t, "lines": [cells[1]], "cues": cells[2:]})
            elif rows and blk.strip():
                rows[-1]["lines"].append(_clean_cell_text(blk))
    else:
        raise CueError("Import reads .docx, .pdf or .txt tables.")
    rows = [r for r in rows if r["lines"] or r["cues"]]
    if not rows:
        raise CueError("No timecoded rows were found. The first column needs times like 1:10 or C01 1:10.")
    return {"text": rows_to_script(rows, speaker=speaker, title=title), "rows": len(rows), "cues": sum(len(r["cues"]) for r in rows),
            "words": sum(len(l.split()) for r in rows for l in r["lines"])}
