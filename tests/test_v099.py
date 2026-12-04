"""0.9.9: OpenAI / Claude clients (against a local mock server), price estimates, selective rasterize."""
import base64, io, json, os, pathlib, subprocess, sys, threading
from http.server import BaseHTTPRequestHandler, HTTPServer

import pytest
from PIL import Image

from cap import pricing, providers, rasterize
from cap.gemini_client import GeminiError
from cap.providers.anthropic import AnthropicClient
from cap.providers.http import map_http_error
from cap.providers.openai import OpenAIClient, pick_image_model

ROOT = pathlib.Path(__file__).resolve().parents[1]


def _png(w=1536, h=1024, color=(200, 30, 30)):
    b = io.BytesIO(); Image.new("RGB", (w, h), color).save(b, "PNG"); return b.getvalue()


class Mock(BaseHTTPRequestHandler):
    seen = []
    fail = {}      # path -> (status, body)

    def log_message(self, *a): pass

    def _send(self, code, obj):
        body = json.dumps(obj).encode()
        self.send_response(code); self.send_header("Content-Type", "application/json"); self.send_header("Content-Length", str(len(body))); self.end_headers(); self.wfile.write(body)

    def do_GET(self):
        Mock.seen.append(("GET", self.path, dict(self.headers), None))
        if self.path.endswith("/models") or "/v1/models" in self.path:
            return self._send(200, {"data": [{"id": "gpt-4.1-mini"}, {"id": "gpt-image-1"}, {"id": "gpt-image-1.5"}, {"id": "gpt-image-1-mini"}, {"id": "claude-sonnet-5-5"}]})
        self._send(404, {"error": {"message": "nope"}})

    def do_POST(self):
        n = int(self.headers.get("Content-Length", 0)); body = json.loads(self.rfile.read(n) or b"{}")
        Mock.seen.append(("POST", self.path, dict(self.headers), body))
        if self.path in Mock.fail:
            code, obj = Mock.fail[self.path]; return self._send(code, obj)
        if self.path.endswith("/chat/completions"):
            return self._send(200, {"model": body["model"], "choices": [{"message": {"content": "<svg/>"}}], "usage": {"prompt_tokens": 5, "completion_tokens": 7}})
        if self.path.endswith("/images/generations"):
            return self._send(200, {"data": [{"b64_json": base64.b64encode(_png()).decode()}]})
        if self.path.endswith("/v1/messages"):
            return self._send(200, {"model": body["model"], "content": [{"type": "text", "text": "<svg>ok</svg>"}], "usage": {"input_tokens": 3, "output_tokens": 4}})
        self._send(404, {"error": {"message": "unknown"}})


@pytest.fixture
def server():
    Mock.seen, Mock.fail = [], {}
    srv = HTTPServer(("127.0.0.1", 0), Mock)
    t = threading.Thread(target=srv.serve_forever, daemon=True); t.start()
    yield f"http://127.0.0.1:{srv.server_port}"
    srv.shutdown()


def test_openai_text_request_and_parse(server):
    c = OpenAIClient({"openai_api_key": "sk-test", "openai_base_url": server + "/v1", "max_retries": 0})
    text, usage, _ = c.generate_text("hi", system="sys")
    assert text == "<svg/>" and usage["prompt_tokens"] == 5 and usage["output_tokens"] == 7
    m, path, hdr, body = Mock.seen[-1]
    assert path == "/v1/chat/completions" and hdr["Authorization"] == "Bearer sk-test"
    assert body["messages"][0] == {"role": "system", "content": "sys"} and "max_completion_tokens" in body


def test_openai_image_auto_model_quality_and_decode(server):
    c = OpenAIClient({"openai_api_key": "sk-test", "openai_base_url": server + "/v1", "image_quality": "high", "max_retries": 0}, log=lambda *_: None)
    data, usage = c.generate_image("a heart")
    assert Image.open(io.BytesIO(data)).size == (1536, 1024)
    body = Mock.seen[-1][3]
    assert body["model"] == "gpt-image-1.5" and body["quality"] == "high" and body["size"] == "1536x1024"
    assert usage["model"] == "gpt-image-1.5"


def test_pick_image_model_prefers_newest_non_mini():
    assert pick_image_model(["gpt-image-1", "gpt-image-1-mini", "gpt-image-1.5"]) == "gpt-image-1.5"
    assert pick_image_model(["gpt-image-1-mini"]) == "gpt-image-1-mini"
    assert pick_image_model(["gpt-4o"]) == "gpt-image-1"


