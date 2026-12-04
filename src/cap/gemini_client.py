"""Thin wrapper around the google-genai SDK. Everything Gemini-specific lives here so a
future provider (OpenAI, Stability, Freepik...) is a sibling file with the same two methods:

    generate_text(prompt, system=None)  -> (text, usage_dict, raw_response)
    generate_image(prompt, aspect)      -> (png_or_jpeg_bytes, usage_dict)

Reliability (v0.2): Google sometimes answers "503 UNAVAILABLE: this model is experiencing high demand".
That is temporary and says nothing about your key. It is retried with growing waits, then the
lighter fallback model(s) in config "fallback_text_models" are tried before the call is given up on.
"""
from __future__ import annotations

from . import models as modeldb

import random
import re
import time

RETRYABLE = {"rate_limit", "overloaded"}


class GeminiError(Exception):
    """kind: quota_zero | quota_daily | rate_limit | overloaded | auth | model_gone | no_model | safety | empty | other"""

    def __init__(self, kind: str, message: str, retry_after: float | None = None):
        super().__init__(message)
        self.kind = kind
        self.retry_after = retry_after      # seconds Google asked us to wait, if it said

    @property
    def fatal(self) -> bool:
        return self.kind in {"quota_zero", "quota_daily", "auth", "no_model"}

    @property
    def transient(self) -> bool:
        return self.kind in RETRYABLE


def classify(exc: Exception) -> GeminiError:
    msg = str(exc)
    low = msg.lower()
    if "limit: 0" in low:
        return GeminiError("quota_zero", "This model has no quota on your plan (limit: 0). "
                           "Native image generation is not on the free tier; enable billing or use SVG types only.")
    if re.search(r"\b404\b", low) or "no longer available" in low or "not_found" in low or "is not found for api" in low:
        return GeminiError("model_gone", "Google says this model is retired or not available to your account. " + msg[:300])
    if "429" in low or "resource_exhausted" in low or ("rate" in low and "limit" in low):
        if re.search(r"per ?day|daily", low):
            return GeminiError("quota_daily", "This model's free quota for today is used up (it resets daily). " + msg[:160])
        m = re.search(r"retrydelay['\"]?\s*[:=]\s*['\"]?(\d+(?:\.\d+)?)s|retry in (\d+(?:\.\d+)?)s", low)
        wait = float(m.group(1) or m.group(2)) if m else None
        return GeminiError("rate_limit", "Rate limit reached (too many requests per minute). " + msg[:200], retry_after=wait)
    if re.search(r"\b(500|502|503|504)\b", low) or any(t in low for t in ("unavailable", "overloaded", "high demand", "deadline exceeded", "internal error")):
        return GeminiError("overloaded", "Gemini is busy right now (temporary, not a problem with your key): " + msg[:200])
    if any(t in low for t in ("api key", "api_key_invalid", "permission_denied")) or re.search(r"\b40[13]\b", low):
        return GeminiError("auth", "API key rejected or lacks permission. Check config/config.json or the key saved in the app.")
    if "safety" in low or "blocked" in low or "prohibited" in low:
        return GeminiError("safety", msg[:300])
    return GeminiError("other", msg[:300])


