"""ElevenLabs: speech (text-to-speech), sound effects, and the voice list. Audio only; it never writes SVG or images.
Model "eleven_v4" is needed for inline delivery tags such as [whispers] or [laughs] (eleven_v3 also works)."""
from __future__ import annotations

from urllib.parse import urlencode

from ..gemini_client import GeminiError
from .http import request_bytes, request_json, with_retry

DEFAULT_MODEL = "eleven_v4"
DEFAULT_FORMAT = "mp3_44100_128"
MP3_BYTES_PER_SEC = 16000          # 128 kbit/s; used only to ESTIMATE the length of a finished file
GROUPS = ("default_community", "library", "custom")


def _brief(v: dict) -> dict:
    labels = v.get("labels") or {}
    return {"id": v.get("voice_id", ""), "name": v.get("name", ""), "category": v.get("category", ""),
            "preview_url": v.get("preview_url") or "", "is_owner": bool(v.get("is_owner")),
            "desc": ", ".join(str(labels[k]) for k in ("gender", "age", "accent", "descriptive", "use_case") if labels.get(k)) or (v.get("description") or "")[:80]}


class ElevenLabsClient:
    no_wait = False

    def __init__(self, cfg: dict, log=print):
        key = cfg.get("elevenlabs_api_key", "")
        if not key or key == "YOUR_KEY_HERE":
            raise GeminiError("auth", "No ElevenLabs API key. Add one in Settings (elevenlabs.io > profile > API keys).")
        self.key = key
        self.base = str(cfg.get("elevenlabs_base_url") or "https://api.elevenlabs.io").rstrip("/")
        self.model = str(cfg.get("elevenlabs_model") or DEFAULT_MODEL).strip()
        self.fmt = str(cfg.get("elevenlabs_output_format") or DEFAULT_FORMAT).strip()
        self.sfx_model = str(cfg.get("elevenlabs_sfx_model") or "").strip()
        self.max_retries = int(cfg.get("max_retries", 2))
        self.log = log

    def _h(self) -> dict:
        return {"xi-api-key": self.key}

    # ---- voices ----
    def _page(self, **params) -> dict:
        q = urlencode({k: v for k, v in params.items() if v not in (None, "")})
        return request_json("GET", f"{self.base}/v2/voices?{q}", self._h(), provider="ElevenLabs", timeout=60)

    def _all(self, voice_type: str | None, pages: int) -> tuple[list[dict], bool]:
        out, token, more = [], None, False
        for _ in range(pages):
            j = self._page(page_size=100, voice_type=voice_type, next_page_token=token, include_total_count="false")
            out += j.get("voices") or []
            more = bool(j.get("has_more"))
            token = j.get("next_page_token")
            if not more or not token:
                more = bool(more and token)
                break
        return out, more

    def list_voices(self) -> dict:
        """One pull of everything the key can use, grouped for the dashboard. Previews are plain URLs, so playing them costs nothing.
        default_community = default (premade) + community voices; library = voices saved to your Voice Lab;
        custom = voices you own (is_owner true: instant clones)."""
        groups: dict[str, list[dict]] = {g: [] for g in GROUPS}
        seen: set[str] = set()
        notes: list[str] = []

        def add(group: str, raw: list[dict]):
            for v in raw:
                b = _brief(v)
                if b["id"] and b["id"] not in seen:
                    seen.add(b["id"])
                    groups[group].append(b)

        try:
            personal, more_p = self._all("personal", 5)
            default, more_d = self._all("default", 3)
            community, more_c = self._all("community", 1)
            for v in personal:                     # owned first, so a clone is never listed as merely "saved"
                if v.get("is_owner"):
                    add("custom", [v])
            add("library", personal)
            add("default_community", default)
            add("default_community", community)
            if more_c:
                notes.append("Community voices: showing the first 100 only. Add favourites to your Voice Lab on elevenlabs.io to list them here.")
            if more_p or more_d:
                notes.append("Some voices were not listed (very long list).")
        except GeminiError as e:
            if e.kind in ("auth", "quota_zero", "overloaded", "rate_limit"):
                raise
            # voice_type filter refused: ask for everything once and sort it here
            allv, _ = self._all(None, 5)
            for v in allv:
                if v.get("is_owner"):
                    add("custom", [v])
                elif str(v.get("category", "")).lower() == "premade":
                    add("default_community", [v])
                else:
                    add("library", [v])
            notes.append("Your account would not filter by type, so voices were sorted locally.")
        for g in groups.values():
            g.sort(key=lambda v: v["name"].lower())
        return {"groups": groups, "counts": {g: len(v) for g, v in groups.items()}, "notes": notes}

    def subscription(self) -> dict:
        """Credits left on the plan. Needs the key's 'User' permission; returns {} fields as None when it is not allowed."""
        try:
            j = request_json("GET", f"{self.base}/v1/user/subscription", self._h(), provider="ElevenLabs", timeout=30)
        except GeminiError as e:
            if e.kind == "auth":
                return {"remaining": None, "limit": None, "reason": "This key may not read account info. In ElevenLabs, edit the key and set User to Access to see remaining credits."}
            raise
        used, limit = j.get("character_count"), j.get("character_limit")
        return {"used": used, "limit": limit, "remaining": (limit - used) if isinstance(used, int) and isinstance(limit, int) else None,
                "tier": j.get("tier", ""), "reset_unix": j.get("next_character_count_reset_unix"), "reason": ""}

    # ---- audio ----
    def speech(self, text: str, voice_id: str, model_id: str | None = None) -> bytes:
        body = {"text": text, "model_id": model_id or self.model}
        url = f"{self.base}/v1/text-to-speech/{voice_id}?{urlencode({'output_format': self.fmt})}"
        return with_retry(lambda: request_bytes("POST", url, self._h(), body, "ElevenLabs"), self.max_retries, self.log, " (speech)")

    def sound(self, text: str, seconds: float | None = None) -> bytes:
        body: dict = {"text": text, "prompt_influence": 0.3}
        if seconds:
            body["duration_seconds"] = round(max(0.5, min(30.0, float(seconds))), 1)
        if self.sfx_model:
            body["model_id"] = self.sfx_model
        url = f"{self.base}/v1/sound-generation?{urlencode({'output_format': self.fmt})}"
        return with_retry(lambda: request_bytes("POST", url, self._h(), body, "ElevenLabs"), self.max_retries, self.log, " (sound effect)")
