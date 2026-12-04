"""v0.3: live model discovery, recovery from a retired model, --limit counts attempts, repeat-failure stop."""
import json, shutil, sys, threading
from http.server import BaseHTTPRequestHandler, HTTPServer
from pathlib import Path
from types import SimpleNamespace
sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))
import pytest
from cap import models as md
from cap.cli import main as cli_main
from cap.gemini_client import GeminiClient, GeminiError, classify
from cap.pipeline import run

ROOT = Path(__file__).resolve().parents[1]
GONE = ("404 NOT_FOUND. {'error': {'code': 404, 'message': 'This model models/gemini-2.5-flash-lite is no longer available "
        "to new users. Please update your code to use models/gemini-3.5-flash-lite for the latest features.'}}")

MODELS = [
    {"name": "models/gemini-2.5-flash", "supportedGenerationMethods": ["generateContent"]},
    {"name": "models/gemini-2.5-flash-lite", "supportedGenerationMethods": ["generateContent"]},
    {"name": "models/gemini-3.5-flash", "supportedGenerationMethods": ["generateContent"]},
    {"name": "models/gemini-3.5-flash-lite", "supportedGenerationMethods": ["generateContent"]},
    {"name": "models/gemini-3.5-pro-preview", "supportedGenerationMethods": ["generateContent"]},
    {"name": "models/gemini-2.5-flash-image", "supportedGenerationMethods": ["generateContent"]},
    {"name": "models/text-embedding-004", "supportedGenerationMethods": ["embedContent"]},
    {"name": "models/gemini-2.5-flash-preview-tts", "supportedGenerationMethods": ["generateContent"]},
    {"name": "models/imagen-4", "supportedGenerationMethods": ["predict"]},
]
BEHAVE = {}   # model -> http code / body


class Mock(BaseHTTPRequestHandler):
    def log_message(self, *a): pass
    def _send(self, code, obj):
        b = json.dumps(obj).encode(); self.send_response(code); self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(b))); self.end_headers(); self.wfile.write(b)
    def do_GET(self):
        if self.headers.get("x-goog-api-key") != "GOODKEY":
            return self._send(403, {"error": {"message": "API key not valid"}})
        if "pageToken=p2" in self.path:
            return self._send(200, {"models": [{"name": "models/gemini-9-flash", "supportedGenerationMethods": ["generateContent"]}]})
        self._send(200, {"models": MODELS, "nextPageToken": "p2"})
    def do_POST(self):
        self.rfile.read(int(self.headers.get("Content-Length", 0)))
        m = self.path.split("/models/")[1].split(":")[0]
        how = BEHAVE.get(m, "ok")
        if how == "gone": return self._send(404, {"error": {"code": 404, "message": "no longer available to new users"}})
        if how == "noquota": return self._send(429, {"error": {"message": "quota exceeded, limit: 0"}})
        if how == "busy": return self._send(503, {"error": {"message": "high demand"}})
        self._send(200, {"candidates": [{"content": {"parts": [{"text": "ready"}]}}]})


@pytest.fixture
def server(monkeypatch, tmp_path):
    srv = HTTPServer(("127.0.0.1", 0), Mock)
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    monkeypatch.setenv("CAP_GEMINI_BASE", f"http://127.0.0.1:{srv.server_port}")
    monkeypatch.setenv("CAP_WORKSPACE", str(tmp_path / "ws"))
    BEHAVE.clear()
    yield srv
    srv.shutdown()


def test_classify_404_is_model_gone_not_other():
    e = classify(Exception(GONE))
    assert e.kind == "model_gone" and not e.fatal
    assert classify(Exception("403 PERMISSION_DENIED api key")).kind == "auth"
    assert classify(Exception("503 UNAVAILABLE high demand")).kind == "overloaded"


def test_suggestion_parsed_from_googles_message():
    assert md.suggest_from_message(GONE) == "gemini-3.5-flash-lite"
    assert md.suggest_from_message("nothing here") is None


