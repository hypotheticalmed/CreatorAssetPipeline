"""1.0.73: stretch to recorded dialog, audio events in the EDL, credits lookup."""
import json
import threading
from http.server import BaseHTTPRequestHandler, HTTPServer

import pytest

from cap import dialog
from cap.demo import DemoAudio
from cap.providers.elevenlabs import ElevenLabsClient
from cap.resolve_meta import _stretch, write_metadata
from test_v107 import project


def test_stretch_makes_shots_follow_voice_and_ripples():
    rng = [(0, 5), (5, 10), (10, 15)]
    clips = [{"shot": "a", "seconds": 9.2}, {"shot": "b", "seconds": 0.5}]
    out, changed = _stretch(rng, ["a", "b", "c"], clips)
    assert out == [(0, 10), (10, 12), (12, 17)] and changed == 2        # a grows, b shrinks to the 2 s minimum, c (no dialog) keeps 5 s but moves


def test_export_with_stretch_changes_timeline_and_edl_has_audio(tmp_path):
    media = project(tmp_path)
    dialog.parse_audio_text(str(media), {}, dialog=True, client=None)
    dialog.run_audio(str(media), {}, kind="dialog", client=DemoAudio())
    ex = tmp_path / "CAP_Processed"
    r = write_metadata(str(media), {"fps": 30}, export_dir=str(ex), stretch=True)
    assert r["stretched_shots"] >= 1
    rows = (ex / "timeline.csv").read_text(encoding="utf-8-sig").splitlines()
    assert "00:00:02" in rows[2].split(",")[1]                          # second shot now starts when the first one's voice ends
    edl = (ex / "timeline.edl").read_text()
    assert " A     C" in edl and ".mp3" in edl
    plain = write_metadata(str(media), {"fps": 30}, export_dir=str(ex), stretch=False)
    assert plain["stretched_shots"] == 0
    assert "00:00:05" in (ex / "timeline.csv").read_text(encoding="utf-8-sig").splitlines()[2].split(",")[1]


class Sub(BaseHTTPRequestHandler):
    code = 200
    def log_message(self, *a): pass
    def do_GET(self):
        body = json.dumps({"character_count": 1000, "character_limit": 30000, "tier": "creator", "next_character_count_reset_unix": 1800000000} if Sub.code == 200 else {"detail": {"status": "missing_permissions"}}).encode()
        self.send_response(Sub.code); self.send_header("Content-Type", "application/json"); self.send_header("Content-Length", str(len(body))); self.end_headers(); self.wfile.write(body)


def test_credits_remaining_and_permission_message():
    s = HTTPServer(("127.0.0.1", 0), Sub)
    threading.Thread(target=s.serve_forever, daemon=True).start()
    try:
        cfg = {"elevenlabs_api_key": "k", "elevenlabs_base_url": f"http://127.0.0.1:{s.server_port}", "max_retries": 0}
        c = ElevenLabsClient(cfg).subscription()
        assert c["remaining"] == 29000 and c["tier"] == "creator"
        Sub.code = 401
        c = ElevenLabsClient(cfg).subscription()
        assert c["remaining"] is None and "User" in c["reason"]
    finally:
        s.shutdown()


def test_resolve_prefers_rasterized_png_and_keeps_both(tmp_path):
    from cap.resolve_meta import _media_file
    media = tmp_path / "CAP_Media"; rm = media / "resolve_media"; rm.mkdir(parents=True)
    (rm / "001_00-00-00_a.png").write_bytes(b"from-svg")
    s = {"source_path": str(media / "001_00-00-00_a.txt")}
    assert _media_file(s, rm, str(media)).name == "001_00-00-00_a.png"
    (rm / "001_00-00-00_a-rasterized.png").write_bytes(b"from-prompt")
    assert _media_file(s, rm, str(media)).name == "001_00-00-00_a-rasterized.png"
    assert (rm / "001_00-00-00_a.png").read_bytes() == b"from-svg"


def test_rasterize_stops_after_two_rate_limits_and_saves_nothing(tmp_path):
    from cap import rasterize
    from cap.gemini_client import GeminiError
    from test_v099 import _project
    shots = _project(tmp_path)
    class Limited:
        no_wait = True; calls = 0
        def generate_image(self, prompt, aspect="16:9"):
            Limited.calls += 1; raise GeminiError("rate_limit", "slow down")
    cfg = {"image_provider": "gemini", "seconds_between_requests": 0}
    res = rasterize.run(str(shots), cfg, {}, stems=["001", "002", "003"], client=Limited(), log=lambda *_: None)
    assert Limited.calls == 2 and "rate limit" in res["abort_reason"] and not list(shots.glob("*-rasterized.png"))
