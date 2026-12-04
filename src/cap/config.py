"""Config loading.

Where config lives (first match wins):
  1. env CAP_WORKSPACE      -> <that folder>/config        (set by the desktop app)
  2. installed exe (frozen)  -> <folder of the exe>/config
  3. source checkout         -> <project root>/config

Key precedence: GEMINI_API_KEY env var, then config/config.json. Nothing here ever prints the key.
Models: "auto" asks Google which models your key can use (cap models). Env overrides (used by the desktop app): CAP_IMAGE_GENERATION=1, CAP_TEXT_MODEL, CAP_IMAGE_MODEL, CAP_FALLBACK_MODELS=a,b
"""
from __future__ import annotations

import json
import os
import sys
from pathlib import Path


def _root() -> Path:
    if os.environ.get("CAP_WORKSPACE"):
        return Path(os.environ["CAP_WORKSPACE"])
    if getattr(sys, "frozen", False):
        return Path(sys.executable).parent
    return Path(__file__).resolve().parents[2]


ROOT = _root()


def config_dir() -> Path:
    return _root() / "config"


CONFIG_DIR = config_dir()

DEFAULTS = {
    "provider": "gemini",             # who writes text/SVG: gemini | anthropic | openai
    "image_provider": "gemini",       # who makes raster images: gemini | openai (Claude cannot make images)
    "anthropic_model": "claude-sonnet-5-5",
    "openai_text_model": "gpt-4.1-mini",
    "openai_image_model": "auto",     # "auto" = newest gpt-image model your account lists
    "image_quality": "medium",        # OpenAI images: low | medium | high (drives cost)
    "elevenlabs_model": "eleven_v4",   # audio tags like [whispers] need eleven_v4 (or eleven_v3)
    "elevenlabs_output_format": "mp3_44100_128",
    "stretch_to_audio": False,        # export: make each shot as long as its recorded dialog (picture follows voice)
    "dialog_wpm": 150,                # speaking pace used ONLY to estimate how many minutes of audio a run makes
    "image_cost_usd": None,           # your own per-image price; overrides the built-in price table
    "text_model": "auto",            # "auto" = the model that last worked, else the best one Google lists for your key
    "image_model": "auto",            # Nano Banana: "auto" = the image model that last worked, else Google's list (paid quota needed)
    "fallback_text_models": [],
    "image_generation_enabled": False,
    "cost_per_image_usd": 0.039,
    "generate_every_shot": True,      # stock-footage / photo / video shots get a placeholder SVG instead of being skipped
    "max_retries": 2,
    "seconds_between_requests": 7,
}


def _load(name: str) -> dict:
    p = config_dir() / name
    if not p.exists():
        return {}
    return json.loads(p.read_text(encoding="utf-8-sig"))


def _truthy(v: str) -> bool:
    return v.strip().lower() in {"1", "true", "yes", "on"}


def load_config() -> dict:
    cfg = {**DEFAULTS, **_load("config.json")}
    env = os.environ
    if env.get("GEMINI_API_KEY"):
        cfg["gemini_api_key"] = env["GEMINI_API_KEY"]
    for envname, field in (("ANTHROPIC_API_KEY", "anthropic_api_key"), ("ELEVENLABS_API_KEY", "elevenlabs_api_key"), ("CAP_ELEVENLABS_MODEL", "elevenlabs_model"), ("ELEVENLABS_BASE_URL", "elevenlabs_base_url"), ("OPENAI_API_KEY", "openai_api_key"),
                           ("CAP_IMAGE_PROVIDER", "image_provider"), ("CAP_ANTHROPIC_MODEL", "anthropic_model"),
                           ("CAP_OPENAI_TEXT_MODEL", "openai_text_model"), ("CAP_OPENAI_IMAGE_MODEL", "openai_image_model"),
                           ("CAP_IMAGE_QUALITY", "image_quality"), ("OPENAI_BASE_URL", "openai_base_url"),
                           ("ANTHROPIC_BASE_URL", "anthropic_base_url")):
        if env.get(envname):
            cfg[field] = env[envname].strip()
    if env.get("CAP_IMAGE_COST_USD"):
        cfg["image_cost_usd"] = float(env["CAP_IMAGE_COST_USD"])
    if env.get("CAP_IMAGE_GENERATION"):
        cfg["image_generation_enabled"] = _truthy(env["CAP_IMAGE_GENERATION"])
    if env.get("CAP_TEXT_MODEL"):
        cfg["text_model"] = env["CAP_TEXT_MODEL"].strip()
    if env.get("CAP_IMAGE_MODEL"):
        cfg["image_model"] = env["CAP_IMAGE_MODEL"].strip()
    if env.get("CAP_STRETCH_AUDIO"):
        cfg["stretch_to_audio"] = _truthy(env["CAP_STRETCH_AUDIO"])
    if env.get("CAP_GENERATE_EVERY_SHOT"):
        cfg["generate_every_shot"] = _truthy(env["CAP_GENERATE_EVERY_SHOT"])
    if env.get("CAP_PROVIDER"):
        cfg["provider"] = env["CAP_PROVIDER"]
    if env.get("CAP_MAX_RETRIES"):
        cfg["max_retries"] = int(env["CAP_MAX_RETRIES"])
    if env.get("CAP_SECONDS_BETWEEN_REQUESTS"):
        cfg["seconds_between_requests"] = float(env["CAP_SECONDS_BETWEEN_REQUESTS"])
    if env.get("CAP_FALLBACK_MODELS") is not None:
        cfg["fallback_text_models"] = [m.strip() for m in env["CAP_FALLBACK_MODELS"].split(",") if m.strip()]
    from .providers import has_key
    cfg["has_key"] = has_key(cfg, str(cfg.get("provider", "gemini")).lower())          # key for the TEXT provider
    cfg["has_image_key"] = has_key(cfg, str(cfg.get("image_provider", "gemini")).lower())
    return cfg


def load_style() -> dict:
    return _load("project_style.json")


def load_approved_sources() -> dict:
    return _load("approved_sources.json")
