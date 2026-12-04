"""Turn a parsed shot into an asset. Two generators: raster image (paid Gemini image model)
and editable SVG (Gemini text model, works on the free tier)."""
from __future__ import annotations

import io
import re
import xml.etree.ElementTree as ET

SVG_SYSTEM = """You are a motion-graphics designer producing EDITABLE vector starting points for a video editor.
Return ONLY one complete SVG document. No markdown fences, no commentary.
Rules:
- viewBox="0 0 1920 1080", width="1920" height="1080".
- All words must be real <text> elements (never paths), so the editor can retype them.
- Group logical parts with <g id="..."> using descriptive ids (title, subtitle, bar-1, headline, source-line).
- Use only system-safe font stacks (font-family="Arial, Helvetica, sans-serif"). No external fonts, images, scripts or links.
- Generic branding only. No real logos or real publication names.
- NEVER invent statistics, dates or quotes. If a number is not given, use an obvious placeholder such as "XX%" or "[SOURCE]".
- Clean, restrained, documentary look. Avoid gradients-and-glow clichés."""


MOTION_RE = re.compile(
    r",?\s*\b\d+[- ]seconds?(?: duration)?\b"
    r"|,?\s*\b(?:steady|slight)?\s*(?:handheld|tripod)(?: camera)?(?: movement| shot)?\b"
    r"|,?\s*\b(?:smooth|slow|slight|gentle|steady)?\s*(?:drone|camera|dolly|crane|gimbal)\s+(?:movement|motion|move|shot)(?:\s+(?:tracking|moving|pushing|panning|pulling)\s+\w+)?"
    r"|,?\s*\b(?:slow\s+)?(?:tracking shot|pan(?:ning)?\s+(?:left|right|across)|zoom(?:ing)?\s+(?:in|out)|dolly\s+(?:in|out))\b",
    re.I)


def clean_motion(prompt: str) -> str:
    """Prompts written for video carry durations/camera moves that mean nothing in a still."""
    return re.sub(r"\s{2,}", " ", MOTION_RE.sub("", prompt)).strip(" ,")


def style_block(style: dict) -> str:
    return " ".join(x for x in (style.get("style_suffix", ""), style.get("negative_notes", "")) if x)


def build_image_prompt(shot: dict, style: dict) -> str:
    parts = [clean_motion(shot["prompt"])]
    if shot.get("style"):
        parts.append("Visual style: " + shot["style"].strip())
    parts.append(style_block(style))
    parts.append("Single still frame, 16:9 widescreen composition.")
    return "\n".join(p for p in parts if p)


def build_svg_prompt(shot: dict, style: dict) -> str:
    parts = [f"Visual type: {shot['visual_type']}", "Brief: " + clean_motion(shot["prompt"])]
    if shot.get("placeholder"):
        parts.append(
            "PLACEHOLDER FRAME: this shot will be filled later with real footage, a photo or generated video. "
            "Draw ONE clean, flat-vector still of the key frame described in the Brief (subject, setting, mood and light shown "
            "with shapes and the brand palette). Keep it simple, uncluttered and easy to edit. Do not add any text unless the Brief "
            "quotes it, and do not add captions, labels or watermarks.")
    if shot.get("script"):
        parts.append("Narration this graphic accompanies:\n" + shot["script"].strip())
    if shot.get("facts"):
        parts.append("Verified facts you may use:\n" + shot["facts"].strip())
    if shot.get("style"):
        parts.append("Style: " + shot["style"].strip())
    parts.append("Overall channel look: " + style_block(style))
    return "\n\n".join(parts)


class SvgInvalid(ValueError):
    """The model's SVG could not be used (not well-formed XML, no <svg>, or unsafe). The run goes on; see pipeline."""


def repair_svg(svg: str) -> str:
    """Fix the usual model slips: bare & (R&D), stray control characters."""
    svg = re.sub(r"[\x00-\x08\x0b\x0c\x0e-\x1f]", "", svg)
    return re.sub(r"&(?!(?:amp|lt|gt|quot|apos|#\d+|#x[0-9a-fA-F]+);)", "&amp;", svg)


def extract_svg(text: str) -> str:
    m = re.search(r"<svg\b.*?</svg>", text, re.S | re.I)
    if not m:
        raise SvgInvalid("no <svg> element found in model output")
    svg = m.group(0)
    try:
        ET.fromstring(svg)
    except ET.ParseError:
        svg = repair_svg(svg)
        try:
            ET.fromstring(svg)
        except ET.ParseError as exc:
            raise SvgInvalid(f"model SVG is not well-formed XML ({exc})") from exc
    if re.search(r"<script|xlink:href=\"http|href=\"http", svg, re.I):
        raise SvgInvalid("SVG contains script or external link; rejected")
    return svg


def fallback_svg(title: str, brief: str) -> str:
    """Last resort when the model twice returns unusable SVG: a plain, valid, editable card so the shot is never empty."""
    from textwrap import wrap
    from xml.sax.saxutils import escape
    lines = wrap(clean_motion(brief) or title, 62)[:7]
    texts = "".join(
        f'<text x="96" y="{360 + i * 56}" font-family="Arial, Helvetica, sans-serif" font-size="36" fill="#d8dde6">{escape(ln)}</text>'
        for i, ln in enumerate(lines))
    return ('<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 1920 1080" width="1920" height="1080">'
            '<rect id="background" width="1920" height="1080" fill="#2b303a"/>'
            f'<g id="title"><text x="96" y="200" font-family="Arial, Helvetica, sans-serif" font-size="56" fill="#ffffff">{escape(title[:60])}</text></g>'
            '<text id="note" x="96" y="270" font-family="Arial, Helvetica, sans-serif" font-size="28" fill="#9aa3b2">FALLBACK CARD: the AI drawing could not be used; replace this</text>'
            f'<g id="brief">{texts}</g></svg>')


def to_png(data: bytes, target_resolution: str | None = None) -> bytes:
    from PIL import Image
    img = Image.open(io.BytesIO(data))
    img.load()
    if target_resolution:
        w, h = (int(x) for x in target_resolution.lower().split("x"))
        img = img.convert("RGB").resize((w, h), Image.LANCZOS)  # NOTE: upscaling adds pixels, not detail
    buf = io.BytesIO()
    img.save(buf, format="PNG")
    return buf.getvalue()
