import io, json, shutil, sys
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))

import pytest
from cap.parser import parse_shot_text, parse_shot_file, scan_folder
from cap.filenames import output_path
from cap.pipeline import run
from cap.gemini_client import GeminiError, classify
from cap.resolve_meta import write_metadata
from cap.feedback import import_edl, parse_edl
from cap.factcheck import domain_allowed, audit_declared_sources
from cap.config import load_style, load_approved_sources
from cap.csv_import import import_master_csv

SAMPLES = Path(__file__).resolve().parents[1] / "sample_shots"
import os
REAL_CSV = Path(os.environ.get("CAP_REAL_CSV", "master_shot_list.csv"))  # optional: set CAP_REAL_CSV to run the real-data test
SVG = '<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 1920 1080"><text x="10" y="50">Hi</text></svg>'


class FakeClient:
    def __init__(self): self.calls = []
    def generate_text(self, prompt, system=None, google_search=False):
        self.calls.append("text"); return "```svg\n" + SVG + "\n```", {"prompt_tokens": 10}, None
    def generate_image(self, prompt, aspect="16:9"):
        from PIL import Image
        self.calls.append("image"); b = io.BytesIO(); Image.new("RGB", (64, 36), "red").save(b, "JPEG")
        return b.getvalue(), {}


CFG = {"generate_every_shot": False, "text_model": "t", "image_model": "i", "image_generation_enabled": True, "cost_per_image_usd": 0.039,
       "seconds_between_requests": 0, "has_key": True}


@pytest.fixture
def work(tmp_path):
    d = tmp_path / "shots"; shutil.copytree(SAMPLES, d); return d


def test_parser_chatgpt_layout():
    s = parse_shot_file(next(SAMPLES.glob("001_*.txt")))
    assert s["name"] == "001_00-00-00_opening-question"
    assert s["visual_type"] == "still-image" and s["strategy"] == "image"
    assert s["start_tc"] == "00:00:00" and s["end_tc"] == "00:00:12"
    assert "wooden kitchen table" in s["prompt"] and "[HOST]" in s["script"]


def test_parser_spec_layout():
    t = "Shot Name: x\nVisual Type: chart\nFallback: none\nWhy: w\nScript: line1\nline2\nAI Prompt: p\nFacts: f\nSources: cdc.gov\nNotes: n"
    s = parse_shot_text(t, stem="012_00-01-35_doctor-shortage")
    assert s["visual_type"] == "chart" and s["script"] == "line1\nline2"
    assert s["start_tc"] == "00:01:35" and any("differs" in w for w in s["warnings"])


def test_filename_preservation():
    assert output_path("a/012_00-01-35_doctor-shortage.txt", "png").name == "012_00-01-35_doctor-shortage.png"


def test_pipeline_end_to_end(work):
    fc = FakeClient()
    res = run(str(work), CFG, load_style(), client=fc, log=lambda *_: None)
    c = res["counts"]
    assert c["generated"] == 10          # 1 image + 9 svg; 013 blocked as bad prompt
    assert c["skipped_bad_prompt"] == 1
    assert c["skipped_no_generation"] == 2
    assert c["skipped_duplicate_prompt"] == 1
    for stem in ("001_00-00-00_opening-question", "004_00-00-36_collaboration-steps"):
        assert (work / f"{stem}.meta.json").exists() and (work / f"{stem}.score.json").exists()
    assert (work / "001_00-00-00_opening-question.png").read_bytes()[:4] == b"\x89PNG"   # JPEG converted to PNG
    assert (work / "004_00-00-36_collaboration-steps.svg").read_text().startswith("<svg")
    # rerun costs nothing
    fc2 = FakeClient(); run(str(work), CFG, load_style(), client=fc2, log=lambda *_: None)
    assert fc2.calls == []


def test_dry_run_makes_no_calls_or_files(work):
    fc = FakeClient()
    res = run(str(work), CFG, load_style(), dry_run=True, client=fc, log=lambda *_: None)
    assert fc.calls == [] and not list(work.glob("*.png")) and res["est_cost_usd"] > 0


def test_image_disabled_by_default(work):
    cfg = {**CFG, "image_generation_enabled": False}
    res = run(str(work), cfg, load_style(), client=FakeClient(), log=lambda *_: None)
    assert res["counts"]["skipped_image_disabled"] == 3 and not list(work.glob("*.png"))


def test_fatal_error_stops_run(work):
    class Dead(FakeClient):
        def generate_text(self, *a, **k): raise GeminiError("auth", "bad key")
    res = run(str(work), CFG, load_style(), client=Dead(), log=lambda *_: None)
    assert res["abort_reason"] and res["counts"].get("failed") == 1


def test_error_classification():
    assert classify(Exception("429 RESOURCE_EXHAUSTED limit: 0, model: x")).kind == "quota_zero"
    assert classify(Exception("429 RESOURCE_EXHAUSTED")).kind == "rate_limit"
    assert classify(Exception("API key not valid")).kind == "auth"


def test_resolve_metadata(work):
    run(str(work), CFG, load_style(), client=FakeClient(), log=lambda *_: None)
    r = write_metadata(str(work), load_style())
    assert r["shots"] == 14 and r["subtitles"] == 14
    srt = (work / "subtitle.srt").read_text(encoding="utf-8")
    assert "00:00:00,000 --> 00:00:12,000" in srt and "[HOST]" not in srt
    edl = (work / "markers.edl").read_text()
    assert "01:00:00:00" in edl and "|M:001_00-00-00_opening-question" in edl
    assert "001_00-00-00_opening-question.png" in (work / "timeline.csv").read_text(encoding="utf-8-sig")