def test_list_filters_and_follows_pages(server):
    names = [m["name"] for m in md.list_models("GOODKEY")]
    assert "gemini-3.5-flash" in names and "gemini-9-flash" in names and "text-embedding-004" not in names and "imagen-4" not in names


def test_ranking_prefers_newest_flash_then_lite_then_pro_and_drops_non_text():
    r = md.rank_text([{"name": n["name"][7:]} for n in MODELS])
    names = [m["name"] for m in r]
    assert names[0] == "gemini-3.5-flash-lite" and names.index("gemini-3.5-flash-lite") < names.index("gemini-3.5-flash")   # Lite first (biggest free allowance)
    assert names[-1] == "gemini-3.5-pro-preview"                                                               # preview last
    assert not any("tts" in n or "image" in n or "embedding" in n for n in names)
    assert [m["name"] for m in md.rank_image([{"name": n["name"][7:]} for n in MODELS])] == ["gemini-2.5-flash-image"]


def test_probe_statuses(server):
    BEHAVE.update({"a": "gone", "b": "noquota", "c": "busy"})
    assert md.probe("GOODKEY", "a")["status"] == "gone"
    assert md.probe("GOODKEY", "b")["status"] == "no_quota"
    assert md.probe("GOODKEY", "c")["status"] == "busy"
    assert md.probe("GOODKEY", "ok-model")["status"] == "ok"
    assert md.probe("BAD", "ok-model")["status"] == "ok"      # the mock only checks the key on GET
    assert md.usable("busy") and not md.usable("no_quota") and not md.usable("gone")


def test_models_cli_json_probe_and_pick(server, capsys, tmp_path):
    BEHAVE.update({"gemini-3.5-flash-lite": "noquota"})
    cfgdir = tmp_path / "ws" / "config"; cfgdir.mkdir(parents=True)
    (cfgdir / "config.json").write_text(json.dumps({"gemini_api_key": "GOODKEY"}))
    assert cli_main(["models", "--json", "--probe"]) == 0
    out = json.loads(capsys.readouterr().out)
    assert out["ok"] and out["source"] == "live" and out["text"][0]["name"] == "gemini-3.5-flash-lite"
    assert {p["model"]: p["status"] for p in out["probe"]}["gemini-3.5-flash-lite"] == "no_quota"
    assert cli_main(["models", "--json", "--pick", "gemini-3.5-flash-lite"]) == 0
    assert json.loads((cfgdir / "config.json").read_text())["text_model"] == "gemini-3.5-flash-lite"
    assert json.loads((cfgdir / "config.json").read_text())["gemini_api_key"] == "GOODKEY"      # key kept
    assert cli_main(["models", "--json", "--pick", "not-a-model"]) == 1


def test_models_cli_without_key_is_a_clear_message(server, capsys, monkeypatch):
    monkeypatch.delenv("GEMINI_API_KEY", raising=False)
    assert cli_main(["models", "--json"]) == 1
    assert "No API key" in json.loads(capsys.readouterr().out)["error"]


# ---- client recovery (fake SDK, real mock server for the list) --------------------------------------
class FakeModels:
    def __init__(self, behave): self.behave, self.calls = behave, []
    def generate_content(self, model, contents, config):
        self.calls.append(model)
        h = self.behave.get(model, "ok")
        if h == "gone": raise Exception(GONE)
        if h == "busy": raise Exception("503 UNAVAILABLE high demand")
        return SimpleNamespace(text="<svg/>", usage_metadata=None, candidates=[])


