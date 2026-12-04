"""Anthropic Claude: TEXT ONLY (SVG generation, script planning, captions, fact-check).
Claude has no image generation, on any plan or API. generate_image refuses clearly; use OpenAI or Gemini for raster images.
A claude.ai subscription (Pro/Max/Team) is NOT an API key: API usage is billed separately in console.anthropic.com."""
from __future__ import annotations

from ..gemini_client import GeminiError
from .http import request_json, with_retry

DEFAULT_MODEL = "claude-sonnet-5-5"
API_VERSION = "2023-06-01"


class AnthropicClient:
    def __init__(self, cfg: dict, log=print):
        key = cfg.get("anthropic_api_key", "")
        if not key or key == "YOUR_KEY_HERE":
            raise GeminiError("auth", "No Anthropic API key. Add one in Settings (console.anthropic.com > API keys). A claude.ai subscription is not an API key.")
        self.key = key
        self.base = str(cfg.get("anthropic_base_url") or "https://api.anthropic.com").rstrip("/")
        self.text_model = str(cfg.get("anthropic_model") or DEFAULT_MODEL).strip()
        if self.text_model.lower() == "auto":
            self.text_model = DEFAULT_MODEL
        self.max_retries = int(cfg.get("max_retries", 2))
        self.max_tokens = int(cfg.get("max_output_tokens", 8192))
        self.log = log

    def _headers(self) -> dict:
        return {"x-api-key": self.key, "anthropic-version": API_VERSION}

    def list_models(self) -> list[str]:
        j = request_json("GET", f"{self.base}/v1/models?limit=100", self._headers(), provider="Anthropic")
        return [m.get("id", "") for m in j.get("data", []) if m.get("id")]

    def generate_text(self, prompt: str, system: str | None = None, google_search: bool = False):
        body = {"model": self.text_model, "max_tokens": self.max_tokens, "messages": [{"role": "user", "content": prompt}]}
        if system:
            body["system"] = system
        j = with_retry(lambda: request_json("POST", f"{self.base}/v1/messages", self._headers(), body, "Anthropic"),
                       self.max_retries, self.log, f" ({self.text_model})")
        text = "".join(b.get("text", "") for b in j.get("content", []) if b.get("type") == "text")
        if not text.strip():
            raise GeminiError("empty", "Claude returned no text (stop reason: %s)." % j.get("stop_reason"))
        u = j.get("usage", {})
        return text, {"prompt_tokens": u.get("input_tokens", 0), "output_tokens": u.get("output_tokens", 0),
                      "model": j.get("model", self.text_model)}, j

    def generate_image(self, prompt: str, aspect: str = "16:9"):
        raise GeminiError("no_model", "Claude cannot generate images. Choose OpenAI or Gemini as the image provider in Settings.")