def test_anthropic_text_request_and_image_refusal(server):
    c = AnthropicClient({"anthropic_api_key": "ak-test", "anthropic_base_url": server, "max_retries": 0})
    text, usage, _ = c.generate_text("make svg", system="be brief")
    assert "ok" in text and usage["output_tokens"] == 4
    m, path, hdr, body = Mock.seen[-1]
    hdr = {k.lower(): v for k, v in hdr.items()}
    assert path == "/v1/messages" and hdr["x-api-key"] == "ak-test" and hdr["anthropic-version"] and body["system"] == "be brief"
    with pytest.raises(GeminiError) as e:
        c.generate_image("x")
    assert "cannot generate images" in str(e.value)


@pytest.mark.parametrize("status,body,kind", [
    (429, {"error": {"code": "insufficient_quota", "message": "You exceeded your current quota"}}, "quota_zero"),
    (429, {"error": {"message": "slow down"}}, "rate_limit"),
    (503, {"error": {"message": "busy"}}, "overloaded"),
    (529, {"error": {"message": "overloaded"}}, "overloaded"),
    (401, {"error": {"message": "bad key"}}, "auth"),
    (404, {"error": {"message": "The model `x` does not exist"}}, "model_gone"),
    (400, {"error": {"message": "Your credit balance is too low"}}, "quota_zero"),
    (400, {"error": {"code": "moderation_blocked", "message": "rejected by safety system"}}, "safety"),
])
def test_http_error_mapping(status, body, kind):
    assert map_http_error(status, json.dumps(body), "X").kind == kind


def test_http_error_end_to_end(server):
    Mock.fail["/v1/images/generations"] = (401, {"error": {"message": "bad"}})
    c = OpenAIClient({"openai_api_key": "sk-bad", "openai_base_url": server + "/v1", "openai_image_model": "gpt-image-1", "max_retries": 0})
    with pytest.raises(GeminiError) as e:
        c.generate_image("x")
    assert e.value.kind == "auth" and e.value.fatal


def test_missing_keys_raise_auth():
    for cls in (OpenAIClient, AnthropicClient):
        with pytest.raises(GeminiError) as e:
            cls({})
        assert e.value.kind == "auth"


def test_router_and_registry():
    assert set(providers.available()) == {"gemini", "anthropic", "openai"}
    assert providers.available("image") == ["gemini", "openai"]
    r = providers.get_client({"provider": "anthropic", "image_provider": "anthropic"})
    with pytest.raises(providers.ProviderNotAvailable):
        r.generate_image("x")
    with pytest.raises(providers.ProviderNotAvailable):
        providers.get_client({"provider": "nope"})


def test_pricing():
    assert pricing.per_image_usd({"image_provider": "openai", "openai_image_model": "gpt-image-1", "image_quality": "low"})[0] == 0.016
    usd, note = pricing.per_image_usd({"image_provider": "openai", "openai_image_model": "gpt-image-9", "image_quality": "medium"})
    assert usd == 0.063 and "UNVERIFIED" in note
    usd, note = pricing.per_image_usd({"image_provider": "openai", "openai_image_model": "auto", "image_quality": "high"})
    assert usd == 0.25 and "auto" in note
    assert pricing.per_image_usd({"image_provider": "gemini", "cost_per_image_usd": 0.039})[0] == 0.039
    assert pricing.per_image_usd({"image_provider": "openai", "image_cost_usd": 0.5})[0] == 0.5
    assert pricing.estimate_images({"image_provider": "gemini", "cost_per_image_usd": 0.04}, 5)["total_usd"] == 0.2


def _project(tmp_path):
    shots = tmp_path / "CAP_Media"; shots.mkdir()
    for n, slug in ((1, "intro"), (2, "heart"), (3, "lung")):
        (shots / f"00{n}_00-00-0{n}_{slug}.txt").write_text(f"Visual type: infographic\nPrompt: a clear simple {slug} diagram on a plain background\n", encoding="utf-8")
        (shots / f"00{n}_00-00-0{n}_{slug}.svg").write_text("<svg xmlns='http://www.w3.org/2000/svg'/>", encoding="utf-8")
    (shots / "resolve_media").mkdir()
    (shots / "resolve_media" / "002_00-00-02_heart.png").write_bytes(b"old")
    return shots


class FakeImg:
    no_wait = True
    def __init__(self): self.calls = 0; self.prompts = []
    def generate_image(self, prompt, aspect="16:9"):
        self.calls += 1; self.prompts.append(prompt); return _png(), {"model": "fake", "quality": "medium"}