def make_client(behave, text_model="gemini-2.5-flash", fallbacks=()):
    c = GeminiClient.__new__(GeminiClient)
    ns = SimpleNamespace
    c._types = ns(GenerateContentConfig=lambda **k: k, Tool=lambda **k: k, GoogleSearch=lambda: None)
    c.api_key = "GOODKEY"
    c.auto_text = text_model == "auto"; c.auto_image = False
    c.text_model = "" if c.auto_text else text_model
    c.image_model = "gemini-2.5-flash-image"
    c.fallback_models = list(fallbacks)
    c.max_retries = 0
    c.logs = []; c.log = c.logs.append; c._sleep = lambda s: None
    c.client = ns(models=FakeModels(behave))
    return c


def test_retired_model_recovers_to_google_suggestion_and_is_remembered(server):
    BEHAVE_C = {"gemini-2.5-flash": "gone", "gemini-2.5-flash-lite": "gone"}
    c = make_client(BEHAVE_C)
    text, usage, _ = c.generate_text("hi")
    assert usage["model"] == "gemini-9-flash" or usage["model"].startswith("gemini-")
    assert usage["model"] not in BEHAVE_C
    assert c.text_model == usage["model"]
    assert md.load_cache()["chosen_text"] == usage["model"]
    log = "\n".join(c.logs)
    assert "retired or not available" in log and "now using" in log          # the reason is now shown


def test_google_named_replacement_is_tried_first(server):
    c = make_client({"gemini-2.5-flash": "gone"})
    # make the 404 name a replacement
    orig = c.client.models.generate_content
    def gen(model, contents, config):
        if model == "gemini-2.5-flash": raise Exception(GONE)
        return orig(model, contents, config)
    c.client.models.generate_content = gen
    _, usage, _ = c.generate_text("hi")
    assert usage["model"] == "gemini-3.5-flash-lite"


def test_auto_mode_uses_best_listed_then_cache(server):
    c = make_client({}, text_model="auto")
    _, usage, _ = c.generate_text("hi")
    assert usage["model"] == "gemini-3.5-flash-lite"
    assert md.cached_text_model() == "gemini-3.5-flash-lite"
    c2 = make_client({}, text_model="auto"); c2.text_model = md.cached_text_model()
    c2.generate_text("hi"); assert c2.client.models.calls == ["gemini-3.5-flash-lite"]      # no list call needed


def test_nothing_works_gives_no_model_error_that_stops_the_run(server):
    c = make_client({m["name"][7:]: "gone" for m in MODELS} | {"gemini-9-flash": "gone"})
    with pytest.raises(GeminiError) as ei:
        c.generate_text("hi")
    assert ei.value.kind == "no_model" and ei.value.fatal and "models --probe" in str(ei.value)


def test_busy_model_still_falls_through_to_next(server):
    c = make_client({"gemini-2.5-flash": "busy"}, fallbacks=["gemini-3.5-flash"])
    _, usage, _ = c.generate_text("hi")
    assert usage["model"] == "gemini-3.5-flash"


# ---- pipeline rules ------------------------------------------------------------------------------------
class AlwaysFails:
    no_wait = True
    def __init__(self, kind="other", msg="boom"): self.n, self.kind, self.msg = 0, kind, msg
    def generate_text(self, prompt, system=None, google_search=False):
        self.n += 1; raise GeminiError(self.kind, self.msg)


@pytest.fixture
def work(tmp_path):
    d = tmp_path / "shots"; shutil.copytree(ROOT / "sample_shots", d); return d

CFG = {"text_model": "t", "image_model": "i", "image_generation_enabled": False, "seconds_between_requests": 0, "has_key": True}


def test_limit_counts_failed_attempts(work, tmp_path):
    cl = AlwaysFails(msg="a")
    res = run(str(work), CFG, {}, client=cl, out_dir=str(tmp_path / "o"), limit=1, log=lambda *_: None)
    assert cl.n == 1 and res["counts"].get("failed") == 1 and res["counts"].get("skipped_limit", 0) >= 5


