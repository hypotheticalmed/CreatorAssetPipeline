import json, os, shutil, sys, time
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))
import pytest
from cap import brand_context as bc
from cap import __version__, ENGINE
from cap.cli import main as cli_main
from cap.config import load_config
from cap.pipeline import run
from cap.demo import DemoClient

ROOT = Path(__file__).resolve().parents[1]
SAMPLES = ROOT / "sample_shots"
CFG = {"text_model": "t", "image_model": "i", "image_generation_enabled": True, "cost_per_image_usd": 0.039,
       "seconds_between_requests": 0, "has_key": True}


@pytest.fixture
def work(tmp_path):
    d = tmp_path / "shots"; shutil.copytree(SAMPLES, d); return d


def test_engine_identity():
    assert ENGINE == "python" and __version__.startswith(("0.", "1."))


def test_brand_assembly_and_budget():
    c = bc.build_brand_context("Chart", "documentary", env={})
    assert c["modules"] == ["core", "type:chart", "series:documentary"] and "#119B15" in c["text"] and c["tokens"] < 700


def test_brand_off_every_way(monkeypatch):
    for v in ("off", "0", "false", "NO"):
        assert bc.build_brand_context("chart", env={"CAP_BRAND_CONTEXT": v})["text"] == ""
    assert bc.build_brand_context("chart", env={}, enabled=False)["text"] == ""
    assert bc.build_brand_context("chart", env={}, style={"brand_context": {"enabled": False}})["text"] == ""
    assert bc.brand_enabled({"brand_context": {"enabled": False}}, env={"CAP_BRAND_CONTEXT": "on"}) is True   # env beats style
    assert bc.brand_enabled({}, env={}) is True


def test_fresh_style_keeps_only_technical_keys():
    st = {"channel_type": "x", "style_suffix": "y", "target_resolution": "3840x2160", "fps": 30}
    assert bc.fresh_style(st, False) == {"target_resolution": "3840x2160", "fps": 30}
    assert bc.fresh_style(st, True) is st


def test_missing_or_bad_card_never_blocks(tmp_path, monkeypatch):
    monkeypatch.setenv("CAP_BRAND_CARD", str(tmp_path / "nope.json"))
    assert bc.build_brand_context("chart")["reason"] == "no-card"
    bad = tmp_path / "bad.json"; bad.write_text("{ nope"); monkeypatch.setenv("CAP_BRAND_CARD", str(bad))
    assert bc.build_brand_context("chart")["reason"] == "invalid-card"


def test_out_dir_keeps_filenames_and_leaves_shot_folder_clean(work, tmp_path):
    out = tmp_path / "elsewhere"
    run(str(work), CFG, {}, client=DemoClient(), out_dir=str(out), log=lambda *_: None)
    assert (out / "004_00-00-36_collaboration-steps.svg").exists()
    assert (out / "004_00-00-36_collaboration-steps.meta.json").exists()
    assert (out / "cap_run_log.jsonl").exists()
    assert not list(work.glob("*.svg")) and not list(work.glob("*.meta.json"))


def test_default_is_beside_the_shot_files(work):
    run(str(work), CFG, {}, client=DemoClient(), log=lambda *_: None)
    assert (work / "004_00-00-36_collaboration-steps.svg").exists()


def test_sidecar_records_brand_context_and_model(work, tmp_path):
    run(str(work), CFG, {}, client=DemoClient(), out_dir=str(tmp_path / "o"), log=lambda *_: None, brand=True, series="cannabliss")
    m = json.loads((tmp_path / "o" / "004_00-00-36_collaboration-steps.meta.json").read_text())
    assert m["brand_context"]["enabled"] is True and "series:cannabliss" in m["brand_context"]["modules"] and m["model"] == "demo"
    run(str(work), CFG, {}, client=DemoClient(), out_dir=str(tmp_path / "f"), log=lambda *_: None, brand=False)
    f = json.loads((tmp_path / "f" / "004_00-00-36_collaboration-steps.meta.json").read_text())
    assert f["brand_context"]["enabled"] is False and f["brand_context"]["tokens"] == 0


def test_fresh_mode_strips_style_suffix_from_the_prompt(work, tmp_path):
    seen = []
    class Spy(DemoClient):
        def generate_text(self, prompt, system=None, google_search=False):
            seen.append((prompt, system)); return super().generate_text(prompt, system, google_search)
    style = {"style_suffix": "SUFFIX-MARKER", "target_resolution": "3840x2160"}
    run(str(work), CFG, style, client=Spy(), out_dir=str(tmp_path / "a"), log=lambda *_: None, brand=True, limit=1, only=["004"])
    run(str(work), CFG, style, client=Spy(), out_dir=str(tmp_path / "b"), log=lambda *_: None, brand=False, limit=1, only=["004"])
    assert "SUFFIX-MARKER" in seen[0][0] and "BRAND CONTEXT" in seen[0][1]
    assert "SUFFIX-MARKER" not in seen[1][0] and "BRAND CONTEXT" not in (seen[1][1] or "")


def test_cli_version_and_selftest(capsys):
    assert cli_main(["version"]) == 0
    assert "engine: python" in capsys.readouterr().out
    assert cli_main(["selftest"]) == 0
    assert "SELFTEST: 10/10 passed" in capsys.readouterr().out


def test_cli_scan_out_and_demo(work, tmp_path, monkeypatch, capsys):
    monkeypatch.setenv("CAP_OFFLINE_DEMO", "1")
    out = tmp_path / "o"
    assert cli_main(["scan", str(work), "--out", str(out), "--brand", "off"]) == 0
    assert (out / "004_00-00-36_collaboration-steps.svg").exists()
    assert cli_main(["meta", str(work), "--out", str(out), "--export-dir", str(tmp_path / "x")]) == 0
    assert (tmp_path / "x" / "markers.edl").exists()


def test_env_overrides(monkeypatch):
    monkeypatch.setenv("CAP_IMAGE_GENERATION", "1"); monkeypatch.setenv("CAP_TEXT_MODEL", "m1"); monkeypatch.setenv("CAP_FALLBACK_MODELS", "a, b")
    c = load_config()
    assert c["image_generation_enabled"] is True and c["text_model"] == "m1" and c["fallback_text_models"] == ["a", "b"]
