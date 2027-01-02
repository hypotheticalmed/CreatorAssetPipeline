"""Phase 2: Resolve-facing metadata. Files only, no project generation.

  timeline.csv   one row per shot (reference + spreadsheet use)
  markers.csv    human-readable marker list
  markers.edl    Resolve-importable markers (right-click the timeline in the Media Pool > Timelines > Import > Timeline Markers from EDL)
  subtitle.srt   spoken words only (markdown, [cues] and speaker labels removed; optional AI pass), timed to each shot
  timeline.edl   B-roll clips as an EDL (Resolve puts EDL clips on V1)
  timeline.xml   B-roll clips as Final Cut Pro 7 XML with V1 left empty, so the clips land on V2; dialog on A1, sound effects on A2
  RESOLVE_IMPORT_NOTES.txt   how to import, plus the timeline-start-timecode warning

Beside each text-style SVG, `cap settings` also writes a MultiText .setting (see settings_file.py).

markers.edl follows the layout Resolve itself exports; verify it once on your Resolve version.
Zero-length/negative shot ranges are repaired using the next shot's start."""
from __future__ import annotations

import csv
import json
import textwrap
from pathlib import Path

from urllib.parse import quote

from .filenames import output_path
from .layout import export_dir_for
from . import captions
from .parser import scan_folder
from .timecode import frames_to_tc, hms_to_sec, sec_to_hms, sec_to_srt

COLORS = {"image": "Blue", "svg": "Green", "none": "Yellow"}


def _ranges(shots: list[dict]) -> list[tuple[int, int]]:
    out = []
    for i, s in enumerate(shots):
        a = hms_to_sec(s["start_tc"]) if s["start_tc"] else 0
        if s["end_tc"]:
            b = hms_to_sec(s["end_tc"])
        elif i + 1 < len(shots) and shots[i + 1]["start_tc"]:
            b = hms_to_sec(shots[i + 1]["start_tc"])
        else:
            b = a + 5
        if b <= a:
            b = a + 1
        out.append((a, b))
    return out


def _stretch(rng: list[tuple[int, int]], stems: list[str], dialog_clips: list[dict], min_len: int = 2, pad: float = 0.3) -> tuple[list[tuple[int, int]], int]:
    """Picture follows voice: every shot that has recorded dialog becomes as long as that dialog (+ a small pad, whole seconds, at least
    min_len); shots without dialog keep their planned length. Later shots ripple to follow. Returns (new ranges, shots changed)."""
    import math
    spoken: dict[str, float] = {}
    for c in dialog_clips:
        spoken[c["shot"]] = spoken.get(c["shot"], 0.0) + c["seconds"]
    out, cur, changed = [], rng[0][0] if rng else 0, 0
    for stem, (a, b) in zip(stems, rng):
        dur = b - a
        if stem in spoken:
            new = max(min_len, math.ceil(spoken[stem] + pad))
            changed += new != dur
            dur = new
        out.append((cur, cur + dur))
        cur += dur
    return out, changed


def _asset_name(s: dict, out_dir=None) -> str:
    for ext in ("png", "svg"):
        p = output_path(s["source_path"], ext, out_dir)
        if p.exists():
            return p.name
    return ""


def _media_file(s: dict, media_dir, out_dir) -> Path | None:
    """The image Resolve can import. A <stem>-rasterized.png (made by Rasterize from the prompt) wins; then resolve_media/<stem>.png
    (the SVG rendered to PNG); then a plain PNG already in the asset folder."""
    stem = Path(s["source_path"]).stem
    if media_dir:
        p = Path(media_dir) / (stem + "-rasterized.png")
        if p.exists():
            return p
    p = output_path(s["source_path"], "png", out_dir).with_name(stem + "-rasterized.png")
    if p.exists():
        return p
    if media_dir:
        p = Path(media_dir) / (stem + ".png")
        if p.exists():
            return p
    p = output_path(s["source_path"], "png", out_dir)
    return p if p.exists() else None