def test_three_identical_failures_stop_the_run(work, tmp_path):
    cl = AlwaysFails(msg="same problem")
    res = run(str(work), CFG, {}, client=cl, out_dir=str(tmp_path / "o"), log=lambda *_: None)
    assert cl.n == 3 and res["abort_reason"] and "3 times" in res["abort_reason"] and res["counts"].get("aborted", 0) >= 5


def test_no_model_error_stops_after_one(work, tmp_path):
    cl = AlwaysFails(kind="no_model", msg="No model worked")
    res = run(str(work), CFG, {}, client=cl, out_dir=str(tmp_path / "o"), log=lambda *_: None)
    assert cl.n == 1 and res["abort_reason"]


# ---- v0.3.1: quota handling, faster stops, write check -------------------------------------------------
DAILY = ("429 RESOURCE_EXHAUSTED. {'error': {'code': 429, 'message': 'You exceeded your current quota', 'details': "
         "[{'violations': [{'quotaId': 'GenerateRequestsPerDayPerProjectPerModel-FreeTier'}]}]}}")
MINUTE = "429 RESOURCE_EXHAUSTED. You exceeded your current quota. {'retryDelay': '34s'}"


def test_429_daily_vs_per_minute_are_told_apart():
    d, m = classify(Exception(DAILY)), classify(Exception(MINUTE))
    assert d.kind == "quota_daily" and d.fatal and not d.transient
    assert m.kind == "rate_limit" and m.retry_after == 34 and m.transient


def test_per_minute_429_waits_the_time_google_asked_and_default_retries_are_short():
    c = make_client({}); c.max_retries = 2
    waits, n = [], {"i": 0}
    c._sleep = waits.append
    def gen(model, contents, config):
        n["i"] += 1
        if n["i"] == 1: raise Exception(MINUTE)
        return SimpleNamespace(text="<svg/>", usage_metadata=None, candidates=[])
    c.client.models.generate_content = gen
    c.generate_text("hi")
    assert waits == [35] or (len(waits) == 1 and 34 < waits[0] <= 45)


def test_daily_quota_on_one_model_moves_on_and_is_skipped_for_the_rest_of_the_run(server):
    c = make_client({}, text_model="gemini-3.5-flash")
    orig = c.client.models.generate_content
    def gen(model, contents, config):
        if model == "gemini-3.5-flash": raise Exception(DAILY)
        return orig(model, contents, config)
    c.client.models.generate_content = gen
    _, u1, _ = c.generate_text("hi")
    assert u1["model"] != "gemini-3.5-flash" and "gemini-3.5-flash" in c.exhausted
    c.client.models.calls.clear(); c.generate_text("again")
    assert "gemini-3.5-flash" not in c.client.models.calls          # not asked again


def test_every_model_out_of_daily_quota_stops_the_run_with_a_clear_message(server):
    c = make_client({})
    c.client.models.generate_content = lambda model, contents, config: (_ for _ in ()).throw(Exception(DAILY))
    with pytest.raises(GeminiError) as ei:
        c.generate_text("hi")
    assert ei.value.kind == "quota_daily" and "resets daily" in str(ei.value)


def test_busy_with_no_fallback_configured_tries_the_next_listed_models(server):
    c = make_client({"gemini-2.5-flash": "busy"}); c.max_retries = 0
    _, u, _ = c.generate_text("hi")
    assert u["model"] != "gemini-2.5-flash"


def test_unwritable_output_folder_is_caught_before_any_api_call(work, tmp_path):
    cl = AlwaysFails()
    out = tmp_path / "ro"; out.mkdir()
    import cap.pipeline as pl
    real = pl.Path.write_text
    def deny(self, *a, **k):
        if self.name == ".cap_write_test": raise FileNotFoundError(2, "No such file or directory", str(self))
        return real(self, *a, **k)
    pl.Path.write_text = deny
    try:
        res = run(str(work), CFG, {}, client=cl, out_dir=str(out), log=lambda *_: None)
    finally:
        pl.Path.write_text = real
    assert cl.n == 0 and "Cannot write" in res["abort_reason"] and "Nothing was sent to Gemini" in res["abort_reason"]


