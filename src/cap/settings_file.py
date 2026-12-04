"""Mating DaVinci Resolve Fusion .setting files for text-style graphics.

For on-screen-text, lower-third, title-card, quote-card and callout shots the AI draws an SVG (that is what the gallery
shows). Resolve cannot import SVG, so beside it we write `<same name>.setting`: ONE Fusion MultiText node whose layers
are the SVG's own <text> elements (words, size, colour, bold/italic, position). No extra AI call; the words in the two
files are always identical. Drag the .setting onto a timeline, or install the whole set as Titles (see install_titles).

The .setting layout is copied from a MultiText node saved from a real Resolve install (3 layers: font, style, size, position,
text), see docs/MULTITEXT.md. Colour was checked against a second save with one layer set to red.
"""
from __future__ import annotations

import json
import re
import xml.etree.ElementTree as ET
from pathlib import Path

MARKER = "CAP-GENERATED"        # present in files we wrote; remove it from a file you edited by hand and CAP will never overwrite it

# ---- Resolve-specific constants (verify once in your Resolve; see docs/MULTITEXT.md) ----
JUSTIFY = {"left": -1, "center": 0, "right": 1}      # Text<N>.Justification (-1 seen in Resolve; 0/1 assumed)
DEFAULT_TYPES = ("on-screen-text", "lower-third", "title-card", "quote-card", "callout")
MAX_LAYERS = 12
BASELINE_TO_CENTRE = 0.33                              # Text+ centres the text box vertically; SVG y is the baseline
GENERIC = {"sans-serif": "Arial", "serif": "Times New Roman", "monospace": "Courier New", "system-ui": "Arial"}
ALIASES = {"helvetica": "Arial", "helvetica neue": "Arial", "segoe ui": "Arial", "georgia": "Georgia"}

NAMED = {"white": "ffffff", "black": "000000", "red": "ff0000", "green": "008000", "blue": "0000ff", "yellow": "ffff00",
         "gray": "808080", "grey": "808080", "orange": "ffa500", "silver": "c0c0c0", "lime": "00ff00", "cyan": "00ffff"}
INHERIT = ("fill", "font-size", "font-weight", "font-style", "font-family", "text-anchor", "text-transform")


def _local(tag: str) -> str:
    return tag.rsplit("}", 1)[-1]


def _num(v, default=0.0) -> float:
    m = re.match(r"\s*(-?\d*\.?\d+)", str(v or ""))
    return float(m.group(1)) if m else default


def _decls(s: str) -> dict:
    out = {}
    for part in (s or "").split(";"):
        if ":" in part:
            k, v = part.split(":", 1)
            out[k.strip().lower()] = v.strip()
    return out


def _css_rules(root) -> list[tuple[str, dict]]:
    rules = []
    for el in root.iter():
        if _local(el.tag) == "style" and el.text:
            for sel, body in re.findall(r"([^{}]+)\{([^}]*)\}", re.sub(r"/\*.*?\*/", "", el.text, flags=re.S)):
                for one in sel.split(","):
                    rules.append((one.strip(), _decls(body)))
    return rules


def _matches(sel: str, el) -> bool:
    classes = (el.get("class") or "").split()
    if sel.startswith("."):
        return sel[1:] in classes
    if sel.startswith("#"):
        return el.get("id") == sel[1:]
    return sel == _local(el.tag)


def _translate(s: str) -> tuple[float, float]:
    x = y = 0.0
    for m in re.finditer(r"translate\(\s*(-?[\d.]+)[ ,]*(-?[\d.]+)?\s*\)", s or ""):
        x += float(m.group(1))
        y += float(m.group(2) or 0)
    return x, y


def _style_of(el, inherited: dict, rules) -> dict:
    st = dict(inherited)
    for k in INHERIT:
        if el.get(k) is not None:
            st[k] = el.get(k)
    for sel, d in rules:
        if _matches(sel, el):
            st.update({k: v for k, v in d.items() if k in INHERIT})
    st.update({k: v for k, v in _decls(el.get("style", "")).items() if k in INHERIT})
    return st