def _file_url(p) -> str:
    """file://localhost/C:/Users/<name>/My%20Project/pic.png: the form Resolve's own XML export uses (also on macOS/Linux: file://localhost/Users/...)."""
    posix = Path(p).resolve().as_posix()
    if not posix.startswith("/"):
        posix = "/" + posix
    return "file://localhost" + quote(posix, safe="/:")


def _png_size(p: Path) -> tuple[int, int]:
    try:
        from PIL import Image
        with Image.open(p) as im:
            return im.size
    except Exception:
        return (1920, 1080)


def _timeline_edl(clips: list[dict], fps: int, base: int, audio: list[dict] | None = None) -> str:
    out = ["TITLE: CAP B-roll Timeline", "FCM: NON-DROP FRAME", ""]
    for n, c in enumerate(clips, 1):
        rec_in = (base + c["a"]) * fps
        out.append(f"{n:03d}  AX       V     C        {frames_to_tc(0, fps)} {frames_to_tc(c['frames'], fps)} "
                   f"{frames_to_tc(rec_in, fps)} {frames_to_tc(rec_in + c['frames'], fps)}")
        out.append(f"* FROM CLIP NAME: {c['file'].name}")
        out.append("")
    n = len(clips)
    for c in sorted(audio or [], key=lambda c: c["start"]):           # dialog and sound effects; the XML is the more reliable way to bring audio in
        n += 1
        rec_in = base * fps + c["start"]
        out.append(f"{n:03d}  AX       A     C        {frames_to_tc(0, fps)} {frames_to_tc(c['frames'], fps)} "
                   f"{frames_to_tc(rec_in, fps)} {frames_to_tc(rec_in + c['frames'], fps)}")
        out.append(f"* FROM CLIP NAME: {c['file'].name}")
        out.append("")
    return "\n".join(out)


def _place_audio(clips: list[dict], fps: int, starts: dict, sequential: bool) -> list[list[dict]]:
    """Put audio clips on tracks. sequential=True (dialog): one track, a clip never overlaps the one before it (a long line pushes the next
    one later, in order). sequential=False (effects): keep each at its shot's time; an overlap moves to the next track instead."""
    lanes: list[list[dict]] = []
    cursor = 0
    for c in clips:
        s = starts.get(c["shot"], 0) * fps
        n = max(1, int(round(c["seconds"] * fps)))
        if sequential:
            s = max(s, cursor)
            cursor = s + n
            if not lanes:
                lanes.append([])
            lane = lanes[0]
        else:
            lane = next((l for l in lanes if l[-1]["end"] <= s), None)
            if lane is None:
                lane = []
                lanes.append(lane)
        lane.append({**c, "start": s, "end": s + n, "frames": n})
    return lanes


def _audio_tracks_xml(lanes: list[list[dict]], rate: str, serial: list) -> str:
    from xml.sax.saxutils import escape
    out = []
    for lane in lanes:
        items = []
        for c in lane:
            serial[0] += 1
            n = serial[0]
            items.append(
                f'<clipitem id="aclip-{n}"><name>{escape(c["file"].name)}</name><enabled>TRUE</enabled><duration>{c["frames"]}</duration>{rate}'
                f'<start>{c["start"]}</start><end>{c["end"]}</end><in>0</in><out>{c["frames"]}</out>'
                f'<file id="afile-{n}"><name>{escape(c["file"].name)}</name><pathurl>{escape(_file_url(c["file"]))}</pathurl>{rate}'
                f'<duration>{c["frames"]}</duration><media><audio><samplecharacteristics><depth>16</depth><samplerate>44100</samplerate></samplecharacteristics>'
                f'<channelcount>1</channelcount></audio></media></file>'
                f'<sourcetrack><mediatype>audio</mediatype><trackindex>1</trackindex></sourcetrack></clipitem>')
        out.append('<track>' + "".join(items) + '<enabled>TRUE</enabled><locked>FALSE</locked></track>')
    return "".join(out)