def test_four_different_failures_in_a_row_stop_the_run(work, tmp_path):
    class Varied(AlwaysFails):
        def generate_text(self, prompt, system=None, google_search=False):
            self.n += 1; raise GeminiError("other", f"problem {self.n}")
    cl = Varied()
    res = run(str(work), CFG, {}, client=cl, out_dir=str(tmp_path / "o"), log=lambda *_: None)
    assert cl.n == 4 and "4 shots in a row" in res["abort_reason"]


def test_a_busy_spell_does_not_change_your_remembered_model(server):
    md.save_cache(chosen_text="gemini-2.5-flash")
    c = make_client({"gemini-2.5-flash": "busy"}, text_model="auto"); c.text_model = "gemini-2.5-flash"; c.max_retries = 0
    _, u, _ = c.generate_text("hi")
    assert u["model"] != "gemini-2.5-flash" and md.cached_text_model() == "gemini-2.5-flash" and c.text_model == "gemini-2.5-flash"


# ---- v0.3.2: nothing skipped; footage and photo shots get a placeholder SVG ----------------------------
class SvgClient:
    no_wait = True
    def __init__(self): self.prompts = []
    def generate_text(self, prompt, system=None, google_search=False):
        self.prompts.append(prompt)
        return "<svg xmlns='http://www.w3.org/2000/svg' viewBox='0 0 10 10'><rect width='10' height='10'/></svg>", {"model": "m"}, None


def _shot(d, name, vtype, prompt, script="[HOST]\nHello there."):
    (d / f"{name}.txt").write_text(f"{name}\nTime: 00:00:00 - 00:00:05\nVisual type: {vtype}\nWhy: shows the idea\n\nScript:\n{script}\n\nAI prompt:\n{prompt}\n", encoding="utf-8")


def test_every_shot_gets_an_svg_by_default_including_footage_and_photos(tmp_path):
    d = tmp_path / "s"; d.mkdir()
    _shot(d, "001_00-00-00_wave", "stock or AI-generated video", "Wide shot of powerful ocean waves crashing against a shoreline during golden hour, smooth drone movement tracking forward, 6 seconds")
    _shot(d, "002_00-00-05_creators", "still image", "Medium shot of two friendly creators smiling in a sunlit plant-filled office, still photo")
    _shot(d, "003_00-00-10_short", "b-roll", "city street")
    cl = SvgClient()
    cfg = {**CFG, "generate_every_shot": True}
    res = run(str(d), cfg, {}, client=cl, out_dir=str(tmp_path / "o"), log=lambda *_: None)
    assert res["counts"] == {"generated": 3}
    assert sorted(p.name for p in (tmp_path / "o").glob("*.svg")) == ["001_00-00-00_wave.svg", "002_00-00-05_creators.svg", "003_00-00-10_short.svg"]
    assert all("PLACEHOLDER FRAME" in p for p in cl.prompts)
    assert "drone movement" not in cl.prompts[0] and "6 seconds" not in cl.prompts[0]          # motion words are stripped for a still frame
    meta = json.loads((tmp_path / "o" / "001_00-00-00_wave.meta.json").read_text())
    assert meta["placeholder"] is True and meta["original_strategy"] == "none"


def test_slop_words_never_block_a_shot(tmp_path):
    d = tmp_path / "s"; d.mkdir()
    _shot(d, "001_00-00-00_a", "still image", "diverse group smiling warmly in a modern office, brightly lit, 8k masterpiece vibrant colors sunlit")
    cl = SvgClient()
    res = run(str(d), {**CFG, "generate_every_shot": True}, {}, client=cl, out_dir=str(tmp_path / "o"), log=lambda *_: None)
    assert res["counts"] == {"generated": 1}