class GeminiClient:
    def __init__(self, cfg: dict, log=print):
        if not cfg.get("has_key"):
            raise GeminiError("auth", "No API key. Set GEMINI_API_KEY, or copy config/config.example.json to config/config.json and paste your key.")
        from google import genai  # lazy: keeps offline commands usable without the SDK
        from google.genai import types
        self._genai, self._types = genai, types
        self.client = genai.Client(api_key=cfg["gemini_api_key"])
        self.api_key = cfg["gemini_api_key"]
        self.auto_text = str(cfg.get("text_model", "auto")).strip().lower() in ("", "auto")
        self.auto_image = str(cfg.get("image_model", "auto")).strip().lower() in ("", "auto")
        # "auto" = the model that last worked (model_cache.json), else the best one Google lists for this key
        self.text_model = (modeldb.cached_text_model() or "") if self.auto_text else cfg["text_model"]
        self.image_model = (modeldb.cached_image_model() or "gemini-2.5-flash-image") if self.auto_image else cfg["image_model"]
        c = modeldb.load_cache()
        if not self.auto_text and self.text_model in c.get("gone", []) and c.get("chosen_text"):
            self.text_model = c["chosen_text"]      # your configured model was already found retired; skip straight to the one that worked
        self.fallback_models = [m for m in cfg.get("fallback_text_models", []) if m and m != self.text_model]
        self.max_retries = int(cfg.get("max_retries", 2))
        self.log = log
        self._sleep = time.sleep

    @property
    def exhausted(self) -> set:
        """Models whose free quota for today is used up; skipped for the rest of the run."""
        return self.__dict__.setdefault("_exhausted", set())

    # -- retry wrapper ---------------------------------------------------------------
    def _with_retry(self, fn, retries=None, label=""):
        retries = self.max_retries if retries is None else retries
        delay = 6.0
        for attempt in range(retries + 1):
            try:
                return fn()
            except GeminiError:
                raise
            except Exception as exc:  # SDK raises several exception types
                err = classify(exc)
                if not err.transient or attempt == retries:
                    raise err from exc
                wait = min(max(err.retry_after + 1, 3), 45) if err.retry_after else delay + random.uniform(0, 2)
                what = "rate limit" if err.kind == "rate_limit" else "busy"
                self.log(f"  Gemini {what}{label}, retrying in {wait:.0f}s (attempt {attempt + 1} of {retries})")
                self._sleep(wait)
                delay = min(delay * 2, 30)

    @staticmethod
    def _usage(resp) -> dict:
        u = getattr(resp, "usage_metadata", None)
        if not u:
            return {}
        return {"prompt_tokens": getattr(u, "prompt_token_count", None),
                "output_tokens": getattr(u, "candidates_token_count", None)}

    # -- public ----------------------------------------------------------------------
    def generate_text(self, prompt: str, system: str | None = None, google_search: bool = False):
        types = self._types
        kwargs = {}
        if system:
            kwargs["system_instruction"] = system
        if google_search:
            kwargs["tools"] = [types.Tool(google_search=types.GoogleSearch())]
        cfg = types.GenerateContentConfig(**kwargs)

        queue = [m for m in [self.text_model] + self.fallback_models if m and m not in self.exhausted]
        discovered = False
        if not queue:                      # auto mode, nothing cached yet: ask Google
            queue, discovered = self._discover_text([]), True
            if not queue:
                raise GeminiError("no_model", self._no_model_msg())
        tried: list[str] = []
        permanent = False       # True once a model was found retired: only then is the replacement worth remembering
        last: GeminiError | None = None
        while queue and len(tried) < 8:
            model = queue.pop(0)
            if model in tried:
                continue
            tried.append(model)

            def call(m=model):
                return self.client.models.generate_content(model=m, contents=prompt, config=cfg)
            try:
                resp = self._with_retry(call, retries=self.max_retries if len(tried) == 1 else 1, label=f" ({model})")
            except GeminiError as err:
                last = err
                if err.kind == "model_gone":
                    permanent = True
                    self.log(f"  {model}: retired or not available to your key ({_reason(err)})")
                    modeldb.save_cache(gone=sorted(set(modeldb.load_cache().get("gone", [])) | {model}))
                    sug = modeldb.suggest_from_message(str(err))
                    extra = [sug] if sug and sug not in tried else []
                    if not discovered:
                        discovered = True
                        self.log("  asking Google which models your key can use...")
                        extra += self._discover_text(tried)
                    queue = list(dict.fromkeys(extra + queue))
                    if queue:
                        self.log(f"  trying {queue[0]}")
                    continue
                if err.kind == "quota_daily":
                    self.exhausted.add(model)
                    self.log(f"  {model}: today's free quota is used up; skipping it for this run")
                if err.kind in RETRYABLE or err.kind == "quota_daily":
                    if not queue and not discovered:      # nothing else lined up: ask Google for the next best models
                        discovered = True
                        queue = [m for m in self._discover_text(tried) if m not in self.exhausted][:2]
                    if queue:
                        self.log(f"  {model} " + ("busy" if err.kind in RETRYABLE else "out of quota") + f" ({_reason(err)}); trying {queue[0]}")
                        continue
                raise
            text = getattr(resp, "text", None)
            if not text:
                raise GeminiError("empty", "Model returned no text (possibly blocked by safety filters).")
            first_try = not self.text_model
            if model != self.text_model and (permanent or first_try):
                self.log(f"  now using {model} (remembered for next time)")
                self.text_model = model
                modeldb.save_cache(chosen_text=model)
            elif model != tried[0]:
                self.log(f"  answered by {model} this time (your usual model was busy)")
            elif self.auto_text:
                modeldb.save_cache(chosen_text=model)
            usage = self._usage(resp)
            usage["model"] = model
            return text, usage, resp
        if last is not None and last.kind == "quota_daily":
            raise GeminiError("quota_daily", "Today's free quota is used up on every model tried (" + ", ".join(tried) +
                              "). It resets daily; check aistudio.google.com/rate-limit. Finished shots are kept.")
        if last is not None and last.kind == "model_gone":
            raise GeminiError("no_model", self._no_model_msg(tried))
        raise last or GeminiError("other", "No model available")

    def _discover_text(self, exclude: list[str]) -> list[str]:
        found = modeldb.discover(self.api_key, refresh=True)
        return [m["name"] for m in found["text"] if m["name"] not in exclude][:6]

    @staticmethod
    def _no_model_msg(tried=()) -> str:
        t = f" Tried: {', '.join(tried)}." if tried else ""
        return ("No Gemini text model worked for your key." + t +
                " Run `py run_cap.py models --probe` to see what Google offers you, or pick one in the app: Settings > Gemini model.")

    def generate_image(self, prompt: str, aspect: str = "16:9"):
        types = self._types

        def call():
            try:
                cfg = types.GenerateContentConfig(
                    response_modalities=["IMAGE"],
                    image_config=types.ImageConfig(aspect_ratio=aspect),
                )
            except Exception:  # older SDK without image_config
                cfg = types.GenerateContentConfig(response_modalities=["IMAGE"])
            return self.client.models.generate_content(model=self.image_model, contents=prompt, config=cfg)

        try:
            resp = self._with_retry(call, label=f" ({self.image_model})")
        except GeminiError as err:
            if err.kind != "model_gone":
                raise
            self.log(f"  {self.image_model}: retired or not available to your key ({_reason(err)})")
            resp = None
            for cand in [m["name"] for m in modeldb.discover(self.api_key, refresh=True)["image"] if m["name"] != self.image_model][:3]:
                self.image_model = cand
                self.log(f"  trying {cand}")
                try:
                    resp = self._with_retry(call, label=f" ({cand})")
                    modeldb.save_cache(chosen_image=cand)
                    break
                except GeminiError as e2:
                    if e2.kind != "model_gone":
                        raise
            if resp is None:
                raise GeminiError("no_model", "No Gemini image model worked for your key. Turn images off (SVG only) or pick another in Settings.")
        for cand in (getattr(resp, "candidates", None) or []):
            content = getattr(cand, "content", None)
            for part in (getattr(content, "parts", None) or []):
                inline = getattr(part, "inline_data", None)
                if inline and getattr(inline, "data", None):
                    usage = self._usage(resp)
                    usage["model"] = self.image_model
                    return inline.data, usage
        raise GeminiError("empty", "No image in response (usually a safety block or a text-only reply).")


def _reason(err: Exception) -> str:
    """One short readable line from Google's error text."""
    m = re.search(r"'message':\s*'([^']{10,160})", str(err))
    return (m.group(1) if m else str(err))[:120].strip()
