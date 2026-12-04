"""Provider registry and factory.

  provider        -> who writes text (SVG, script planning, captions): gemini | anthropic | openai
  image_provider  -> who makes raster images: gemini | openai   (Claude cannot generate images)

get_client(cfg) returns ONE object with generate_text / generate_image, routing each to its provider lazily,
so the pipeline never needs to know which provider it is talking to.
Adding a provider = one client class meeting providers/base.py + one REGISTRY line + contract tests.
"""
from __future__ import annotations

from .base import CAPABILITIES, ERROR_KINDS, ProviderNotAvailable

REGISTRY = {
    "gemini": {"label": "Google Gemini", "implemented": True, "capabilities": ("text", "image", "search", "list_models"),
               "key_env": "GEMINI_API_KEY", "cfg_key": "gemini_api_key", "key_url": "https://aistudio.google.com/apikey"},
    "anthropic": {"label": "Anthropic Claude", "implemented": True, "capabilities": ("text", "list_models"),
                  "key_env": "ANTHROPIC_API_KEY", "cfg_key": "anthropic_api_key", "key_url": "https://console.anthropic.com/"},
    "openai": {"label": "OpenAI", "implemented": True, "capabilities": ("text", "image", "list_models"),
               "key_env": "OPENAI_API_KEY", "cfg_key": "openai_api_key", "key_url": "https://platform.openai.com/api-keys"},
    "elevenlabs": {"label": "ElevenLabs", "implemented": True, "capabilities": ("audio", "voices"),
                   "key_env": "ELEVENLABS_API_KEY", "cfg_key": "elevenlabs_api_key", "key_url": "https://elevenlabs.io/app/settings/api-keys"},
}


def available(capability: str | None = None) -> list[str]:
    """Text/image providers. ElevenLabs (audio only) is listed only when asked for the 'audio' capability."""
    return [k for k, v in REGISTRY.items() if v["implemented"] and (capability in v["capabilities"] if capability else "text" in v["capabilities"] or "image" in v["capabilities"])]


def has_key(cfg: dict, name: str) -> bool:
    info = REGISTRY.get(name)
    k = cfg.get(info["cfg_key"], "") if info else ""
    return bool(k) and k != "YOUR_KEY_HERE"


def _build(name: str, cfg: dict, capability: str):
    name = str(name or "gemini").strip().lower() or "gemini"
    info = REGISTRY.get(name)
    if info is None:
        raise ProviderNotAvailable(f"Unknown provider '{name}'. Available: {', '.join(available())}.")
    if not info["implemented"]:
        raise ProviderNotAvailable(f"{info['label']} is not available in this version.")
    if capability not in info["capabilities"]:
        raise ProviderNotAvailable(f"{info['label']} cannot do {capability}. Choose one of: {', '.join(available(capability))}.")
    if name == "gemini":
        from ..gemini_client import GeminiClient
        return GeminiClient({**cfg, "has_key": has_key(cfg, "gemini")})
    if name == "anthropic":
        from .anthropic import AnthropicClient
        return AnthropicClient(cfg)
    from .openai import OpenAIClient
    return OpenAIClient(cfg)


class Router:
    """Lazy text + image routing. A missing image key never breaks a text-only run, and vice versa."""

    no_wait = False

    def __init__(self, cfg: dict):
        self.cfg = cfg
        self._text = self._image = None
        # fail early and clearly if the image provider can never work (e.g. Claude)
        ip = str(cfg.get("image_provider") or "gemini").lower()
        if ip in REGISTRY and "image" not in REGISTRY[ip]["capabilities"]:
            self.bad_image = f"{REGISTRY[ip]['label']} cannot generate images. Choose OpenAI or Gemini as the image provider."
        else:
            self.bad_image = ""

    @property
    def text(self):
        if self._text is None:
            self._text = _build(self.cfg.get("provider"), self.cfg, "text")
        return self._text

    @property
    def image(self):
        if self.bad_image:
            raise ProviderNotAvailable(self.bad_image)
        if self._image is None:
            ip = str(self.cfg.get("image_provider") or "gemini").lower()
            tp = str(self.cfg.get("provider") or "gemini").lower()
            self._image = self.text if (ip == tp and self._text is not None) else _build(ip, self.cfg, "image")
        return self._image

    def generate_text(self, prompt, system=None, google_search=False):
        return self.text.generate_text(prompt, system=system, google_search=google_search)

    def generate_image(self, prompt, aspect="16:9"):
        return self.image.generate_image(prompt, aspect)

    def __getattr__(self, name):       # e.g. no_wait, text_model for logging
        if name.startswith("_") or name in ("cfg", "bad_image"):
            raise AttributeError(name)
        return getattr(self.text, name)


def get_client(cfg: dict):
    # validate the TEXT provider name now so mistakes surface immediately
    _build_check = str(cfg.get("provider", "gemini")).strip().lower() or "gemini"
    if _build_check not in REGISTRY:
        raise ProviderNotAvailable(f"Unknown provider '{_build_check}'. Available: {', '.join(available())}.")
    if "text" not in REGISTRY[_build_check]["capabilities"]:
        raise ProviderNotAvailable(f"{REGISTRY[_build_check]['label']} cannot write text here.")
    return Router(cfg)