def test_turning_the_option_off_restores_the_old_skips(tmp_path):
    d = tmp_path / "s"; d.mkdir()
    _shot(d, "001_00-00-00_a", "stock footage", "Wide shot of waves crashing on a shore at golden hour")
    _shot(d, "002_00-00-05_b", "still image", "Medium shot of two creators reviewing footage on a laptop in a plant-filled office")
    res = run(str(d), {**CFG, "generate_every_shot": False}, {}, client=SvgClient(), out_dir=str(tmp_path / "o"), log=lambda *_: None)
    assert res["counts"] == {"skipped_no_generation": 1, "skipped_image_disabled": 1}


def test_audio_and_research_rows_still_have_nothing_to_draw(tmp_path):
    d = tmp_path / "s"; d.mkdir()
    _shot(d, "001_00-00-00_a", "audio", "Upbeat music bed under the intro, fades at five seconds")
    res = run(str(d), {**CFG, "generate_every_shot": True}, {}, client=SvgClient(), out_dir=str(tmp_path / "o"), log=lambda *_: None)
    assert res["counts"] == {"skipped_no_generation": 1}


def test_real_png_still_made_when_images_are_on(tmp_path):
    d = tmp_path / "s"; d.mkdir()
    _shot(d, "001_00-00-00_a", "still image", "Medium shot of two creators reviewing footage on a laptop in a plant-filled office")
    class Img(SvgClient):
        def generate_image(self, prompt, aspect="16:9"):
            from PIL import Image; import io
            b = io.BytesIO(); Image.new("RGB", (4, 4)).save(b, "PNG"); return b.getvalue(), {"model": "i"}
    res = run(str(d), {**CFG, "generate_every_shot": True, "image_generation_enabled": True}, {}, client=Img(), out_dir=str(tmp_path / "o"), log=lambda *_: None)
    assert res["counts"] == {"generated": 1} and list((tmp_path / "o").glob("*.png"))


def test_images_without_quota_do_not_stop_the_run_they_become_svg_placeholders(tmp_path):
    d = tmp_path / "s"; d.mkdir()
    _shot(d, "001_00-00-00_a", "title card", "Title card reading Hello with a green border and a short subtitle line under it")
    _shot(d, "002_00-00-05_b", "still image", "Medium shot of two creators reviewing footage on a laptop in a plant-filled office")
    _shot(d, "003_00-00-10_c", "on-screen text", "Quote on screen: Every voice matters, white text on dark background")
    _shot(d, "004_00-00-15_d", "still image", "Close up of a hand holding a leaf in soft window light, still photo")
    class NoImg(SvgClient):
        imgs = 0
        def generate_image(self, prompt, aspect="16:9"):
            NoImg.imgs += 1
            raise GeminiError("quota_zero", "This model has no quota on your plan (limit: 0).")
    logs = []
    res = run(str(d), {**CFG, "generate_every_shot": True, "image_generation_enabled": True}, {}, client=NoImg(), out_dir=str(tmp_path / "o"), log=logs.append)
    assert res["counts"] == {"generated": 4} and not res["abort_reason"] and NoImg.imgs == 1       # asked Google for an image only once
    assert len(list((tmp_path / "o").glob("*.svg"))) == 4 and any("switched off for this run" in l for l in logs)


def test_images_without_quota_still_stop_when_placeholders_are_off(tmp_path):
    d = tmp_path / "s"; d.mkdir()
    _shot(d, "001_00-00-00_b", "still image", "Medium shot of two creators reviewing footage on a laptop in a plant-filled office")
    class NoImg(SvgClient):
        def generate_image(self, prompt, aspect="16:9"): raise GeminiError("quota_zero", "limit: 0")
    res = run(str(d), {**CFG, "generate_every_shot": False, "image_generation_enabled": True}, {}, client=NoImg(), out_dir=str(tmp_path / "o"), log=lambda *_: None)
    assert res["abort_reason"]
