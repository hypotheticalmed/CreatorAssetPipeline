"""Brand context for generation (Python port of the TypeScript module; same card, same switch).

The long dossier / onboarding documents are NEVER read at runtime. They are distilled once into
config/brand/brand_card.json (about 470 tokens always-on + about 100 per asset type and series).

ON/OFF ("fresh" mode), highest priority first:
  1. explicit argument            (CLI --brand on|off)
  2. env CAP_BRAND_CONTEXT = on|off|1|0|true|false|yes|no   (the desktop app sets this)
  3. project_style.json -> "brand_context": {"enabled": true|false}
  4. default: on
When OFF nothing from the card is sent and fresh_style() strips the visual-style keys, so a run is
based only on the shot's own prompt plus technical output settings.
"""
from __future__ import annotations

import json
import os
from pathlib import Path

from .config import config_dir

OFF = {"off", "0", "false", "no"}
ON = {"on", "1", "true", "yes"}
TECHNICAL_STYLE_KEYS = ["target_resolution", "fps", "timeline_start_tc", "preferred_image_formats"]
_cache: dict[str, tuple[float, dict | None]] = {}


def brand_enabled(style: dict | None = None, env: dict | None = None, enabled: bool | None = None) -> bool:
    if isinstance(enabled, bool):
        return enabled
    v = ((env if env is not None else os.environ).get("CAP_BRAND_CONTEXT") or "").strip().lower()
    if v in OFF:
        return False
    if v in ON:
        return True
    bc = (style or {}).get("brand_context") or {}
    return bc.get("enabled", True) is not False


def fresh_style(style: dict, enabled: bool) -> dict:
    """Fresh mode keeps only technical output settings."""
    if enabled:
        return style
    return {k: style[k] for k in TECHNICAL_STYLE_KEYS if k in style}


def card_path(env: dict | None = None) -> Path:
    e = env if env is not None else os.environ
    if e.get("CAP_BRAND_CARD"):
        return Path(e["CAP_BRAND_CARD"])
    return config_dir() / "brand" / "brand_card.json"


def _valid(c) -> bool:
    return isinstance(c, dict) and isinstance(c.get("core"), dict) and isinstance(c["core"].get("identity"), str) \
        and isinstance(c["core"].get("rules"), list)


def load_card(env: dict | None = None) -> tuple[dict | None, bool]:
    """(card, invalid). Never raises; cached by file time so edits are picked up without a restart."""
    p = card_path(env)
    if not p.exists():
        return None, False
    mtime = p.stat().st_mtime
    hit = _cache.get(str(p))
    if hit and hit[0] == mtime:
        return hit[1], hit[1] is None
    try:
        card = json.loads(p.read_text(encoding="utf-8-sig"))
        card = card if _valid(card) else None
    except (OSError, ValueError):
        card = None
    _cache[str(p)] = (mtime, card)
    return card, card is None


def estimate_tokens(s: str) -> int:
    return -(-len(s) // 4)


def list_series(env: dict | None = None) -> list[dict]:
    card, _ = load_card(env)
    return [{"id": k, "label": v.get("label", k)} for k, v in ((card or {}).get("by_series") or {}).items()]


def build_brand_context(visual_type: str | None = None, series: str | None = None, *, style: dict | None = None,
                        env: dict | None = None, enabled: bool | None = None, max_chars: int = 3200) -> dict:
    e = env if env is not None else os.environ

    def empty(reason, warnings=None):
        return {"enabled": False, "text": "", "tokens": 0, "modules": [], "card_version": None, "reason": reason, "warnings": warnings or []}

    if not brand_enabled(style, e, enabled):
        return empty("disabled")
    card, invalid = load_card(e)
    if not card:
        return empty("invalid-card" if invalid else "no-card", ["brand_card.json is not valid" if invalid else "brand_card.json not found"])

    warnings: list[str] = []
    modules = ["core"]
    core = card["core"]
    pal = ", ".join(f"{k.replace('_', ' ')} {v}" for k, v in (core.get("palette") or {}).items())
    lines = [f"BRAND CONTEXT ({card.get('name', 'brand')}). Follow unless the shot prompt explicitly overrides.",
             f"Identity: {core['identity']}"]
    if pal:
        lines.append(f"Palette: {pal}.")
    lines += [f"Look: {core.get('look', '')}", "Rules:"] + [f"- {r}" for r in core["rules"]]

    t = (visual_type or "").strip().lower().replace(" ", "-").replace("_", "-")
    key = (card.get("aliases") or {}).get(t, t)
    if t and key in (card.get("by_type") or {}):
        lines.append(f"[{key}] {card['by_type'][key]}")
        modules.append(f"type:{key}")

    sid = (series if series is not None else e.get("CAP_BRAND_SERIES", "")).strip()
    if sid and sid != "none":
        s = (card.get("by_series") or {}).get(sid)
        if s:
            lines.append(f"[series: {s.get('label', sid)}] {s.get('text', '')}")
            modules.append(f"series:{sid}")
        else:
            warnings.append(f'unknown series "{sid}" ignored')

    text = "\n".join(lines)
    if len(text) > max_chars:
        warnings.append(f"brand context was {len(text)} chars, trimmed to {max_chars}; shorten brand_card.json")
        text = text[:max_chars]
    return {"enabled": True, "text": text, "tokens": estimate_tokens(text), "modules": modules,
            "card_version": card.get("version"), "reason": None, "warnings": warnings}


def describe_for_sidecar(ctx: dict) -> dict:
    return {"enabled": ctx["enabled"], "version": ctx["card_version"], "modules": ctx["modules"],
            "tokens": ctx["tokens"], "reason": ctx.get("reason")}


def resolve_guidance(style: dict | None = None, env: dict | None = None):
    if not brand_enabled(style, env):
        return None
    card, _ = load_card(env)
    return (card or {}).get("resolve")
