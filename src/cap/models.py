"""Live Gemini model discovery, so a retired model never needs a software update.

What this does (plain REST, no SDK needed, so it also works for `cap models` before anything else):
  * list_models()   asks Google which models your key can see (GET /v1beta/models)
  * rank_text() / rank_image()   stable before preview, then Flash-Lite, Flash, Pro (best free-tier allowance first), newest first
  * probe()         one tiny real call; the ONLY honest way to learn if a model works for you on the free tier
                    (the model list cannot tell free from paid)
  * cache           config/model_cache.json remembers the model that last worked

Test hook: env CAP_GEMINI_BASE points the REST calls at a local mock server.
"""
from __future__ import annotations

import json
import os
import re
import time
import urllib.error
import urllib.request
from datetime import datetime, timezone

from .config import config_dir

DEFAULT_BASE = "https://generativelanguage.googleapis.com"
CACHE_NAME = "model_cache.json"
CACHE_MAX_AGE_SEC = 24 * 3600

# models that accept generateContent but are not usable for plain text/SVG generation here
_NOT_TEXT = ("embedding", "aqa", "tts", "audio", "live", "imagen", "veo", "robotics", "computer-use",
             "learnlm", "gemma", "image", "vision", "transcribe", "native")


def base_url() -> str:
    return os.environ.get("CAP_GEMINI_BASE", DEFAULT_BASE).rstrip("/")


def short(name: str) -> str:
    return name[7:] if name.startswith("models/") else name


# --- REST ---------------------------------------------------------------------------------
def _request(url: str, key: str, body: dict | None = None, timeout: int = 30):
    data = json.dumps(body).encode("utf-8") if body is not None else None
    req = urllib.request.Request(url, data=data, method="POST" if body is not None else "GET",
                                 headers={"x-goog-api-key": key, "Content-Type": "application/json"})
    try:
        with urllib.request.urlopen(req, timeout=timeout) as r:
            return r.status, r.read().decode("utf-8", "replace")
    except urllib.error.HTTPError as e:
        return e.code, e.read().decode("utf-8", "replace")
    except (urllib.error.URLError, TimeoutError, OSError) as e:
        return 0, f"network error: {getattr(e, 'reason', e)}"


def list_models(key: str) -> list[dict]:
    """All models that support generateContent. Raises RuntimeError with a plain message on failure."""
    out, token = [], ""
    for _ in range(10):  # page guard
        url = f"{base_url()}/v1beta/models?pageSize=200" + (f"&pageToken={token}" if token else "")
        code, body = _request(url, key)
        if code != 200:
            if code == 0:
                raise RuntimeError(body)
            if code in (400, 401, 403):
                raise RuntimeError(f"Google rejected the key while listing models (HTTP {code}).")
            raise RuntimeError(f"Google could not list models (HTTP {code}).")
        data = json.loads(body)
        for m in data.get("models", []):
            if "generateContent" in (m.get("supportedGenerationMethods") or []):
                out.append({"name": short(m.get("name", "")), "displayName": m.get("displayName", ""),
                            "description": (m.get("description") or "")[:200]})
        token = data.get("nextPageToken") or ""
        if not token:
            break
    return out


def probe(key: str, model: str) -> dict:
    """One tiny generateContent call. status: ok | no_quota | rate_limit | gone | auth | busy | error"""
    url = f"{base_url()}/v1beta/models/{short(model)}:generateContent"
    body = {"contents": [{"parts": [{"text": "Reply with the single word: ready"}]}],
            "generationConfig": {"maxOutputTokens": 32}}
    t0 = time.time()
    code, text = _request(url, key, body)
    return {"model": short(model), "status": status_from_http(code, text), "http": code,
            "seconds": round(time.time() - t0, 2), "detail": "" if code == 200 else text[:200].replace("\n", " ")}


def status_from_http(code: int, body: str) -> str:
    low = body.lower()
    if code == 200:
        return "ok"
    if code == 0:
        return "error"
    if "limit: 0" in low:
        return "no_quota"
    if code == 429:
        return "rate_limit"      # quota exists, just busy: usable
    if code == 404 or "no longer available" in low:
        return "gone"
    if code in (401, 403) or "api key" in low:
        return "auth"
    if code in (500, 502, 503, 504):
        return "busy"
    return "error"


