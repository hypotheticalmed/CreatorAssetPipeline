"""1.0.7: dialog + FX audio inside timeline.xml, storyboard sheet, hardened audio runs."""
import json, pathlib
import xml.dom.minidom as minidom
import pytest

from cap import dialog
from cap.demo import DemoAudio
from cap.gemini_client import GeminiError
from cap.resolve_meta import _place_audio, write_metadata
from cap.storyboard import build as build_sheet

SHOT = "{n}\nTime: {t}\nVisual type: still image\nWhy: w <b>\nScript:\n[HOST]\n{say}\n\nStyle: x\n\nAI prompt:\nthing\n"


def project(tmp_path):
    media = tmp_path / "CAP_Media"; media.mkdir()
    for i, (t, say) in enumerate([("00:00:00 - 00:00:05", "Hello there."), ("00:00:05 - 00:00:10", "Second line is here now.")], 1):
        stem = f"00{i}_{t[:8].replace(':', '-')}_s{i}"
        (media / f"{stem}.txt").write_text(SHOT.format(n=stem, t=t, say=say), encoding="utf-8")
    (tmp_path / "CAP_Processed").mkdir()
    (tmp_path / "CAP_Processed" / "audio_voices.json").write_text(json.dumps({"default": "v"}))
    return media


def test_mp3_seconds_reads_header():
    f = pathlib.Path(__file__).parent / "_t.mp3"
    f.write_bytes(DemoAudio()._silence(2.0))
    try:
        assert dialog.mp3_seconds(f) == pytest.approx(len(f.read_bytes()) / 16000, rel=0.01)
    finally:
        f.unlink()


def test_audio_in_timeline_xml_and_sheet(tmp_path):
    media = project(tmp_path)
    dialog.parse_audio_text(str(media), {}, dialog=True, fx=False, client=None)
    assert dialog.run_audio(str(media), {}, kind="dialog", client=DemoAudio())["generated"] == 2
    ex = tmp_path / "CAP_Processed"
    res = write_metadata(str(media), {"fps": 30}, export_dir=str(ex))
    assert res["dialog_clips"] == 2
    doc = minidom.parse(str(ex / "timeline.xml"))
    assert len(doc.getElementsByTagName("audio")) >= 2
    assert len([c for c in doc.getElementsByTagName("clipitem") if c.getAttribute("id").startswith("aclip")]) == 2
    assert "A1" in (ex / "audio_placement.txt").read_text()
    html = (ex / "storyboard.html").read_text(encoding="utf-8")
    assert "<audio" in html and "&lt;b&gt;" in html          # shot text is escaped, never injected
    assert "Hello there." in html and "../CAP_Media/" in html


def test_dialog_never_overlaps_and_fx_use_extra_lane():
    clips = [{"shot": "a", "seconds": 9.0}, {"shot": "b", "seconds": 2.0}]
    lanes = _place_audio(clips, 30, {"a": 0, "b": 5}, True)
    assert len(lanes) == 1 and lanes[0][1]["start"] == 270            # pushed to follow the long line
    fx = _place_audio([{"shot": "a", "seconds": 8.0}, {"shot": "b", "seconds": 3.0}], 30, {"a": 0, "b": 5}, False)
    assert len(fx) == 2 and fx[1][0]["start"] == 150                  # overlapping effect keeps its time on A3


class Limited:
    no_wait = True
    def __init__(self): self.calls = 0
    def speech(self, *a, **k):
        self.calls += 1
        raise GeminiError("rate_limit", "slow down")


def test_rate_limit_stops_the_run_early(tmp_path):
    media = project(tmp_path)
    (media / "003_00-00-10_s3.txt").write_text(SHOT.format(n="003", t="00:00:10 - 00:00:15", say="Third."), encoding="utf-8")
    dialog.parse_audio_text(str(media), {}, dialog=True, client=None)
    c = Limited()
    r = dialog.run_audio(str(media), {}, kind="dialog", client=c)
    assert c.calls == 2 and "limiting" in r["abort_reason"]


def test_tiny_or_json_reply_is_not_saved_as_audio(tmp_path):
    media = project(tmp_path)
    dialog.parse_audio_text(str(media), {}, dialog=True, client=None)
    class Bad(DemoAudio):
        def speech(self, *a, **k): return b'{"detail":"oops"}'
    r = dialog.run_audio(str(media), {}, kind="dialog", client=Bad())
    assert r["failed"] == 2 and not list((media / "dialog").glob("*.mp3"))
