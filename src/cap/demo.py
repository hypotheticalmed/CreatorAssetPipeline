"""Offline demo client: lets you test the WHOLE pipeline (and the desktop app) with no API key and no network.
Enable with:  set CAP_OFFLINE_DEMO=1   (PowerShell: $env:CAP_OFFLINE_DEMO=1).  Output is clearly labelled DEMO.
The first #RRGGBB colour found in the system instruction is used, so you can SEE whether brand context was applied."""
from __future__ import annotations

import io
import re
from xml.sax.saxutils import escape


class DemoClient:
    no_wait = True      # no rate limit to respect offline
    def generate_text(self, prompt: str, system: str | None = None, google_search: bool = False):
        if prompt.startswith("TASK: SEGMENT SCRIPT"):      # offline stand-in for the script planner
            import json
            nums = [int(x) for x in re.findall(r"^\[(\d+)\]", prompt, re.M)]
            kinds = ["animated graphic", "on-screen text", "still image", "stock or AI-generated video"]
            out = []
            for k, i in enumerate(range(0, len(nums), 2)):
                grp = nums[i:i + 2]
                out.append({"start": grp[0], "end": grp[-1], "visual_type": kinds[k % 4], "rationale": "Demo plan (offline).",
                            "needs_sourced_asset": "official screenshot of the real site" if k % 5 == 4 else "",
                            "slug": f"demo-beat-{k + 1}", "prompt": f"DEMO prompt for lines {grp[0]}-{grp[-1]}: a simple illustrated scene, soft light, static framing, 5 seconds"})
            return json.dumps(out), {"model": "demo"}, None
        if prompt.startswith("TASK: VIDEO CONTEXT"):
            return "A demo explainer for curious adults, calm and warm, one host.", {"model": "demo"}, None
        if prompt.startswith("TASK: DIALOG TAGS"):
            import json
            items = [{"id": int(i), "text": "[warm] " + t} for i, t in re.findall(r"^\[(\d+)\] [^:\n]+: (.+)$", prompt, re.M)]
            return json.dumps(items), {"model": "demo"}, None
        if prompt.startswith("TASK: SOUND EFFECTS"):
            import json
            ids = [int(i) for i in re.findall(r"^\[(\d+)\] SCRIPT:", prompt, re.M)]
            return json.dumps([{"id": i, "fx": "demo: a phone rings three times, then a dial tone", "seconds": 4} for i in ids[::3]]), {"model": "demo"}, None
        m = re.search(r"Brief:\s*(.+)", prompt)
        brief = (m.group(1) if m else prompt).strip()[:90]
        vt = re.search(r"Visual type:\s*(\S+)", prompt)
        hexes = re.findall(r"#[0-9A-Fa-f]{6}", system or "")
        fill = hexes[0] if "BRAND CONTEXT" in (system or "") and hexes else "#3a3f4b"
        svg = (f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 1920 1080" width="1920" height="1080">'
               f'<rect id="background" width="1920" height="1080" fill="{fill}"/>'
               f'<text id="title" x="96" y="200" font-family="Arial, Helvetica, sans-serif" font-size="64" fill="#ffffff">DEMO PLACEHOLDER</text>'
               f'<text id="type" x="96" y="290" font-family="Arial, Helvetica, sans-serif" font-size="40" fill="#ffffff">{escape(vt.group(1) if vt else "graphic")}</text>'
               f'<text id="brief" x="96" y="380" font-family="Arial, Helvetica, sans-serif" font-size="32" fill="#ffffff">{escape(brief)}</text>'
               f'</svg>')
        return svg, {"prompt_tokens": 0, "output_tokens": 0, "model": "demo"}, None

    def generate_image(self, prompt: str, aspect: str = "16:9"):
        from PIL import Image
        buf = io.BytesIO()
        Image.new("RGB", (1280, 720), (58, 63, 75)).save(buf, "PNG")
        return buf.getvalue(), {"model": "demo"}


class DemoAudio:
    """Offline stand-in for ElevenLabs: silent MP3 of the right length, and a small fake voice list. For tests and the selftest only."""
    no_wait = True

    @staticmethod
    def _silence(seconds: float) -> bytes:
        frames = max(1, int(seconds / 0.026))
        return (b"\xff\xfb\x90\x00" + b"\x00" * 413) * frames          # 128 kbit/s MPEG-1 Layer III frames of silence

    def speech(self, text: str, voice_id: str, model_id: str | None = None) -> bytes:
        from .dialog import est_seconds
        return self._silence(est_seconds(text))

    def sound(self, text: str, seconds: float | None = None) -> bytes:
        return self._silence(seconds or 3)

    def subscription(self) -> dict:
        return {"used": 1200, "limit": 100000, "remaining": 98800, "tier": "demo", "reset_unix": None, "reason": ""}

    def list_voices(self) -> dict:
        mk = lambda i, n, c, o=False: {"id": i, "name": n, "category": c, "preview_url": f"https://example.invalid/{i}.mp3", "is_owner": o, "desc": "demo"}
        g = {"default_community": [mk("demo-rachel", "Rachel (demo)", "premade")], "library": [mk("demo-saved", "Saved voice (demo)", "professional")],
             "custom": [mk("demo-clone", "My clone (demo)", "cloned", True)]}
        return {"groups": g, "counts": {k: len(v) for k, v in g.items()}, "notes": ["Demo voices (offline)."]}
