"""Dialog and sound-effect text files, and the audio made from them.

Layout (inside CAP_Media, same stems as the shots so timecodes line up):
  CAP_Media/dialog/<stem>.txt  + <stem>.mp3   one speaker turn each (a second speaker in the same shot gets <stem>_p2)
  CAP_Media/fx/<stem>.txt      + <stem>.mp3   at most one sound effect per shot, at the same timecode as the dialog

A dialog file holds a Context block (what kind of script, what the video is about; kept so every re-run is briefed the same
way and used when the AI writes the delivery tags) and a Dialog block (the ONLY thing that is spoken). Delivery tags such as
[whispers] are written by the AI; it may add tags but never change, drop or reorder your words (checked in code).
"""
from __future__ import annotations

import json
import re
import time
from datetime import datetime, timezone
from pathlib import Path

from .gemini_client import GeminiError
from .layout import media_dir, processed_dir
from .parser import scan_folder

DIALOG, FX = "dialog", "fx"
SPEAKER_LINE = re.compile(r"^\[\s*([^\]]{1,40}?)\s*\]$")
PAREN_LINE = re.compile(r"^\(\s*(.+?)\s*\)$")
TAG_RE = re.compile(r"\[[^\]]*\]")
MP3_BYTES_PER_SEC = 16000


def mp3_seconds(path) -> float:
    """Length of an mp3 from its first frame header (our files are constant bit rate). Falls back to 128 kbit/s."""
    try:
        data = Path(path).read_bytes()
    except OSError:
        return 0.0
    i = 0
    if data[:3] == b"ID3" and len(data) > 10:                       # skip a tag
        i = 10 + ((data[6] & 0x7F) << 21 | (data[7] & 0x7F) << 14 | (data[8] & 0x7F) << 7 | (data[9] & 0x7F))
    br_v1 = [0, 32, 40, 48, 56, 64, 80, 96, 112, 128, 160, 192, 224, 256, 320]
    br_v2 = [0, 8, 16, 24, 32, 40, 48, 56, 64, 80, 96, 112, 128, 144, 160]
    for j in range(i, min(len(data) - 4, i + 4096)):
        if data[j] == 0xFF and (data[j + 1] & 0xE0) == 0xE0 and (data[j + 1] >> 1 & 3) == 1:      # Layer III
            v1 = (data[j + 1] >> 3 & 3) == 3
            idx = data[j + 2] >> 4
            if 0 < idx < 15:
                kbps = (br_v1 if v1 else br_v2)[idx]
                return max(0.0, (len(data) - i) * 8 / (kbps * 1000.0))
            break
    return len(data) / MP3_BYTES_PER_SEC


def wav_seconds(path) -> float:
    """Length of a PCM .wav (a recorded take). Anything the standard library cannot read falls back to its size at 44.1 kHz 16-bit mono."""
    import wave
    try:
        with wave.open(str(path), "rb") as w:
            return w.getnframes() / float(w.getframerate() or 44100)
    except (wave.Error, EOFError, OSError):
        try:
            return max(0.0, (Path(path).stat().st_size - 44) / 88200.0)
        except OSError:
            return 0.0


def clip_seconds(path) -> float:
    return wav_seconds(path) if str(path).lower().endswith(".wav") else mp3_seconds(path)


def audio_path(d: Path, stem: str):
    """A recorded take (<stem>.wav) wins over the AI voice (<stem>.mp3). None when neither exists."""
    for ext in (".wav", ".mp3"):
        if (d / (stem + ext)).exists():
            return d / (stem + ext)
    return None


def audio_clips(folder: str, kind: str, shot_stems: list[str]) -> list[dict]:
    """Finished clips for the timeline: [{shot, stem, file, seconds}] in shot order; a second speaker (_p2) sorts after the first."""
    d = media_dir(folder) / (DIALOG if kind == DIALOG else FX)
    out = []
    seen = set()
    for p in (sorted(d.glob("*.wav")) + sorted(d.glob("*.mp3"))) if d.exists() else []:
        base = re.sub(r"_p\d+$", "", p.stem)
        if base in shot_stems and p.stem not in seen:                       # .wav is listed first, so a recorded take hides the AI take
            seen.add(p.stem)
            out.append({"shot": base, "stem": p.stem, "file": p, "seconds": clip_seconds(p)})
    out.sort(key=lambda c: (shot_stems.index(c["shot"]), c["stem"]))
    return out


def fmt_ms(sec: float) -> str:
    sec = int(round(sec))
    return f"{sec // 60}:{sec % 60:02d}"