def _colour(fill: str) -> tuple[float, float, float]:
    f = (fill or "").strip().lower()
    m = re.match(r"#([0-9a-f]{3}|[0-9a-f]{6})\b", f)
    if m:
        h = m.group(1)
        if len(h) == 3:
            h = "".join(c * 2 for c in h)
        return tuple(round(int(h[i:i + 2], 16) / 255, 4) for i in (0, 2, 4))
    m = re.match(r"rgb\(\s*(\d+)[ ,]+(\d+)[ ,]+(\d+)", f)
    if m:
        return tuple(round(min(255, int(g)) / 255, 4) for g in m.groups())
    if f in NAMED:
        return _colour("#" + NAMED[f])
    return (1.0, 1.0, 1.0)        # gradients / none / unknown: white, easy to recolour


def _font(family: str) -> str:
    for part in (family or "").split(","):
        name = part.strip().strip("'\"")
        if not name:
            continue
        low = name.lower()
        if low in GENERIC:
            return GENERIC[low]
        return ALIASES.get(low, name)
    return "Arial"


def _bold(w: str) -> bool:
    w = (w or "").strip().lower()
    return w in ("bold", "bolder") or (w.isdigit() and int(w) >= 600)


def text_width(text: str, size: float, bold: bool = False) -> float:
    """Rough rendered width in px (Arial-like). Fusion's Center is the middle of the text box, so a left-aligned SVG line
    needs its centre worked out from its width."""
    w = 0.0
    for ch in text:
        w += 0.28 if ch == " " else 0.68 if ch.isupper() else 0.56 if ch.isdigit() else 0.5
    return w * size * (1.07 if bold else 1.0)


def svg_text_layers(svg: str, width: float = 1920, height: float = 1080) -> list[dict]:
    """Every visible <text> (or positioned <tspan> line) in the SVG as a layer dict, top of the picture first."""
    root = ET.fromstring(svg)
    vb = (root.get("viewBox") or "").replace(",", " ").split()
    if len(vb) == 4:
        width, height = float(vb[2]) or width, float(vb[3]) or height
    rules = _css_rules(root)
    raw: list[dict] = []

    def emit(text, x, y, st):
        text = " ".join((text or "").split())
        if not text or st.get("fill", "").strip().lower() == "none":
            return
        if st.get("text-transform", "").lower() == "uppercase":
            text = text.upper()
        size = _num(st.get("font-size"), 32)
        if "em" in str(st.get("font-size", "")):
            size *= 16
        raw.append({"text": text, "x": x, "y": y, "size": size, "colour": _colour(st.get("fill", "#ffffff")),
                    "bold": _bold(st.get("font-weight")), "italic": "italic" in (st.get("font-style") or "").lower()
                    or "oblique" in (st.get("font-style") or "").lower(),
                    "font": _font(st.get("font-family")), "anchor": (st.get("text-anchor") or "start").lower()})

    def walk(el, inherited, ox, oy):
        st = _style_of(el, inherited, rules)
        tx, ty = _translate(el.get("transform"))
        ox, oy = ox + tx, oy + ty
        name = _local(el.tag)
        if name in ("defs", "style", "clipPath", "mask", "title", "desc", "metadata"):
            return
        if name == "text":
            x, y = _num(el.get("x")) + ox, _num(el.get("y")) + oy
            tspans = [c for c in el if _local(c.tag) == "tspan"]
            placed = [t for t in tspans if t.get("y") is not None or t.get("dy") is not None]
            if placed:
                cy = y
                for t in tspans:
                    tst = _style_of(t, st, rules)
                    tsize = _num(tst.get("font-size"), 32)
                    if t.get("y") is not None:
                        cy = _num(t.get("y")) + oy
                    elif t.get("dy") is not None:
                        dy = str(t.get("dy"))
                        cy += _num(dy) * (tsize if "em" in dy else 1)
                    emit("".join(t.itertext()), (_num(t.get("x")) + ox) if t.get("x") is not None else x, cy, tst)
            else:
                emit("".join(el.itertext()), x, y, st)
            return
        for c in el:
            walk(c, st, ox, oy)

    walk(root, {}, 0.0, 0.0)
    raw = raw[:MAX_LAYERS * 3]
    raw.sort(key=lambda r: (round(r["y"]), r["x"]))
    layers = []
    for r in raw[:MAX_LAYERS]:
        w = text_width(r["text"], r["size"], r["bold"])
        left = r["x"] - w / 2 if r["anchor"] == "middle" else r["x"] - w if r["anchor"] == "end" else r["x"]
        layers.append({**r, "width": round(w, 1), "size_n": round(r["size"] / height, 4), "cx": round((left + w / 2) / width, 4),
                       "cy": round(1 - (r["y"] - BASELINE_TO_CENTRE * r["size"]) / height, 4)})
    return layers