def test_rasterize_only_selected_overwrites_and_keeps_svg(tmp_path):
    shots = _project(tmp_path)
    (shots / "002_00-00-02_heart.png").write_bytes(b"stale")
    cfg = {"image_provider": "openai", "image_quality": "medium", "openai_image_model": "gpt-image-1", "seconds_between_requests": 0}
    fake = FakeImg()
    res = rasterize.run(str(shots), cfg, {}, stems=["002_00-00-02_heart"], client=fake, log=lambda *_: None)
    assert fake.calls == 1 and res["counts"] == {"rasterized": 1}
    png = shots / "002_00-00-02_heart-rasterized.png"
    assert Image.open(png).size == (1920, 1080)
    assert Image.open(shots / "resolve_media" / "002_00-00-02_heart-rasterized.png").size == (1920, 1080)
    assert (shots / "002_00-00-02_heart.png").read_bytes() == b"stale"          # the SVG's own PNG is never overwritten
    assert fake.prompts and "<svg" not in fake.prompts[0].lower()          # drawn from the text prompt, never from the SVG
    assert not (shots / "001_00-00-01_intro.png").exists() and not (shots / "003_00-00-03_lung.png").exists()
    assert (shots / "002_00-00-02_heart.svg").exists()
    meta = json.loads((shots / "002_00-00-02_heart-rasterized.meta.json").read_text())
    assert meta["raster"]["model"] == "fake" and meta["raster"]["estimated_usd"] == 0.063
    assert res["estimated_spent_usd"] == 0.06 or res["estimated_spent_usd"] == round(0.063, 2)


def test_rasterize_dry_run_estimate_and_number_selector(tmp_path):
    shots = _project(tmp_path)
    cfg = {"image_provider": "openai", "image_quality": "low", "openai_image_model": "gpt-image-1"}
    res = rasterize.run(str(shots), cfg, {}, stems=["001", "003", "999"], dry_run=True)
    assert res["estimate"]["images"] == 2 and res["estimate"]["total_usd"] == 0.03 and res["counts"]["not_found"] == 1
    assert not list(shots.glob("00[13]*.png"))


def test_rasterize_stops_on_fatal_error(tmp_path):
    shots = _project(tmp_path)
    class Bad:
        no_wait = True; calls = 0
        def generate_image(self, p, aspect="16:9"):
            Bad.calls += 1; raise GeminiError("quota_zero", "no credit")
    res = rasterize.run(str(shots), {"image_provider": "openai"}, {}, stems=["001", "002", "003"], client=Bad(), log=lambda *_: None)
    assert Bad.calls == 1 and res["abort_reason"] and res["counts"]["skipped_after_stop"] == 2


def test_selection_file_reader(tmp_path):
    f = tmp_path / "raster_selection.txt"
    f.write_text("# picks\n001_00-00-01_intro.svg\n\n003\n001_00-00-01_intro\n", encoding="utf-8")
    assert rasterize.read_selection(f) == ["001_00-00-01_intro", "003"]


def test_cli_rasterize_demo_and_refusals(tmp_path):
    shots = _project(tmp_path)
    env = dict(os.environ, PYTHONPATH=str(ROOT / "src"), CAP_WORKSPACE=str(tmp_path / "ws"))
    sel = tmp_path / "sel.txt"; sel.write_text("001_00-00-01_intro\n")
    r = subprocess.run([sys.executable, str(ROOT / "run_cap.py"), "rasterize", str(shots), "--only-file", str(sel), "--dry-run"],
                       capture_output=True, text=True, env=dict(env, CAP_IMAGE_PROVIDER="openai", CAP_IMAGE_QUALITY="low", CAP_OPENAI_IMAGE_MODEL="gpt-image-1"))
    line = [l for l in r.stdout.splitlines() if l.startswith("CAP_RASTER ")][0]
    assert json.loads(line[11:])["estimate"]["total_usd"] == 0.02
    r = subprocess.run([sys.executable, str(ROOT / "run_cap.py"), "rasterize", str(shots), "--only", "001"],
                       capture_output=True, text=True, env=dict(env, CAP_IMAGE_PROVIDER="anthropic"))
    assert r.returncode == 2 and "cannot generate images" in r.stdout
    r = subprocess.run([sys.executable, str(ROOT / "run_cap.py"), "rasterize", str(shots), "--only", "001"],
                       capture_output=True, text=True, env=dict(env, CAP_IMAGE_PROVIDER="openai", OPENAI_API_KEY=""))
    assert r.returncode == 2 and "No API key" in r.stdout
    r = subprocess.run([sys.executable, str(ROOT / "run_cap.py"), "rasterize", str(shots), "--only", "001"],
                       capture_output=True, text=True, env=dict(env, CAP_OFFLINE_DEMO="1"))
    assert r.returncode == 0, r.stdout + r.stderr
    assert Image.open(shots / "001_00-00-01_intro-rasterized.png").size == (1920, 1080)
