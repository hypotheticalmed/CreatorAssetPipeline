"""OpenAI: text (chat completions) and images (images/generations). base URL is configurable (`openai_base_url`)
so Azure-style or proxy gateways work, and so tests can point at a local mock server.
Model names and prices change often: leave the image model on "auto" or type the one your account lists."""
from __future__ import annotations

import base64
import re

from ..gemini_client import GeminiError
from .http import get_bytes, request_json, with_retry

DEFAULT_TEXT = "gpt-4.1-mini"
FALLBACK_IMAGE = "gpt-image-1"
IMAGE_SIZE = "1536x1024"          # widest size every gpt-image model accepts; cropped to 16:9 afterwards
QUALITIES = ("low", "medium", "high")


def _ver(name: str):
    return [int(x) for x in re.findall(r"\d+", name)] or [0]


def pick_image_model(ids: list[str]) -> str:
    """Newest non-mini gpt-image model the account lists; else a mini; else the long-standing gpt-image-1."""
    imgs = [i for i in ids if i.startswith("gpt-image")]
    full = sorted((i for i in imgs if "mini" not in i), key=_ver)
    if full:
        return full[-1]
    mini = sorted(imgs, key=_ver)
    return mini[-1] if mini else FALLBACK_IMAGE


class OpenAIClient:
    def __init__(self, cfg: dict, log=print):
        key = cfg.get("openai_api_key", "")
        if not key or key == "YOUR_KEY_HERE":
            raise GeminiError("auth", "No OpenAI API key. Add one in Settings (platform.openai.com > API keys).")
        self.key = key
        self.base = str(cfg.get("openai_base_url") or "https://api.openai.com/v1").rstrip("/")
        self.text_model = str(cfg.get("openai_text_model") or DEFAULT_TEXT).strip()
        if self.text_model.lower() == "auto":
            self.text_model = DEFAULT_TEXT
        self.image_model = str(cfg.get("openai_image_model") or "auto").strip()
        self.quality = str(cfg.get("image_quality") or "medium").lower()
        if self.quality not in QUALITIES:
            self.quality = "medium"
        self.max_retries = int(cfg.get("max_retries", 2))
        self.log = log

    def _headers(self) -> dict:
        return {"Authorization": f"Bearer {self.key}"}

    def list_models(self) -> list[str]:
        j = request_json("GET", f"{self.base}/models", self._headers(), provider="OpenAI")
        return sorted(m.get("id", "") for m in j.get("data", []) if m.get("id"))

    def resolve_image_model(self) -> str:
        if self.image_model.lower() in ("", "auto"):
            try:
                self.image_model = pick_image_model(self.list_models())
            except GeminiError as e:
                if e.kind == "auth":
                    raise
                self.image_model = FALLBACK_IMAGE
            self.log(f"  OpenAI image model (auto): {self.image_model}")
        return self.image_model

    def generate_text(self, prompt: str, system: str | None = None, google_search: bool = False):
        msgs = ([{"role": "system", "content": system}] if system else []) + [{"role": "user", "content": prompt}]
        body = {"model": self.text_model, "messages": msgs, "max_completion_tokens": 8192}
        j = with_retry(lambda: request_json("POST", f"{self.base}/chat/completions", self._headers(), body, "OpenAI"),
                       self.max_retries, self.log, f" ({self.text_model})")
        try:
            text = j["choices"][0]["message"]["content"] or ""
        except (KeyError, IndexError):
            text = ""
        if not text.strip():
            raise GeminiError("empty", "OpenAI returned no text.")
        u = j.get("usage", {})
        return text, {"prompt_tokens": u.get("prompt_tokens", 0), "output_tokens": u.get("completion_tokens", 0),
                      "model": j.get("model", self.text_model)}, j

    def generate_image(self, prompt: str, aspect: str = "16:9"):
        model = self.resolve_image_model()
        body = {"model": model, "prompt": prompt, "size": IMAGE_SIZE, "quality": self.quality, "n": 1}
        j = with_retry(lambda: request_json("POST", f"{self.base}/images/generations", self._headers(), body, "OpenAI", timeout=300),
                       self.max_retries, self.log, f" ({model})")
        items = j.get("data") or []
        if not items:
            raise GeminiError("empty", "OpenAI returned no image.")
        it = items[0]
        if it.get("b64_json"):
            return base64.b64decode(it["b64_json"]), {"model": model, "quality": self.quality}
        if it.get("url"):
            return get_bytes(it["url"]), {"model": model, "quality": self.quality}
        raise GeminiError("empty", "OpenAI image reply had neither b64_json nor url.")
