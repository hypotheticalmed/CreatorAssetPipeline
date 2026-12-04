"""Tiny HTTPS helper for providers that have no SDK in this project (OpenAI, Anthropic).
Standard library only (urllib), so nothing extra to install. Honors HTTPS_PROXY like the rest of Python.
Every failure is raised as GeminiError with a kind from providers.base.ERROR_KINDS."""
from __future__ import annotations

import json
import re
import socket
import urllib.error
import urllib.request

from ..gemini_client import GeminiError


def map_http_error(status: int, body: str, provider: str, retry_after: float | None = None) -> GeminiError:
    low = (body or "").lower()
    snippet = _message(body)[:300]
    if "paid_plan_required" in low or "needs a paid plan" in low or "free users cannot use" in low:
        return GeminiError("no_model", f"{provider}: this voice needs a higher ElevenLabs plan. Pick another voice (Settings > ElevenLabs). {snippet}")
    if "quota_exceeded" in low or "character_limit" in low:
        return GeminiError("quota_zero", f"{provider}: your monthly credits are used up (or the plan lacks them). {snippet}")
    if status == 429:
        if any(t in low for t in ("insufficient_quota", "billing", "credit balance", "exceeded your current quota")):
            return GeminiError("quota_zero", f"{provider}: no credit or quota on this account. {snippet}")
        return GeminiError("rate_limit", f"{provider}: too many requests. {snippet}", retry_after=retry_after)
    if status in (500, 502, 503, 504, 529):
        return GeminiError("overloaded", f"{provider} is busy right now (temporary): {snippet}", retry_after=retry_after)
    if status in (401, 403):
        if "billing" in low or "credit balance" in low:
            return GeminiError("quota_zero", f"{provider}: billing problem. {snippet}")
        if status == 403 and ("organization" in low and "verif" in low):
            return GeminiError("auth", f"{provider}: this model needs a verified organization. {snippet}")
        return GeminiError("auth", f"{provider}: key rejected or not allowed. Check the key in Settings. {snippet}")
    if "voice_not_found" in low or "voice_id" in low and status in (400, 404, 422):
        return GeminiError("no_model", f"{provider}: that voice is not available to your account. Pick another voice. {snippet}")
    if status == 404 or "model_not_found" in low or "does not exist" in low and "model" in low:
        return GeminiError("model_gone", f"{provider}: model not found or not available to your account. {snippet}")
    if status == 400 and any(t in low for t in ("billing", "credit balance is too low")):
        return GeminiError("quota_zero", f"{provider}: no credit on this account. {snippet}")
    if "content_policy" in low or "safety" in low or "moderation_blocked" in low:
        return GeminiError("safety", f"{provider} blocked this prompt: {snippet}")
    return GeminiError("other", f"{provider} HTTP {status}: {snippet}")


def _message(body: str) -> str:
    try:
        j = json.loads(body)
        err = j.get("error", j)
        if isinstance(err, dict):
            return str(err.get("message") or err)
        return str(err)
    except Exception:
        return re.sub(r"\s+", " ", body or "").strip()


def request_json(method: str, url: str, headers: dict, payload: dict | None = None, provider: str = "provider", timeout: float = 180) -> dict:
    data = json.dumps(payload).encode("utf-8") if payload is not None else None
    req = urllib.request.Request(url, data=data, method=method, headers={"Content-Type": "application/json", **headers})
    try:
        with urllib.request.urlopen(req, timeout=timeout) as resp:
            return json.loads(resp.read().decode("utf-8"))
    except urllib.error.HTTPError as e:
        body = e.read().decode("utf-8", "replace") if hasattr(e, "read") else ""
        ra = None
        try:
            ra = float(e.headers.get("retry-after")) if e.headers and e.headers.get("retry-after") else None
        except ValueError:
            pass
        raise map_http_error(e.code, body, provider, ra) from None
    except (urllib.error.URLError, socket.timeout, TimeoutError, ConnectionError) as e:
        raise GeminiError("overloaded", f"{provider}: network problem or timeout ({getattr(e, 'reason', e)}). Check your connection; this is retried.") from None
    except json.JSONDecodeError:
        raise GeminiError("other", f"{provider}: the reply was not JSON.") from None


def request_bytes(method: str, url: str, headers: dict, payload: dict | None = None, provider: str = "provider", timeout: float = 300) -> bytes:
    """Same error mapping as request_json, but returns the raw reply (audio)."""
    data = json.dumps(payload).encode("utf-8") if payload is not None else None
    req = urllib.request.Request(url, data=data, method=method, headers={"Content-Type": "application/json", **headers})
    try:
        with urllib.request.urlopen(req, timeout=timeout) as resp:
            return resp.read()
    except urllib.error.HTTPError as e:
        body = e.read().decode("utf-8", "replace") if hasattr(e, "read") else ""
        ra = None
        try:
            ra = float(e.headers.get("retry-after")) if e.headers and e.headers.get("retry-after") else None
        except ValueError:
            pass
        raise map_http_error(e.code, body, provider, ra) from None
    except (urllib.error.URLError, socket.timeout, TimeoutError, ConnectionError) as e:
        raise GeminiError("overloaded", f"{provider}: network problem or timeout ({getattr(e, 'reason', e)}). Check your connection; this is retried.") from None


def get_bytes(url: str, timeout: float = 120) -> bytes:
    try:
        with urllib.request.urlopen(url, timeout=timeout) as r:
            return r.read()
    except Exception as e:
        raise GeminiError("other", f"could not download the image URL: {e}") from None


def with_retry(call, retries: int = 2, log=print, label: str = "", sleep=None):
    """Run call(); retry transient errors (overloaded / rate_limit) with growing waits."""
    import time
    sleep = sleep or time.sleep
    for attempt in range(retries + 1):
        try:
            return call()
        except GeminiError as e:
            if not e.transient or attempt >= retries:
                raise
            wait = e.retry_after or (4 * (attempt + 1))
            log(f"  {e.kind}{label}; waiting {wait:.0f}s then retrying ({attempt + 1}/{retries})")
            sleep(min(wait, 60))