def est_seconds(text: str, wpm: int = 150) -> float:
    """Spoken length of a snippet: words at `wpm`, plus a little for each delivery tag (pauses, laughs)."""
    body = TAG_RE.sub(" ", text)
    words = len(body.split())
    return words * 60.0 / max(60, wpm) + 0.3 * len(TAG_RE.findall(text))


def _is_speaker(inner: str) -> bool:
    letters = re.sub(r"[^A-Za-z]", "", inner)
    return bool(letters) and letters.isupper() and len(inner.split()) <= 4


def split_script(script: str) -> tuple[list[dict], list[str]]:
    """Shot 'Script:' text -> ([{speaker, text}], [stage directions]). A whole-line [NAME] is a speaker; a whole-line
    (parenthesis) or [lower case note] is a direction (kept for the sound-effect pass, never spoken)."""
    turns: list[dict] = []
    directions: list[str] = []
    speaker = ""
    for raw in (script or "").replace("\r", "").split("\n"):
        line = raw.strip()
        if not line:
            continue
        m = SPEAKER_LINE.match(line)
        if m:
            if _is_speaker(m.group(1)):
                speaker = m.group(1).strip().upper()
                continue
            directions.append(m.group(1).strip())
            continue
        pm = PAREN_LINE.match(line)
        if pm:
            directions.append(pm.group(1).strip())
            continue
        if turns and turns[-1]["speaker"] == speaker:
            turns[-1]["text"] += " " + line
        else:
            turns.append({"speaker": speaker, "text": line})
    return turns, directions


def _json_list(text: str):
    m = re.search(r"\[.*\]|\{.*\}", text, re.S)
    if not m:
        raise ValueError("no JSON in the reply")
    return json.loads(m.group(0))


def tags_only_changed(original: str, tagged: str) -> bool:
    """True if `tagged` is `original` with delivery tags added/changed and nothing else."""
    norm = lambda t: " ".join(TAG_RE.sub(" ", t).split()).lower()
    return norm(original) == norm(tagged)


# ---------------- AI passes (all optional; each falls back to plain text) ----------------
def video_context(client, script_text: str, series: str, log=print) -> str:
    fallback = " ".join(script_text.split())[:240]
    if client is None:
        return fallback
    prompt = ("TASK: VIDEO CONTEXT\nIn at most 60 words, describe this video script for a voice director: topic, audience, "
              "overall tone and pacing, and who speaks. Plain sentences, no lists, no quotes from the script.\n\nSCRIPT:\n" + script_text[:12000])
    try:
        text, _, _ = client.generate_text(prompt, system="You write brief, factual production notes.")
        out = " ".join(text.split())
        return out[:600] or fallback
    except GeminiError as e:
        if e.fatal:
            raise
        log(f"  could not summarise the video ({e.kind}); using the start of the script instead")
        return fallback


def add_tags(client, turns: list[dict], context: str, series: str, log=print, batch: int = 14) -> list[str]:
    """Delivery-tagged text for every turn (same order). Anything the AI changes beyond tags is rejected."""
    out = [t["text"] for t in turns]
    if client is None or not turns:
        return out
    for i in range(0, len(turns), batch):
        chunk = turns[i:i + batch]
        lines = "\n".join(f"[{i + k}] {t['speaker'] or 'NARRATOR'}: {t['text']}" for k, t in enumerate(chunk))
        prompt = ("TASK: DIALOG TAGS\nAdd inline delivery tags in square brackets, such as [whispers], [laughs], [sighs], [excited], "
                  "[serious], [pause], to the lines below for a text-to-speech voice.\nRULES: keep EVERY word exactly as written, in the "
                  "same order; only insert tags; use tags sparingly (most lines need none or one); the tags must describe how the line "
                  "sounds; keep the delivery consistent with the context.\n"
                  f"Script type: {series}\nContext: {context}\n\nLINES:\n{lines}\n\n"
                  'Return ONLY a JSON array like [{"id": 0, "text": "[calm] The line..."}].')
        try:
            text, _, _ = client.generate_text(prompt, system="You are a careful voice director. You never rewrite the script.")
            for item in _json_list(text):
                k = int(item["id"])
                if 0 <= k < len(turns) and tags_only_changed(turns[k]["text"], str(item["text"])):
                    out[k] = " ".join(str(item["text"]).split())
        except GeminiError as e:
            if e.fatal:
                raise
            log(f"  tag pass skipped for lines {i + 1}-{i + len(chunk)} ({e.kind}); those lines stay untagged")
        except (ValueError, KeyError, TypeError):
            log(f"  tag pass returned something unusable for lines {i + 1}-{i + len(chunk)}; those lines stay untagged")
    return out


