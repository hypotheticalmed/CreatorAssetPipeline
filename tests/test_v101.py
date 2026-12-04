"""1.0.1: ElevenLabs client (mock server), dialog / FX text files, audio generation, duration estimate."""
import json, pathlib, threading
from http.server import BaseHTTPRequestHandler, HTTPServer
import pytest

from cap import dialog
from cap.demo import DemoClient, DemoAudio
from cap.gemini_client import GeminiError
from cap.providers.elevenlabs import ElevenLabsClient

ROOT = pathlib.Path(__file__).resolve().parents[1]
MP3 = b"\xff\xfb\x90\x00" + b"\x00" * 413 * 40


class Mock(BaseHTTPRequestHandler):
    seen = []
    fail = {}

    def log_message(self, *a): pass

    def _send(self, code, body, ct="application/json"):
        if not isinstance(body, bytes):
            body = json.dumps(body).encode()
        self.send_response(code); self.send_header("Content-Type", ct); self.send_header("Content-Length", str(len(body))); self.end_headers(); self.wfile.write(body)

    def do_GET(self):
        Mock.seen.append(("GET", self.path, dict(self.headers), None))
        if "/v2/voices" in self.path:
            if "voice_type=personal" in self.path:
                return self._send(200, {"voices": [{"voice_id": "c1", "name": "My Clone", "category": "cloned", "is_owner": True, "preview_url": "https://x/c1.mp3"},
                                                   {"voice_id": "s1", "name": "Saved", "category": "professional", "is_owner": False, "preview_url": "https://x/s1.mp3"}], "has_more": False})
            if "voice_type=default" in self.path:
                return self._send(200, {"voices": [{"voice_id": "d1", "name": "Rachel", "category": "premade", "preview_url": "https://x/d1.mp3", "labels": {"gender": "female"}}], "has_more": False})
            return self._send(200, {"voices": [{"voice_id": "m1", "name": "Community", "category": "generated", "preview_url": "https://x/m1.mp3"}], "has_more": True, "next_page_token": "t"})
        self._send(404, {"detail": "nope"})

    def do_POST(self):
        n = int(self.headers.get("Content-Length", 0)); body = json.loads(self.rfile.read(n) or b"{}")
        Mock.seen.append(("POST", self.path, dict(self.headers), body))
        for frag, (code, obj) in Mock.fail.items():
            if frag in self.path:
                return self._send(code, obj)
        self._send(200, MP3, "audio/mpeg")


@pytest.fixture()
def srv():
    Mock.seen, Mock.fail = [], {}
    s = HTTPServer(("127.0.0.1", 0), Mock)
    threading.Thread(target=s.serve_forever, daemon=True).start()
    yield f"http://127.0.0.1:{s.server_port}"
    s.shutdown()


def cfg(base, **kw):
    return {"elevenlabs_api_key": "k", "elevenlabs_base_url": base, "max_retries": 0, **kw}


def test_voices_three_groups_with_previews(srv):
    v = ElevenLabsClient(cfg(srv)).list_voices()
    assert [x["id"] for x in v["groups"]["custom"]] == ["c1"]
    assert [x["id"] for x in v["groups"]["library"]] == ["s1"]          # the clone is not listed twice
    assert {x["id"] for x in v["groups"]["default_community"]} == {"d1", "m1"}
    assert all(x["preview_url"].startswith("https://") for g in v["groups"].values() for x in g)
    assert {k.lower(): v for k, v in Mock.seen[0][2].items()}.get("xi-api-key") == "k"


def test_speech_uses_v4_and_voice(srv):
    ElevenLabsClient(cfg(srv)).speech("[whispers] hi", "d1")
    m, path, _, body = Mock.seen[-1]
    assert "/v1/text-to-speech/d1" in path and body["model_id"] == "eleven_v4" and body["text"] == "[whispers] hi"


def test_sound_effect_call(srv):
    ElevenLabsClient(cfg(srv)).sound("a train coming closer", 6)
    _, path, _, body = Mock.seen[-1]
    assert "/v1/sound-generation" in path and body["text"] == "a train coming closer" and body["duration_seconds"] == 6.0