def _lua(s: str) -> str:
    return '"' + s.replace("\\", "\\\\").replace('"', '\\"').replace("\r", "").replace("\n", "\\n") + '"'


def _tool_name(stem: str) -> str:
    n = re.sub(r"[^A-Za-z0-9_]", "_", stem)
    return n if n[:1].isalpha() else "CAP_" + n


_DEFAULT_ROWS = [(105, None), (106, None), (1300, 1), (1000, None), (1003, None), (1001, None), (1004, None), (1005, None),
                 (1100, 1), (112, None), (113, None), (107, None), (108, 1), (114, 1), (111, None), (115, None), (1002, None)]


def _num_row(code: int, v: float, extra: str = "") -> str:
    """Fusion omits Value when it is 0: { 2403, 0, 0 } is 0, { 2402, 0, 0, Value = 0.3333 } is a third."""
    return f"{{ {code}, 0, 0{extra}" + (f", Value = {v:g}" if v else "") + " }"


def _base_array(pad: str, font: str, style: str, size: float, colour=(1.0, 1.0, 1.0)) -> str:
    """The Array of Text<N>.CharacterLevelStylingBase, rows in the order Resolve writes them (100 font, 109 style, 102 size).
    Colour lives HERE too: 2401/2402/2403/2404 = red/green/blue/alpha of the first fill (seen in a Resolve save with a red layer)."""
    r, g, b = colour
    rows = ["{ 1002, 0, 0 }", _num_row(2000, 1), _num_row(2401, r), _num_row(2402, g), _num_row(2403, b), _num_row(2404, 1),
            "{ 2000, 0, 0, Index = 1 }", "{ 2401, 0, 0, Index = 1, Value = 1 }", "{ 2402, 0, 0, Index = 1 }", "{ 2403, 0, 0, Index = 1 }",
            "{ 2404, 0, 0, Index = 1, Value = 1 }", "{ 2000, 0, 0, Index = 2 }", "{ 2401, 0, 0, Index = 2 }", "{ 2402, 0, 0, Index = 2 }",
            "{ 2403, 0, 0, Index = 2 }", "{ 2404, 0, 0, Index = 2, Value = 1 }",
            f"{{ 100, 0, 0, String = {_lua(font)} }}", f"{{ 109, 0, 0, String = {_lua(style)} }}", f"{{ 102, 0, 0, Value = {size} }}"]
    rows += [f"{{ {c}, 0, 0" + (f", Value = {v}" if v else "") + " }" for c, v in _DEFAULT_ROWS if c != 1002]
    return f"{pad}Array = {{\n" + ",\n".join(f"{pad}\t{r}" for r in rows) + f"\n{pad}}},"