def find_fx(client, shots: list[dict], context: str, log=print, batch: int = 10) -> dict[int, dict]:
    """{shot index in `shots`: {fx, seconds}} for the shots that really have a sound described or implied."""
    found: dict[int, dict] = {}
    if client is None:
        return found
    for i in range(0, len(shots), batch):
        chunk = shots[i:i + batch]
        lines = "\n".join(f"[{i + k}] SCRIPT: {s['script'][:700]}" for k, s in enumerate(chunk))
        prompt = ("TASK: SOUND EFFECTS\nFor each shot below, decide if the script describes or clearly implies a SOUND that is not speech "
                  "(a stage direction, an SFX note, a scene such as an airport, a phone ringing, a scream). If yes, write ONE short, concrete "
                  "prompt for a sound-effect generator: the sound, its character and the setting (for example: 'busy airport lounge, a loud "
                  "jet taking off outside, muffled crowd'). No speech and no music. Skip shots with nothing to hear.\n\n"
                  f"Context: {context}\n\nSHOTS:\n{lines}\n\n"
                  'Return ONLY a JSON array like [{"id": 0, "fx": "a phone rings with a retro bell, three rings, then a dial tone", "seconds": 8}]. '
                  "Leave out shots that have no sound effect.")
        try:
            text, _, _ = client.generate_text(prompt, system="You write sound-effect prompts. You never invent events that are not in the script.")
            for item in _json_list(text):
                k = int(item["id"])
                fx = " ".join(str(item.get("fx", "")).split())
                if 0 <= k < len(shots) and fx:
                    sec = float(item.get("seconds") or 0) or None
                    found[k] = {"fx": fx[:400], "seconds": max(1.0, min(30.0, sec)) if sec else None}
        except GeminiError as e:
            if e.fatal:
                raise
            log(f"  sound-effect pass skipped for shots {i + 1}-{i + len(chunk)} ({e.kind})")
        except (ValueError, KeyError, TypeError):
            log(f"  sound-effect pass returned something unusable for shots {i + 1}-{i + len(chunk)}")
    return found


# ---------------- text files ----------------
def _read_fields(p: Path) -> dict:
    """Header 'Key: value' lines, plus the block after the marker line ('Dialog:' / 'Sound effect:')."""
    text = p.read_text(encoding="utf-8-sig").replace("\r\n", "\n")
    head, _, body = text.partition("\n---\n")
    fields: dict[str, str] = {"_body": body.strip()}
    cur = None
    for ln in head.split("\n"):
        m = re.match(r"^([A-Za-z][A-Za-z ]{1,20}):\s*(.*)$", ln)
        if m and m.group(1).lower() in ("shot", "time", "speaker", "model", "duration", "context", "kind"):
            cur = m.group(1).lower()
            fields[cur] = m.group(2).strip()
        elif cur == "context" and ln.strip():
            fields[cur] += " " + ln.strip()
    return fields


def _header(kind: str, shot: dict, context: str, extra: list[str]) -> str:
    s, e = shot.get("start_tc", ""), shot.get("end_tc", "")
    lines = ["CAP-" + kind.upper(), f"Shot: {shot['stem']}", f"Time: {s} - {e}"] + extra + [f"Context: {context}"]
    return "\n".join(lines) + "\n---\n"