def test_errors_map(srv):
    Mock.fail["text-to-speech"] = (401, {"detail": {"status": "invalid_api_key", "message": "bad"}})
    with pytest.raises(GeminiError) as e:
        ElevenLabsClient(cfg(srv)).speech("x", "d1")
    assert e.value.kind == "auth"
    Mock.fail["text-to-speech"] = (401, {"detail": {"status": "quota_exceeded", "message": "credits"}})
    with pytest.raises(GeminiError) as e:
        ElevenLabsClient(cfg(srv)).speech("x", "d1")
    assert e.value.kind == "quota_zero" and e.value.fatal


def test_no_key():
    with pytest.raises(GeminiError):
        ElevenLabsClient({})


def test_split_script_and_estimate():
    turns, dirs = dialog.split_script("[HOST]\nHi there.\nMore.\n(plane roars)\n[JOE]\nAmy?\n[soft sigh]")
    assert [t["speaker"] for t in turns] == ["HOST", "JOE"] and turns[0]["text"] == "Hi there. More."
    assert dirs == ["plane roars", "soft sigh"]
    assert dialog.est_seconds("one two three four five six", 120) == pytest.approx(3.0)
    assert dialog.est_seconds("[laughs] one two", 120) > 1.0
    assert dialog.fmt_ms(125) == "2:05"


def test_tags_cannot_change_words():
    assert dialog.tags_only_changed("Hello there.", "[warm] Hello there.")
    assert not dialog.tags_only_changed("Hello there.", "[warm] Hello, my friend.")


class Rewriter(DemoClient):
    def generate_text(self, prompt, system=None, google_search=False):
        if prompt.startswith("TASK: DIALOG TAGS"):
            return json.dumps([{"id": 0, "text": "Completely different words"}]), {}, None
        return super().generate_text(prompt, system, google_search)


def _project(tmp_path):
    media = tmp_path / "CAP_Media"; media.mkdir()
    (media / "001_00-00-00_a.txt").write_text("001_00-00-00_a\nTime: 00:00:00 - 00:00:05\nVisual type: still image\nScript:\n[HOST]\nHello world.\n(phone rings)\n[JOE]\nI am here.\n\nStyle: x\n\nAI prompt:\nthing\n", encoding="utf-8")
    return media


def test_ai_rewrites_are_rejected_and_audio_runs(tmp_path):
    media = _project(tmp_path)
    r = dialog.parse_audio_text(str(media), {"dialog_wpm": 150}, dialog=True, fx=True, client=Rewriter(), series="documentary")
    assert r["dialog"]["files"] == 2 and "documentary type script" in r["context"]
    txt = (media / "dialog" / "001_00-00-00_a.txt").read_text()
    assert txt.index("Context:") < txt.index("Dialog:") and txt.rstrip().endswith("Hello world.")
    assert (media / "fx" / "001_00-00-00_a.txt").exists()
    (tmp_path / "CAP_Processed" / "audio_voices.json").write_text(json.dumps({"default": "v", "JOE": "j"}))
    res = dialog.run_audio(str(media), {}, kind="dialog", client=DemoAudio())
    assert res["generated"] == 2 and (media / "dialog" / "001_00-00-00_a.mp3").exists()
    again = dialog.run_audio(str(media), {}, kind="dialog", client=DemoAudio())
    assert again["files"] == 0                                           # finished lines are skipped
    redo = dialog.run_audio(str(media), {}, kind="dialog", only=["001_00-00-00_a"], client=DemoAudio())
    assert redo["files"] == 1                                            # ticked 'reparse' remakes only that one
    fx = dialog.run_audio(str(media), {}, kind="fx", client=DemoAudio())
    assert fx["generated"] == 1


def test_no_voice_is_a_clear_error(tmp_path):
    media = _project(tmp_path)
    dialog.parse_audio_text(str(media), {}, dialog=True, client=None)
    with pytest.raises(GeminiError):
        dialog.run_audio(str(media), {}, kind="dialog", client=DemoAudio())