def test_edl_feedback(work):
    run(str(work), CFG, load_style(), client=FakeClient(), log=lambda *_: None)
    edl = ("TITLE: t\nFCM: NON-DROP FRAME\n\n"
           "001  AX  V  C  00:00:00:00 00:00:05:00 01:00:00:00 01:00:05:00\n* FROM CLIP NAME: 001_00-00-00_opening-question.png\n\n"
           "002  AX  V  C  00:00:00:00 00:00:02:15 01:00:05:00 01:00:07:15\n* FROM CLIP NAME: 004_00-00-36_collaboration-steps.svg\n")
    p = work / "t.edl"; p.write_text(edl)
    rep = import_edl(str(work), str(p), 30, log=lambda *_: None)
    used = {u["shot"]: u for u in rep["used"]}
    assert used["001_00-00-00_opening-question"]["screen_time_sec"] == 5.0
    assert used["004_00-00-36_collaboration-steps"]["screen_time_sec"] == 2.5
    score = json.loads((work / "002_00-00-12_mission-title.score.json").read_text())
    assert score["used"] is False


def test_approved_sources():
    ap = load_approved_sources()
    assert domain_allowed("https://www.cdc.gov/x", ap) and domain_allowed("pubmed.ncbi.nlm.nih.gov", ap)
    assert not domain_allowed("https://notcdc.gov.evil.com", ap)
    assert not domain_allowed("https://randomblog.com", ap)
    assert not domain_allowed("evilcdc.gov.example.com", ap)


@pytest.mark.skipif(not REAL_CSV.exists(), reason="real CSV not available")
def test_real_csv_roundtrip(tmp_path):
    names = import_master_csv(str(REAL_CSV), str(tmp_path))
    assert len(names) == 33
    shots = scan_folder(tmp_path)
    assert len(shots) == 33 and all(s["prompt"] for s in shots)
    assert shots[2]["notes"].startswith("NEEDS REAL SOURCED ASSET")


def test_clean_motion():
    from cap.generators import clean_motion
    out = clean_motion("Kinetic text on a dark background, subtle glow, 5-second duration")
    assert "second" not in out and out.endswith("glow")
    assert "tripod" not in clean_motion("Wide shot of a room, steady tripod shot, 4 seconds")


# ---------------- v0.2: reliability -----------------
class _Models:
    def __init__(self, plan): self.plan, self.calls = list(plan), []
    def generate_content(self, model, contents, config):
        self.calls.append(model)
        step = self.plan.pop(0)
        if isinstance(step, Exception): raise step
        class R: text = step; usage_metadata = None; candidates = []
        return R()


def _client(plan, fallbacks=("lite-model",), retries=2):
    from cap.gemini_client import GeminiClient
    import types as _t
    c = GeminiClient.__new__(GeminiClient)
    c._types = _t.SimpleNamespace(GenerateContentConfig=lambda **k: k, Tool=lambda **k: k, GoogleSearch=lambda: None)
    c.client = _t.SimpleNamespace(models=_Models(plan))
    c.text_model, c.image_model, c.fallback_models, c.max_retries = "main-model", "img", list(fallbacks), retries
    c.auto_text = c.auto_image = False; c.api_key = "k"
    c.log, c.sleeps = (lambda *_: None), []
    c._sleep = c.sleeps.append
    return c


BUSY = Exception("503 UNAVAILABLE. {'error': {'code': 503, 'message': 'This model is currently experiencing high demand.', 'status': 'UNAVAILABLE'}}")


def test_503_is_classified_as_overloaded_not_other():
    e = classify(BUSY)
    assert e.kind == "overloaded" and e.transient and not e.fatal and "not a problem with your key" in str(e)


def test_busy_then_success_retries_with_waits():
    c = _client([BUSY, BUSY, "ok"])
    text, usage, _ = c.generate_text("hi")
    assert text == "ok" and usage["model"] == "main-model" and len(c.sleeps) == 2 and c.sleeps[1] > c.sleeps[0] - 2


def test_busy_everywhere_falls_back_then_succeeds():
    c = _client([BUSY, BUSY, BUSY, "from-lite"], retries=2)      # main: 1 try + 2 retries, then fallback model
    text, usage, _ = c.generate_text("hi")
    assert text == "from-lite" and usage["model"] == "lite-model"
    assert c.client.models.calls == ["main-model"] * 3 + ["lite-model"]


def test_all_models_busy_raises_overloaded():
    c = _client([BUSY] * 3 + [BUSY] * 2, retries=2)
    with pytest.raises(GeminiError) as ei: c.generate_text("hi")
    assert ei.value.kind == "overloaded"


def test_auth_and_quota_never_retry_or_fall_back():
    for msg, kind in [("API key not valid", "auth"), ("429 RESOURCE_EXHAUSTED limit: 0", "quota_zero")]:
        c = _client([Exception(msg)])
        with pytest.raises(GeminiError) as ei: c.generate_text("hi")
        assert ei.value.kind == kind and c.client.models.calls == ["main-model"] and not c.sleeps


def test_pipeline_aborts_after_three_consecutive_busy_failures(work):
    class Busy(FakeClient):
        def generate_text(self, *a, **k): raise GeminiError("overloaded", "busy")
    res = run(str(work), CFG, load_style(), client=Busy(), log=lambda *_: None)
    assert res["abort_reason"] and "busy" in res["abort_reason"].lower()
    assert res["counts"].get("failed") == 3