def parse_audio_text(folder: str, cfg: dict, *, dialog: bool = True, fx: bool = False, series: str = "general",
                     client=None, force: bool = False, tags: bool = True, log=print) -> dict:
    """Write the dialog/FX text files for every shot file in `folder` (a CAP_Media folder). Returns counts and the audio-length estimate."""
    media = media_dir(folder)
    shots = scan_folder(folder)
    if not shots:
        raise GeminiError("other", "No shot files here yet. Parse a script on the Script: Shotlist page first.")
    wpm = int(cfg.get("dialog_wpm", 150))
    proc = processed_dir(folder)
    proc.mkdir(parents=True, exist_ok=True)
    ctx_file = proc / "audio_context.txt"
    all_script = "\n\n".join(s["script"] for s in shots if s["script"])
    if ctx_file.exists() and not force:
        context = ctx_file.read_text(encoding="utf-8").strip()
    else:
        context = video_context(client if tags else None, all_script, series, log)
        ctx_file.write_text(context + "\n", encoding="utf-8")
    series_line = f"This is a {series} type script."
    context_full = f"{series_line} {context}".strip()
    res = {"dialog": {"files": 0, "kept": 0, "words": 0, "est_seconds": 0.0}, "fx": {"files": 0, "kept": 0, "est_seconds": 0.0}, "context": context_full}

    if dialog:
        d_dir = media / DIALOG
        d_dir.mkdir(parents=True, exist_ok=True)
        todo: list[tuple[dict, dict, str]] = []          # (shot, turn, file stem)
        for s in shots:
            turns, _ = split_script(s["script"])
            for n, t in enumerate(turns, 1):
                todo.append((s, t, s["stem"] if n == 1 else f"{s['stem']}_p{n}"))
        new = [(s, t, st) for s, t, st in todo if force or not (d_dir / f"{st}.txt").exists()]
        res["dialog"]["kept"] = len(todo) - len(new)
        log(f"Dialog: {len(todo)} speaker turns in {len(shots)} shots ({len(new)} new)")
        tagged = add_tags(client if tags else None, [t for _, t, _ in new], context_full, series, log)
        for (s, t, st), text in zip(new, tagged):
            body = _header("dialog", s, context_full, [f"Speaker: {t['speaker'] or 'NARRATOR'}", f"Model: {cfg.get('elevenlabs_model', 'eleven_v4')}",
                                                     f"Estimated audio: {fmt_ms(est_seconds(text, wpm))}"]) + "Dialog:\n" + text + "\n"
            (d_dir / f"{st}.txt").write_text(body, encoding="utf-8")
        for p in sorted(d_dir.glob("*.txt")):
            f = _read_fields(p)
            res["dialog"]["files"] += 1
            res["dialog"]["words"] += len(TAG_RE.sub(" ", f["_body"].replace("Dialog:", "", 1)).split())
            res["dialog"]["est_seconds"] += est_seconds(f["_body"].replace("Dialog:", "", 1), wpm)

    if fx:
        x_dir = media / FX
        x_dir.mkdir(parents=True, exist_ok=True)
        need = [s for s in shots if force or not (x_dir / f"{s['stem']}.txt").exists()]
        res["fx"]["kept"] = len(shots) - len(need)
        # a shot's stage directions are given to the AI as part of its script text
        enriched = []
        for s in need:
            _, dirs = split_script(s["script"])
            enriched.append({**s, "script": s["script"] + ("\n" + "\n".join(f"(direction: {d})" for d in dirs) if dirs else "")})
        found = find_fx(client if tags else None, enriched, context_full, log)
        for k, v in found.items():
            s = need[k]
            sec = v["seconds"] or 5.0
            (x_dir / f"{s['stem']}.txt").write_text(_header("fx", s, context_full, [f"Duration: {sec:g}"]) + "Sound effect:\n" + v["fx"] + "\n", encoding="utf-8")
        log(f"Sound effects: {len(found)} found in {len(need)} shots checked")
        for p in sorted(x_dir.glob("*.txt")):
            f = _read_fields(p)
            res["fx"]["files"] += 1
            try:
                res["fx"]["est_seconds"] += float(f.get("duration") or 5)
            except ValueError:
                res["fx"]["est_seconds"] += 5
    for k in ("dialog", "fx"):
        res[k]["est_seconds"] = round(res[k]["est_seconds"], 1)
        res[k]["est_text"] = fmt_ms(res[k]["est_seconds"])
    return res


# ---------------- audio ----------------
def load_voices(folder: str) -> dict:
    p = processed_dir(folder) / "audio_voices.json"
    try:
        return json.loads(p.read_text(encoding="utf-8")) if p.exists() else {}
    except (ValueError, OSError):
        return {}