def _timeline_xml(clips: list[dict], fps: int, base: int, name: str = "CAP B-roll", dialog_lanes=None, fx_lanes=None) -> str:
    """Final Cut Pro 7 XML: V1 is an empty track, every clip is on V2 (the B-roll track). Dialog is on A1, sound effects on A2 (and A3.. if they overlap)."""
    from xml.sax.saxutils import escape
    rate = f"<rate><timebase>{fps}</timebase><ntsc>FALSE</ntsc></rate>"
    serial = [0]
    dialog_lanes, fx_lanes = dialog_lanes or [], fx_lanes or []
    total = max([c["a"] * fps + c["frames"] for c in clips] + [c["end"] for l in dialog_lanes + fx_lanes for c in l], default=0)
    items = []
    for n, c in enumerate(clips, 1):
        w, h = c["size"]
        start = c["a"] * fps
        items.append(
            f'<clipitem id="clipitem-{n}"><name>{escape(c["file"].name)}</name><enabled>TRUE</enabled>'
            f'<duration>{c["frames"]}</duration>{rate}<start>{start}</start><end>{start + c["frames"]}</end><in>0</in><out>{c["frames"]}</out>'
            f'<file id="file-{n}"><name>{escape(c["file"].name)}</name><pathurl>{escape(_file_url(c["file"]))}</pathurl>{rate}'
            f'<duration>{max(c["frames"], 1)}</duration><media><video><samplecharacteristics>{rate}<width>{w}</width><height>{h}</height>'
            f'<pixelaspectratio>square</pixelaspectratio></samplecharacteristics></video></media></file></clipitem>')
    tc = frames_to_tc(base * fps, fps)
    return ('<?xml version="1.0" encoding="UTF-8"?>\n<!DOCTYPE xmeml>\n<xmeml version="4"><sequence id="sequence-1">'
            f'<name>{escape(name)}</name><duration>{total}</duration>{rate}'
            f'<timecode>{rate}<string>{tc}</string><frame>{base * fps}</frame><displayformat>NDF</displayformat></timecode>'
            '<media><video><format><samplecharacteristics>' + rate + '<width>1920</width><height>1080</height><pixelaspectratio>square</pixelaspectratio></samplecharacteristics></format>'
            '<track><enabled>TRUE</enabled><locked>FALSE</locked></track>'
            '<track>' + "".join(items) + '<enabled>TRUE</enabled><locked>FALSE</locked></track>'
            '</video>' + (('<audio><numOutputChannels>2</numOutputChannels><format><samplecharacteristics><depth>16</depth><samplerate>44100</samplerate></samplecharacteristics></format>'
                           + _audio_tracks_xml(dialog_lanes or [[]], rate, serial) + _audio_tracks_xml(fx_lanes, rate, serial) + '</audio>') if (dialog_lanes or fx_lanes) else '')
            + '</media></sequence></xmeml>\n')