def usable(status: str) -> bool:
    return status in {"ok", "rate_limit", "busy"}


# --- ranking ------------------------------------------------------------------------------
def _family(n: str) -> int:
    # Free-tier reality: Flash-Lite has the biggest daily/per-minute allowance, full Flash is often tiny
    # (e.g. 20 requests a day), Pro is smaller still. So Lite first, then Flash, then Pro.
    if "flash-lite" in n:
        return 3
    if "flash" in n:
        return 2
    if "pro" in n:
        return 1
    return 0


def _version(n: str) -> float:
    m = re.search(r"gemini-(\d+(?:\.\d+)?)", n)
    return float(m.group(1)) if m else 0.0


def _stable(n: str) -> int:
    return 0 if re.search(r"preview|exp|beta|-0\d\d\d?$", n) else 1


def _rank_key(n: str):
    return (_stable(n), _family(n), _version(n), n)     # stable before preview, then Lite > Flash > Pro, then newest


def rank_text(models: list[dict]) -> list[dict]:
    keep = [m for m in models if m["name"].startswith("gemini")
            and not any(t in m["name"] for t in _NOT_TEXT)]
    out = sorted(keep, key=lambda m: _rank_key(m["name"]), reverse=True)
    for m in out:
        m["preview"] = not _stable(m["name"])
    return out


def rank_image(models: list[dict]) -> list[dict]:
    keep = [m for m in models if "image" in m["name"] and m["name"].startswith("gemini")]
    return sorted(keep, key=lambda m: _rank_key(m["name"]), reverse=True)


def suggest_from_message(msg: str) -> str | None:
    """Google's 404 text often names the replacement: '... use models/gemini-3.5-flash-lite ...'"""
    m = re.search(r"(?:use|try|switch to)\s+(?:models/)?(gemini[\w.\-]+)", msg or "", re.I)
    return m.group(1).rstrip(".") if m else None


# --- cache --------------------------------------------------------------------------------
def _cache_path():
    return config_dir() / CACHE_NAME


def load_cache() -> dict:
    try:
        return json.loads(_cache_path().read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {}


def save_cache(**fields) -> None:
    data = load_cache()
    data.update(fields)
    data["saved_at"] = datetime.now(timezone.utc).isoformat(timespec="seconds")
    try:
        config_dir().mkdir(parents=True, exist_ok=True)
        _cache_path().write_text(json.dumps(data, indent=2), encoding="utf-8")
    except OSError:
        pass  # cache is a convenience, never a blocker


def cached_text_model() -> str | None:
    return load_cache().get("chosen_text") or None


def cached_image_model() -> str | None:
    return load_cache().get("chosen_image") or None


def discover(key: str, refresh: bool = False) -> dict:
    """{'text': [...], 'image': [...], 'source': 'live'|'cache'|'none', 'error': str}"""
    c = load_cache()
    fresh = c.get("listed_at_epoch") and (time.time() - c["listed_at_epoch"] < CACHE_MAX_AGE_SEC)
    if c.get("text") and fresh and not refresh:
        return {"text": c["text"], "image": c.get("image", []), "source": "cache", "error": ""}
    try:
        allm = list_models(key)
    except (RuntimeError, ValueError) as e:
        if c.get("text"):
            return {"text": c["text"], "image": c.get("image", []), "source": "cache", "error": str(e)}
        return {"text": [], "image": [], "source": "none", "error": str(e)}
    text, image = rank_text(allm), rank_image(allm)
    save_cache(text=text, image=image, listed_at_epoch=time.time())
    return {"text": text, "image": image, "source": "live", "error": ""}


def first_working(key: str, candidates: list[str], limit: int = 5) -> dict | None:
    """Probe in order; return the first usable probe result."""
    for name in candidates[:limit]:
        r = probe(key, name)
        if usable(r["status"]):
            return r
    return None