def _merge_json(p: Path, upd: dict) -> None:
    try:
        cur = json.loads(p.read_text(encoding="utf-8")) if p.exists() else {}
    except (ValueError, OSError):
        cur = {}
    cur.update(upd)
    p.write_text(json.dumps(cur, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")


def list_audio(folder: str, kind: str) -> list[dict]:
    d = media_dir(folder) / (DIALOG if kind == DIALOG else FX)
    out = []
    for p in sorted(d.glob("*.txt")) if d.exists() else []:
        f = _read_fields(p)
        body = f["_body"].replace("Dialog:", "", 1).replace("Sound effect:", "", 1).strip()
        out.append({"stem": p.stem, "speaker": f.get("speaker", ""), "text": body, "time": f.get("time", ""), "duration": f.get("duration", ""),
                    "est": f.get("estimated audio", ""), "audio": audio_path(d, p.stem) is not None, "recorded": (d / f"{p.stem}.wav").exists(), "path": str(p)})
    return out


def run_audio(folder: str, cfg: dict, *, kind: str = DIALOG, only: list[str] | None = None, dry_run: bool = False,
              client=None, log=print) -> dict:
    d = media_dir(folder) / (DIALOG if kind == DIALOG else FX)
    items = list_audio(folder, kind)
    wpm = int(cfg.get("dialog_wpm", 150))
    if only:
        want = set(only)
        todo = [i for i in items if i["stem"] in want and not i.get("recorded")]      # a recorded .wav is never replaced by the AI voice
    else:
        todo = [i for i in items if not i["audio"]]
    est = sum(est_seconds(i["text"], wpm) for i in todo) if kind == DIALOG else sum(float(i["duration"] or 5) for i in todo)
    chars = sum(len(TAG_RE.sub("", i["text"])) for i in todo)
    summary = {"kind": kind, "files": len(todo), "skipped_existing": len(items) - len(todo) if not only else 0, "recorded": sum(1 for i in items if i.get("recorded")), "est_seconds": round(est, 1),
               "est_text": fmt_ms(est), "characters": chars, "results": [], "abort_reason": "", "dry_run": dry_run}
    if dry_run or not todo:
        return summary
    voices = load_voices(folder)
    default_voice = voices.get("default") or cfg.get("elevenlabs_voice_id", "")
    if kind == DIALOG and not default_voice and not any(voices.get(i["speaker"]) for i in todo):
        raise GeminiError("no_model", "No voice chosen yet. Pick one on the Settings page (Voices) or the Audio: Dialog page.")
    client = client or _make_client(cfg)
    streak = 0
    pace = 0.0 if getattr(client, "no_wait", False) else float(cfg.get("audio_seconds_between_requests", 0.5))
    for n, it in enumerate(todo, 1):
        rec = {"shot": it["stem"], "status": "", "error": ""}
        try:
            if kind == DIALOG:
                vid = voices.get(it["speaker"]) or default_voice
                if not vid:
                    raise GeminiError("no_model", f"No voice for speaker {it['speaker'] or 'NARRATOR'} and no default voice chosen.")
                log(f"[{n}/{len(todo)}] speaking {it['stem']} ({it['speaker'] or 'NARRATOR'})")
                data = client.speech(it["text"], vid, cfg.get("elevenlabs_model"))
                meta = {"voice_id": vid, "model": cfg.get("elevenlabs_model", "eleven_v4"), "characters": len(it["text"])}
            else:
                log(f"[{n}/{len(todo)}] sound effect {it['stem']}")
                data = client.sound(it["text"], float(it["duration"] or 0) or None)
                meta = {"prompt": it["text"][:200]}
            if len(data) < 800 or data[:1] in (b"{", b"<"):
                raise GeminiError("empty", "ElevenLabs returned something that is not audio. Nothing was saved for this clip; try again.")
            tmp = d / f"{it['stem']}.mp3.part"
            tmp.write_bytes(data)
            tmp.replace(d / f"{it['stem']}.mp3")                      # a half-written file can never be mistaken for a finished clip
            _merge_json(d / f"{it['stem']}.audio.json", {**meta, "kind": kind, "at": datetime.now(timezone.utc).isoformat(timespec="seconds"),
                                                           "seconds_est": round(len(data) / MP3_BYTES_PER_SEC, 1)})
            sc = d / f"{it['stem']}.score.json"
            if not sc.exists():
                sc.write_text(json.dumps({"rating": None, "used": None, "screen_time_sec": None, "notes": ""}, indent=2) + "\n", encoding="utf-8")
            rec["status"] = "generated"
            streak = 0
        except GeminiError as e:
            rec["status"], rec["error"] = "failed", f"{e.kind}: {e}"
            streak = streak + 1 if e.kind in ("rate_limit", "overloaded") else 0
            if streak >= 2 and not e.fatal:
                summary["abort_reason"] = f"{e.kind}: ElevenLabs is limiting requests right now. Finished clips are saved; press Generate again later and only the missing ones are made. {e}"
                summary["results"].append(rec)
                log("STOPPED: " + summary["abort_reason"])
                break
            if e.fatal:
                summary["abort_reason"] = f"{e.kind}: {e}"
                summary["results"].append(rec)
                log("STOPPED: " + summary["abort_reason"])
                break
        except OSError as e:
            rec["status"], rec["error"] = "failed", str(e)[:200]
        summary["results"].append(rec)
        if pace and n < len(todo):
            time.sleep(pace)
    summary["generated"] = sum(1 for r in summary["results"] if r["status"] == "generated")
    summary["failed"] = sum(1 for r in summary["results"] if r["status"] == "failed")
    return summary


def _make_client(cfg: dict):
    from .providers.elevenlabs import ElevenLabsClient
    return ElevenLabsClient(cfg)
