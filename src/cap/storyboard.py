"""One self-contained, printable storyboard sheet: CAP_Processed/storyboard.html.

Each shot shows its picture, time, visual type, the spoken words, the recorded dialog (with a player) and sound effect, and a small
checklist you can tick. Open it in any browser; Print > Save as PDF to share it. Pictures and audio are linked from where they are
(relative paths), so keep the file inside the project folder. It never changes any other file."""
from __future__ import annotations

import os
from html import escape
from pathlib import Path
from urllib.parse import quote

from . import dialog as _dlg
from .filenames import output_path
from .layout import export_dir_for, media_dir, processed_dir
from .parser import scan_folder
from .resolve_meta import _media_file, _ranges
from .timecode import sec_to_hms

CSS = """
body{font:14px/1.45 system-ui,Segoe UI,Arial,sans-serif;margin:0;background:#f4f5f7;color:#1c2330}
header{padding:18px 28px;background:#12202f;color:#fff}header h1{margin:0 0 4px;font-size:22px}header p{margin:0;opacity:.8}
.stats{display:flex;gap:10px;flex-wrap:wrap;padding:14px 28px}.stat{background:#fff;border:1px solid #dde1e7;border-radius:10px;padding:8px 14px}
.stat b{display:block;font-size:20px}.tools{padding:0 28px 10px}button{font:inherit;padding:6px 14px;border-radius:8px;border:1px solid #9aa4b2;background:#fff;cursor:pointer}
.grid{display:grid;grid-template-columns:repeat(auto-fill,minmax(360px,1fr));gap:14px;padding:6px 28px 40px}
.card{background:#fff;border:1px solid #dde1e7;border-radius:12px;overflow:hidden;break-inside:avoid;display:flex;flex-direction:column}
.pic{background:#0e141b;aspect-ratio:16/9;display:flex;align-items:center;justify-content:center;color:#7d8896}.pic img{width:100%;height:100%;object-fit:contain}
.body{padding:10px 14px;display:flex;flex-direction:column;gap:6px}.row{display:flex;justify-content:space-between;gap:8px;align-items:baseline}
.tc{font-variant-numeric:tabular-nums;font-weight:600}.badge{font-size:11px;padding:2px 8px;border-radius:99px;background:#e8edf3}
.badge.image{background:#d6e6ff}.badge.svg{background:#d9f3dc}.badge.none{background:#fff1c2}
.why{color:#5a6573;font-size:13px}.say{border-left:3px solid #119b15;padding-left:8px;white-space:pre-wrap}audio{width:100%;height:32px}
.fx{color:#8a5a00;font-size:13px}.check{display:flex;gap:14px;flex-wrap:wrap;font-size:12px;color:#4a5563;border-top:1px solid #eef0f3;padding-top:6px}
@media print{body{background:#fff}.tools,audio{display:none}.grid{grid-template-columns:repeat(2,1fr);padding:0 8px}header{background:#fff;color:#000;border-bottom:2px solid #000}.card{border-color:#999}}
"""


def _rel(target: Path, start: Path) -> str:
    try:
        r = os.path.relpath(target, start)
    except ValueError:                                         # different drive on Windows: fall back to a file link
        return Path(target).resolve().as_uri()
    return quote(r.replace("\\", "/"), safe="/:")


def build(folder: str, out_dir=None, export_dir=None, stretch: bool = False, fps: int = 30) -> Path:
    shots = scan_folder(folder)
    if not shots:
        raise ValueError("No shot files found.")
    ex = Path(export_dir) if export_dir else export_dir_for(Path(folder))
    ex.mkdir(parents=True, exist_ok=True)
    rng = _ranges(shots)
    stems = [s["stem"] for s in shots]
    d_all = _dlg.audio_clips(folder, "dialog", stems)
    if stretch and d_all:
        from .resolve_meta import _stretch
        rng, _ = _stretch(rng, stems, d_all)
    d_by, f_by = {}, {}
    for c in d_all:
        d_by.setdefault(c["shot"], []).append(c)
    for c in _dlg.audio_clips(folder, "fx", stems):
        f_by.setdefault(c["shot"], []).append(c)
    texts = {}
    for kind, key in (("dialog", "d"), ("fx", "f")):
        for it in _dlg.list_audio(folder, kind):
            texts[(key, it["stem"])] = it["text"]
    pics = spoken = 0
    cards = []
    for s, (a, b) in zip(shots, rng):
        img = _media_file(s, None, out_dir)
        if img is None:
            p = output_path(s["source_path"], "svg", out_dir)
            img = p if p.exists() else None
        pics += bool(img)
        d, f = d_by.get(s["stem"], []), f_by.get(s["stem"], [])
        spoken += sum(c["seconds"] for c in d)
        pic = f'<img loading="lazy" src="{escape(_rel(img, ex))}" alt="">' if img else "no picture yet"
        say = "".join(f'<div class="say">{escape(texts.get(("d", c["stem"]), ""))}</div><audio controls preload="none" src="{escape(_rel(c["file"], ex))}"></audio>' for c in d)
        fxh = "".join(f'<div class="fx">Sound: {escape(texts.get(("f", c["stem"]), ""))}</div><audio controls preload="none" src="{escape(_rel(c["file"], ex))}"></audio>' for c in f)
        if not d:
            line = " ".join((s.get("script") or "").split())
            say = f'<div class="say">{escape(line[:400])}</div>' if line else ""
        cards.append(
            f'<div class="card"><div class="pic">{pic}</div><div class="body">'
            f'<div class="row"><span class="tc">{escape(s["stem"][:3])} &nbsp; {sec_to_hms(a)} &ndash; {sec_to_hms(b)}</span><span class="badge {escape(s["strategy"])}">{escape(s["visual_type"])}</span></div>'
            f'<div class="why">{escape(s["why"] or "")}</div>{say}{fxh}'
            f'<div class="check"><label><input type="checkbox"> picture OK</label><label><input type="checkbox"> footage sourced</label><label><input type="checkbox"> audio OK</label></div>'
            f'</div></div>')
    total = rng[-1][1] if rng else 0
    stat = lambda n, t: f'<div class="stat"><b>{n}</b>{t}</div>'
    n_d = sum(len(v) for v in d_by.values())
    n_f = sum(len(v) for v in f_by.values())
    name = processed_dir(folder).parent.name
    html = (f'<!doctype html><html><head><meta charset="utf-8"><title>Storyboard: {escape(name)}</title><style>{CSS}</style></head><body>'
            f'<header><h1>Storyboard: {escape(name)}</h1><p>Made by Creator Asset Pipeline. Pictures and audio are linked from this project folder.</p></header>'
            f'<div class="stats">{stat(len(shots), "shots")}{stat(sec_to_hms(total), "planned length")}{stat(f"{pics}/{len(shots)}", "with a picture")}'
            f'{stat(n_d, "dialog clips")}{stat(_dlg.fmt_ms(spoken), "spoken (min:sec)")}{stat(n_f, "sound effects")}</div>'
            '<div class="tools"><button onclick="window.print()">Print / Save as PDF</button></div>'
            f'<div class="grid">{"".join(cards)}</div></body></html>')
    out = ex / "storyboard.html"
    out.write_text(html, encoding="utf-8")
    return out
