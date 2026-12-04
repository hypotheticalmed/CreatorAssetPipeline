"""Provider scaffold + v0.4 engine additions (estimate, summary, pick-image)."""
import json, subprocess, sys, os, pathlib
import pytest
from cap import providers
from cap.providers.base import ERROR_KINDS, ProviderNotAvailable
from cap.config import load_config

ROOT = pathlib.Path(__file__).resolve().parents[1]


def run_cli(*args, env=None):
    e = dict(os.environ, CAP_OFFLINE_DEMO="1", PYTHONPATH=str(ROOT / "src"))
    e.update(env or {})
    return subprocess.run([sys.executable, str(ROOT / "run_cap.py"), *args], capture_output=True, text=True, env=e, cwd=ROOT)


def test_registry_lists_all_three_implemented_claude_text_only():
    r = providers.REGISTRY
    assert all(r[k]["implemented"] for k in ("gemini", "anthropic", "openai"))
    assert "image" not in r["anthropic"]["capabilities"]


@pytest.mark.parametrize("name", ["copilot", "nope"])
def test_unknown_providers_raise_clearly(name):
    cfg = dict(load_config(), provider=name)
    with pytest.raises(ProviderNotAvailable):
        providers.get_client(cfg)


def test_error_kinds_cover_gemini_client():
    for k in ("overloaded", "rate_limit", "quota_daily", "quota_zero", "auth", "model_gone", "no_model", "safety", "empty", "other"):
        assert k in ERROR_KINDS


def test_estimate_and_summary(tmp_path):
    shots = tmp_path / "shots"; shots.mkdir()
    (shots / "001_00-00-05_intro.txt").write_text("Visual type: infographic\nPrompt: a simple heart diagram\n", encoding="utf-8")
    out = tmp_path / "out"
    r = run_cli("estimate", str(shots), "--out", str(out))
    assert r.returncode == 0, r.stderr
    est = json.loads(r.stdout.strip().splitlines()[-1])
    assert est["shots"] >= 1 and "est_seconds" in est and "would_generate" in est
    r = run_cli("scan", str(shots), "--out", str(out))
    line = [l for l in r.stdout.splitlines() if l.startswith("CAP_SUMMARY ")]
    assert line, r.stdout + r.stderr
    s = json.loads(line[0][len("CAP_SUMMARY "):])
    assert s["total"] >= 1 and "failed_shots" in s and "models" in s


def test_provider_planned_message_is_clean():
    r = run_cli("doctor", env={"CAP_PROVIDER": "nope"})
    assert "Traceback" not in r.stderr
