"""Spoken-words-only captions for subtitle.srt.

Pass 1 (always, no AI): strip markdown (** __ ` #), remove [bracketed visual cues] and [SPEAKER] tags, drop whole lines that
are production notes (SFX:, MUSIC:, ON SCREEN:, ...), strip speaker prefixes (HOST: / Narrator: / names used as labels).
Pass 2 (optional, one AI call per ~40 shots): the model decides what is actually spoken and what is context for the editor.
The AI may only DELETE words. Anything it adds, rewords or reorders is rejected and pass 1's text is kept.
"""
from __future__ import annotations

import json
import re
import textwrap
import time

ROLES = r"host|guest|narrator|voice[- ]?over|vo|speaker\s*\d*|interviewer|interviewee|presenter|announcer|reporter|man|woman"
_CUE_LINE = re.compile(r"^\s*(?:sfx|sound|music|on[- ]?screen(?: text)?|text|graphic|visual|b[- ]?roll|cut to|fade(?: in| out)?|title|super|lower third|note|direction|camera|vfx)\s*:", re.I)
_ROLE_PREFIX = re.compile(rf"^\s*(?:{ROLES})\s*(?:\((?:v\.?o\.?|o\.?s\.?|o\.?c\.?|cont'?d)\))?\s*:\s*", re.I)
_TAG_CANDIDATE = re.compile(r"^\s*([A-Z][A-Z0-9 ._'&/-]{1,24}?)\s*:\s+\S")


def find_speaker_tags(scripts: list[str]) -> set[str]:
    """ALL-CAPS labels used as speaker prefixes at least twice (so 'CBD: what is it' is not mistaken for a speaker)."""
    count: dict[str, int] = {}
    for sc in scripts:
        for ln in sc.splitlines():
            m = _TAG_CANDIDATE.match(ln)
            if m:
                count[m.group(1).strip()] = count.get(m.group(1).strip(), 0) + 1
    return {t for t, n in count.items() if n >= 2}


def spoken_text(script: str, tags: set[str] | None = None, keep_speaker: bool = False) -> str:
    t = re.sub(r"\[[^\]]*\]", " ", script)                      # [HOST], [visual cue], even across lines
    t = t.replace("[", " ").replace("]", " ")                   # stray bracket left behind
    t = re.sub(r"```.*?```", " ", t, flags=re.S)
    t = re.sub(r"(\*\*|__)(.+?)\1", r"\2", t)
    t = t.replace("**", "").replace("__", "").replace("`", "")
    t = re.sub(r"(?<![\w*])\*(?!\s)(.+?)(?<!\s)\*(?![\w*])", r"\1", t)
    t = re.sub(r"(?<![\w_])_(?!\s)(.+?)(?<!\s)_(?![\w_])", r"\1", t)
    out = []
    for ln in t.splitlines():
        ln = re.sub(r"^\s{0,3}#{1,6}\s*", "", ln).strip()
        ln = re.sub(r"^\s*(?:[-*+]|\d+[.)])\s+", "", ln)
        if not ln or _CUE_LINE.match(ln) or re.fullmatch(r"\(.*\)", ln):
            continue
        if not keep_speaker:
            ln = _ROLE_PREFIX.sub("", ln)
            for tag in tags or ():
                if ln.upper().startswith(tag + ":"):
                    ln = ln[len(tag) + 1:]
                    break
        ln = re.sub(r"\s+", " ", ln).strip().strip("“”\"").strip()
        if ln:
            out.append(ln)
    return "\n".join(out)


def wrap_caption(text: str, width: int = 42) -> str:
    return "\n".join(l for ln in text.splitlines() for l in (textwrap.wrap(ln, width) or [""]))


def _words(s: str) -> list[str]:
    return re.findall(r"[\w'’]+", s.lower())


def only_deletes(original: str, candidate: str) -> bool:
    """True if every word of candidate appears in original in the same order (the AI removed words but changed nothing)."""
    o, i = _words(original), 0
    for w in _words(candidate):
        while i < len(o) and o[i] != w:
            i += 1
        if i == len(o):
            return False
        i += 1
    return True


AI_SYSTEM = ("You prepare caption text for a video editor. Each numbered item is text cut from a script for ONE shot. "
             "Return ONLY the words a person says aloud on camera or in voice-over. Delete: visual or camera cues, on-screen text instructions, "
             "music or sound cues, stage directions, speaker labels, section notes, citations like [1], and anything addressed to the editor. "
             "Keep the spoken words exactly as written. Never add, reword or reorder anything. If nothing in an item is spoken, return an empty string. "
             'Reply with JSON only, no markdown fences: {"1": "spoken words", "2": ""}')


def ai_filter(items: dict[int, str], client, *, log=print, pause: float = 0.0, chunk: int = 40) -> dict[int, str]:
    """items: {shot number: pass-1 text}. Returns {shot number: cleaned text} for the items the AI improved (only-deletes verified)."""
    out: dict[int, str] = {}
    keys = sorted(items)
    for c in range(0, len(keys), chunk):
        part = keys[c:c + chunk]
        if c and pause:
            time.sleep(pause)
        prompt = "ITEMS:\n" + "\n".join(f"[{k}] {items[k]!r}" for k in part)
        try:
            text, _u, _ = client.generate_text(prompt, system=AI_SYSTEM)
            t = re.sub(r"^```(?:json)?\s*|\s*```$", "", text.strip(), flags=re.I)
            data = json.loads(t[t.find("{"):t.rfind("}") + 1])
        except Exception as exc:  # network, quota, bad JSON: the caller keeps pass 1
            log(f"  Caption AI check skipped for shots {part[0]}-{part[-1]} ({type(exc).__name__}); using the rule-based cleanup.")
            continue
        for k in part:
            v = data.get(str(k))
            if isinstance(v, str) and only_deletes(items[k], v):
                out[k] = re.sub(r"[ \t]+", " ", v).strip()
    return out