IMPORT_NOTES = r"""HOW TO IMPORT INTO DAVINCI RESOLVE
(written by Creator Asset Pipeline each time you export)

BEFORE YOU IMPORT: DO NOT MOVE THIS FOLDER
   timeline.xml stores the full disk path of every picture and audio file, exactly where they were when you pressed Export.
   If you move or rename the CAP folder afterward (for example to an external drive), Resolve cannot find the files and shows
   Media Offline. Two ways to avoid it:
   - Best: before you generate anything, choose the final project folder (the drive where the rest of your project lives) in the
     dashboard under "Output folder". Everything is then made in the right place from the start.
   - Already moved it? Choose the new location in the dashboard, then press Export Resolve Data again. That rewrites timeline.xml
     with the new paths. Then import the new timeline.xml.
   CAP only writes to folders you choose. It does not need access to your other drives; give it the one project folder.

1. Put the B-roll placeholders on your timeline
   Easiest: File > Import > Timeline... > pick timeline.xml (in this CAP_Processed folder) and TICK "Automatically import source clips
   into media pool". Resolve then finds the pictures (CAP_Media\resolve_media) and audio where they are. You do not need to import
   them first, and copying them into a Media Pool bin yourself can make duplicates that do not connect to the timeline.
   Resolve cannot import .svg files, so this app converts every SVG to PNG for you.
   - Clips are placed on VIDEO TRACK 2 (V1 is left empty for your A-roll).
   - If your clips land on V1 anyway, select them all and move them up one track.
   - If clips show as offline (red), right-click them > Relink Selected Clips... and choose the CAP_Media folder (Resolve searches the
     folders inside it).
   Alternative: timeline.edl places the same clips (and lists the dialog and sound effects as audio events, best effort: Resolve
   versions differ in how they take audio from an EDL, so prefer the XML for audio), but it carries NO file locations, so it only links when the PNGs are
   already in the Media Pool (import the folder CAP_Media\resolve_media first), and Resolve puts EDL clips on V1. Use one of the two, not both.
   This export was made from the folder: {media_dir_note}

   AUDIO: if you made dialog and sound effects, timeline.xml also carries them. The spoken dialog is on AUDIO TRACK 1 (in script
   order, never overlapping) and sound effects are on AUDIO TRACK 2 (3, 4... only if effects overlap), each starting at its shot's
   time. audio_placement.txt lists where every clip went. The audio files stay where they are, in CAP_Media\dialog and CAP_Media\fx.
   If the audio shows offline, right-click > Relink Selected Clips... and choose those folders. Or drag the whole CAP_Media folder
   into the Media Pool. Re-export after you remake clips so timeline.xml points at the newest audio.
   Note: a long spoken line pushes the lines after it later so they never overlap, so dialog can drift from its shot's time.
   The Storyboard sheet (storyboard.html in this folder) shows each shot with its picture, dialog and a player.

   STRETCH TO AUDIO: if "Stretch each shot to its recorded dialog" was ticked, every shot that has dialog is as long as that
   dialog (plus a fraction of a second, rounded up to whole seconds, at least 2 s), and the shots after it move to follow. Shot
   file names keep their ORIGINAL timecodes; only the timeline files change. Untick it and export again for the planned timing.

2. Markers: import markers.edl (in this CAP_Processed folder) into your timeline:
   In the Media Pool, right-click the TIMELINE itself (the timeline item, not a clip) > Timelines > Import > Timeline Markers from EDL...
   > pick markers.edl. The wording can differ slightly between Resolve versions.
   The "Timeline" menu in the top menu bar (next to File, Edit...) can be missing or greyed out, depending on the page you are on and
   what is selected. If it is there, Timeline > Import > Timeline Markers from EDL... does the same thing. Open the timeline first.
3. Subtitles: File > Import > Subtitle... > subtitle.srt (spoken words only)
4. Editable text (on-screen text, lower thirds, title and quote cards):
   each has a .setting file beside its SVG (one Fusion MultiText node, same words). Use it INSTEAD of the PNG:
   - Dashboard: click "Install titles into Resolve", restart Resolve, then Effects > Titles > CAP > <your project folder name>; drag the title onto
     the timeline over the placeholder (names match the shot files, e.g. 010_00-01-15_real-stories). Or
   - drag a .setting file straight onto the timeline from Windows Explorer.
   Resolve cannot take .setting files from an XML/EDL, so the PNG stays on the timeline as a position placeholder.

IMPORTANT - timeline start timecode
These files assume the Resolve default: a timeline that starts at 01:00:00:00.
If you changed your timeline to start at anything else (for example 00:00:00:00), the clips and markers will
land at the 1-hour mark. Delete the first hour of blank space on that video track (or change the project's
timeline start timecode to 01:00:00:00 before importing).

Not verified on every Resolve version. If something lands in the wrong place, tell us what you saw.
"""