def build_setting(layers: list[dict], stem: str = "", *, seconds: float = 5, fps: float = 24, width=1920, height=1080) -> str:
    """One MultiText node + MediaOut, laid out like a real Resolve save. `stem` is only used for the comment."""
    frames = max(1, int(round(seconds * fps)) - 1)
    n = len(layers)
    order = ",\n".join(f"\t\t\t\t\t\t\t[{i}] = {i + 1}" for i in range(n))
    L = [f"{{ -- {MARKER}: delete this word to stop CAP overwriting this file ({stem})",
         "\tTools = ordered() {",
         "\t\tTemplate = MultiText {",
         "\t\t\tCtrlWZoom = false,",
         "\t\t\tInputs = {",
         "\t\t\t\tGlobalIn = Input { Value = 0, },",
         f"\t\t\t\tGlobalOut = Input {{ Value = {frames}, }},",
         f"\t\t\t\tWidth = Input {{ Value = {int(width)}, }},",
         f"\t\t\t\tHeight = Input {{ Value = {int(height)}, }},",
         "\t\t\t\tUseFrameFormatSettings = Input { Value = 1, },",
         "\t\t\t\tTextOrder = Input { Value = ScriptVal { {",
         order,
         "\t\t\t\t\t\t} }, },",
         "\t\t\t\tTableIndices = Input { Value = ScriptVal { }, },",
         "\t\t\t\tGlobalTransformation = Input { Value = Matrix { RefTime = 0, ToRef = { [0] = 1, -0, 0, -0, -0, 1, -0, 0, 0, -0, 1, -0, -0, 0, -0, 1 } }, },",
         "\t\t\t\tGlobalTransformationAspectRatio = Input { Value = Matrix { RefTime = 0, ToRef = { [0] = 1, 0, 0, 0, 0, 1, 0, 0, 0, 0, 1, 0, 0, 0, 0, 1 } }, },"]
    for i, T in enumerate(layers, 1):
        style = "Bold Italic" if T["bold"] and T["italic"] else "Bold" if T["bold"] else "Italic" if T["italic"] else "Regular"
        just = JUSTIFY["center" if T["anchor"] == "middle" else "right" if T["anchor"] == "end" else "left"]
        r, g, b = T["colour"]
        p = f"[\"Text{i}."
        L += [f'\t\t\t\t{p}CharacterLevelStylingBase"] = Input {{',
              "\t\t\t\t\tValue = StyledText {",
              _base_array("\t\t\t\t\t\t", T["font"], style, T["size_n"], T["colour"]),
              '\t\t\t\t\t\tValue = ""',
              "\t\t\t\t\t},",
              "\t\t\t\t},",
              f'\t\t\t\t{p}CharacterLevelStyling"] = Input {{\n\t\t\t\t\tValue = StyledText {{\n\t\t\t\t\t\tValue = ""\n\t\t\t\t\t}},\n\t\t\t\t}},',
              f'\t\t\t\t{p}Center"] = Input {{ Value = {{ {T["cx"]}, {T["cy"]} }}, }},',
              f'\t\t\t\t{p}FillNest"] = Input {{ Value = 1, }},',
              f'\t\t\t\t{p}StyledText"] = Input {{ Value = {_lua(T["text"])}, }},',
              f'\t\t\t\t{p}Size"] = Input {{ Value = {T["size_n"]}, }},',
              f'\t\t\t\t{p}Font"] = Input {{ Value = {_lua(T["font"])}, }},',
              f'\t\t\t\t{p}Style"] = Input {{ Value = {_lua(style)}, }},',
              f'\t\t\t\t{p}Justification"] = Input {{ Value = {just}, }},',
              f'\t\t\t\t{p}Red1"] = Input {{ Value = {r}, }},',          # same colour as the array rows above (Resolve writes both)
              f'\t\t\t\t{p}Green1"] = Input {{ Value = {g}, }},',
              f'\t\t\t\t{p}Blue1"] = Input {{ Value = {b}, }},',
              f'\t\t\t\t{p}IndentDecrease"] = Input {{ Disabled = true, }},',
              f'\t\t\t\t{p}ManualFontKerning"] = Input {{\n\t\t\t\t\tValue = StyledText {{\n\t\t\t\t\t\tValue = ""\n\t\t\t\t\t}},\n\t\t\t\t}},',
              f'\t\t\t\t{p}ManualFontPlacement"] = Input {{\n\t\t\t\t\tValue = StyledText {{\n\t\t\t\t\t\tValue = ""\n\t\t\t\t\t}},\n\t\t\t\t}},']
    L[-1] = L[-1].rstrip(",")
    L += ["\t\t\t},",
          "\t\t\tViewInfo = OperatorInfo { Pos = { 219.333, 49.5 } },",
          "\t\t},",
          "\t\tOutput = MediaOut {",
          "\t\t\tInputs = {",
          '\t\t\t\tIndex = Input { Value = "0", },',
          '\t\t\t\tInput = Input { SourceOp = "Template", Source = "Output", },',
          "\t\t\t},",
          "\t\t\tViewInfo = OperatorInfo { Pos = { 440, 49.5 } },",
          "\t\t}",
          "\t},",
          '\tActiveTool = "Template"',
          "}", ""]
    return "\n".join(L)