CUE_COLORS = {"MUSIC": "Purple", "CHAPTER": "Green", "SCENE": "Green", "TRANSITION": "Cyan", "NOTE": "Yellow", "TODO": "Red", "FX": "Pink", "AMBIENCE": "Pink"}


def _cue_markers(shot_folder, stems: list[str], rng) -> list[dict]:
    """Extra timeline markers from CAP_Processed/cues.json (written by a cue script). They follow their shot, so stretch-to-audio moves them too."""
    from .layout import processed_dir
    p = processed_dir(shot_folder) / "cues.json"
    if not p.exists():
        return []
    try:
        data = json.loads(p.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return []
    start = {st: r[0] for st, r in zip(stems, rng)}
    out = []
    for c in data:
        if c.get("shot") in start and c.get("kind") in CUE_COLORS and c["kind"] not in ("FX", "AMBIENCE"):
            note = " ".join(str(c.get("text", "")).replace("|", "/").split())[:200]
            out.append({"sec": start[c["shot"]], "name": c["kind"].title(), "color": CUE_COLORS[c["kind"]], "note": note})
    return out


def write_metadata(folder: str, style: dict, keep_speaker=False, out_dir=None, export_dir=None,
                   media_dir=None, client=None, log=print, pause: float = 0.0, stretch: bool = False) -> dict:
    fp = Path(folder)
    shots = scan_folder(fp)
    if not shots:
        raise SystemExit("No shot files found.")
    rng = _ranges(shots)
    from . import dialog as _dlg
    stems = [s["stem"] for s in shots]
    d_clips = _dlg.audio_clips(folder, "dialog", stems)
    f_clips = _dlg.audio_clips(folder, "fx", stems)
    stretched = 0
    if stretch and d_clips:
        rng, stretched = _stretch(rng, stems, d_clips)
        log(f"Stretch to audio: {stretched} shot(s) changed length; the timeline is now {rng[-1][1] - rng[0][0]} seconds long.")
    ex = Path(export_dir) if export_dir else export_dir_for(fp)
    ex.mkdir(parents=True, exist_ok=True)
    fps = int(style.get("fps", 30))
    base = int(round(sum(int(x) * m for x, m in zip(style.get("timeline_start_tc", "01:00:00:00").split(":")[:3], (3600, 60, 1)))))

    with (ex / "timeline.csv").open("w", newline="", encoding="utf-8-sig") as f:
        w = csv.writer(f)
        w.writerow(["index", "start", "end", "duration_sec", "shot", "visual_type", "strategy", "asset_file", "resolve_media_file", "why"])
        for s, (a, b) in zip(shots, rng):
            w.writerow([s["index"], sec_to_hms(a), sec_to_hms(b), b - a, s["stem"],
                        s["visual_type"], s["strategy"], _asset_name(s, out_dir),
                        (lambda m: m.name if m else "")(_media_file(s, media_dir, out_dir)), s["why"]])

    extra = _cue_markers(fp, stems, rng)           # music / chapter / transition / note cues written by a cue script (v1.0.78)
    with (ex / "markers.csv").open("w", newline="", encoding="utf-8-sig") as f:
        w = csv.writer(f)
        w.writerow(["timecode", "name", "color", "note", "duration_sec"])
        for s, (a, b) in zip(shots, rng):
            w.writerow([sec_to_hms(a), s["stem"], COLORS.get(s["strategy"], "Blue"),
                        f"{s['visual_type']}: {s['why']}"[:250], b - a])
        for e in extra:
            w.writerow([sec_to_hms(e["sec"]), e["name"], e["color"], e["note"], 1])

    edl = ["TITLE: CAP Markers", "FCM: NON-DROP FRAME", ""]
    for n, (s, (a, b)) in enumerate(zip(shots, rng), 1):
        rec_in = frames_to_tc((base + a) * fps, fps)
        rec_out = frames_to_tc((base + a) * fps + fps, fps)  # 1-frame-second marker spot
        edl.append(f"{n:03d}  001      V     C        {rec_in} {rec_out} {rec_in} {rec_out}  ")
        note = " ".join(f"{s['visual_type']}: {s['why']}".replace("|", "/").split())[:250]
        label = f"{s['stem']} - {note}" if note.strip(": ") else s["stem"]
        edl.append(f" |C:Resolve{COLORS.get(s['strategy'], 'Blue')} |M:{label} |D:1")
        edl.append("")
    for k, e in enumerate(extra, len(shots) + 1):
        rec_in = frames_to_tc((base + e["sec"]) * fps, fps)
        rec_out = frames_to_tc((base + e["sec"]) * fps + fps, fps)
        edl.append(f"{k:03d}  001      V     C        {rec_in} {rec_out} {rec_in} {rec_out}  ")
        edl.append(f" |C:Resolve{e['color']} |M:{e['name']} - {e['note']} |D:1")
        edl.append("")
    (ex / "markers.edl").write_text("\n".join(edl), encoding="utf-8")

    scripts = [s["script"] for s in shots]
    tags = captions.find_speaker_tags(scripts)
    spoken = {i: captions.spoken_text(sc, tags, keep_speaker) for i, sc in enumerate(scripts, 1)}
    ai_changed = 0
    if client is not None and not keep_speaker:
        better = captions.ai_filter({i: t for i, t in spoken.items() if t}, client, log=log, pause=pause)
        ai_changed = sum(1 for i, t in better.items() if t != spoken[i])
        spoken.update(better)
    srt, n = [], 0
    for i, (s, (a, b)) in enumerate(zip(shots, rng), 1):
        text = captions.wrap_caption(spoken[i])
        if text.strip():
            n += 1
            srt.append(f"{n}\n{sec_to_srt(a)} --> {sec_to_srt(b)}\n{text}\n")
    (ex / "subtitle.srt").write_text("\n".join(srt), encoding="utf-8")

    clips, missing = [], []
    for s, (a, b) in zip(shots, rng):
        m = _media_file(s, media_dir, out_dir)
        if m is None:
            missing.append(s["stem"])
            continue
        clips.append({"a": a, "frames": (b - a) * fps, "file": m, "size": _png_size(m)})
    starts = {s["stem"]: a for s, (a, b) in zip(shots, rng)}
    d_lanes = _place_audio(d_clips, fps, starts, True)
    f_lanes = _place_audio(f_clips, fps, starts, False)
    (ex / "timeline.edl").write_text(_timeline_edl(clips, fps, base, [c for l in d_lanes + f_lanes for c in l]), encoding="utf-8")
    (ex / "timeline.xml").write_text(_timeline_xml(clips, fps, base, dialog_lanes=d_lanes, fx_lanes=f_lanes), encoding="utf-8")
    (ex / "audio_placement.txt").write_text("\n".join(["Where each audio clip sits in timeline.xml (seconds from the start of the timeline)"] + [
        f"A{ti}  {c['file'].name}  starts {c['start'] / fps:.1f}s  length {c['frames'] / fps:.1f}s" for ti, lane in enumerate((d_lanes or [[]]) + f_lanes, 1) for c in lane]) + "\n", encoding="utf-8")
    (ex / "RESOLVE_IMPORT_NOTES.txt").write_text(IMPORT_NOTES.replace("{media_dir_note}", str(Path(media_dir).resolve() if media_dir else "(PNG pictures are not made yet: use the dashboard Export button)")), encoding="utf-8")
    try:
        from .storyboard import build as _sb
        sheet = _sb(folder, out_dir=out_dir, export_dir=str(ex), stretch=stretch, fps=fps)
    except Exception as exc:                                    # the sheet is a bonus: never let it break the export
        log(f"Storyboard sheet skipped: {exc}")
        sheet = ""
    return {"stretched_shots": stretched, "storyboard": str(sheet), "dialog_clips": len(d_clips), "fx_clips": len(f_clips), "shots": len(shots), "subtitles": n, "clips": len(clips), "missing_media": missing, "captions_ai_edited": ai_changed}