def _types(cfg: dict | None) -> set[str]:
    return set((cfg or {}).get("setting_types") or DEFAULT_TYPES)


def eligible(visual_type: str, cfg: dict | None = None) -> bool:
    return (visual_type or "").lower() in _types(cfg)


def write_mate(svg_path: Path, cfg: dict | None = None, *, force: bool = False) -> Path | None:
    """Write <svg stem>.setting beside the SVG. Returns the path, or None when nothing was (or should be) written."""
    svg_path = Path(svg_path)
    target = svg_path.with_suffix(".setting")
    cfg = cfg or {}
    if target.exists() and not force:
        try:
            if MARKER not in target.read_text(encoding="utf-8", errors="replace")[:200]:
                return None                                   # edited by hand: never touch it
        except OSError:
            return None
    try:
        svg = svg_path.read_text(encoding="utf-8")
        if "FALLBACK CARD" in svg:
            return None
        layers = svg_text_layers(svg)
    except (OSError, ET.ParseError):
        return None
    if not layers:
        return None
    target.write_text(build_setting(layers, svg_path.stem, seconds=float(cfg.get("setting_seconds", 5)),
                                    fps=float(cfg.get("setting_fps", 24))), encoding="utf-8")
    return target


def make_for_folder(folder: str | Path, cfg: dict | None = None, *, force: bool = False, log=print) -> dict:
    """Make a mate for every eligible SVG in the folder (uses each shot's .meta.json for its visual type)."""
    folder = Path(folder)
    made, kept, skipped = [], [], []
    for svg in sorted(folder.glob("*.svg")):
        mp = svg.with_suffix(".meta.json")
        try:
            meta = json.loads(mp.read_text(encoding="utf-8-sig")) if mp.exists() else {}
        except (OSError, ValueError):
            meta = {}
        if meta.get("placeholder") or not eligible(meta.get("visual_type", ""), cfg):
            skipped.append(svg.name)
            continue
        out = write_mate(svg, cfg, force=force)
        (made if out else kept).append(svg.stem)
    if made:
        log(f"  wrote {len(made)} Resolve .setting file(s) (MultiText) beside the SVGs")
    return {"made": made, "kept": kept, "skipped": len(skipped)}


def titles_dir(platform: str | None = None, home: str | None = None, appdata: str | None = None) -> Path:
    """Where Resolve looks for user Titles on each OS."""
    import os
    import sys
    plat = platform or sys.platform
    h = Path(home or Path.home())
    if plat.startswith("win"):
        base = Path(appdata or os.environ.get("APPDATA") or h / "AppData" / "Roaming")
        return base / "Blackmagic Design" / "DaVinci Resolve" / "Support" / "Fusion" / "Templates" / "Edit" / "Titles"
    if plat == "darwin":
        return h / "Library" / "Application Support" / "Blackmagic Design" / "DaVinci Resolve" / "Fusion" / "Templates" / "Edit" / "Titles"
    return h / ".local" / "share" / "DaVinciResolve" / "Fusion" / "Templates" / "Edit" / "Titles"
