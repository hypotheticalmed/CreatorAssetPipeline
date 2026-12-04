import json, re, xml.etree.ElementTree as ET
from pathlib import Path
import pytest
from cap import captions, ingest
from cap.resolve_meta import write_metadata, _timeline_xml, _timeline_edl


def test_spoken_text_strips_markdown_cues_and_speakers():
    raw = "[HOST]\n**What if** this worked? [Cut to: B-roll of the ocean]\nHOST: It does.\nMUSIC: swells\n(pause)\n_Really._"
    assert captions.spoken_text(raw) == "What if this worked?\nIt does.\nReally."


def test_caps_label_only_stripped_when_used_as_a_speaker_twice():
    scripts = ["CBD: what is it?", "BUDD: hello there", "BUDD: second line", "BUDD: third"]
    tags = captions.find_speaker_tags(scripts)
    assert "BUDD" in tags and "CBD" not in tags
    assert captions.spoken_text("BUDD: hello there", tags) == "hello there"
    assert captions.spoken_text("CBD: what is it?", tags) == "CBD: what is it?"


def test_only_deletes_guard():
    assert captions.only_deletes("Hello world, this is spoken now", "this is spoken")
    assert not captions.only_deletes("Hello world", "Hello brave world")
    assert not captions.only_deletes("Hello world", "world Hello")


class AI:
    no_wait = True
    def __init__(self, reply): self.reply = reply
    def generate_text(self, prompt, system=None, google_search=False):
        return json.dumps(self.reply), {}, None


def test_ai_filter_accepts_deletions_rejects_rewrites():
    items = {1: "Welcome back. Now showing the logo animation", 2: "Plain line", 3: "Third"}
    out = captions.ai_filter(items, AI({"1": "Welcome back.", "2": "Plain line extra", "3": ""}), log=lambda *_: None)
    assert out == {1: "Welcome back.", 3: ""}


@pytest.fixture
def shots(tmp_path):
    d = tmp_path / "shots"; d.mkdir()
    for i, (t, a, b) in enumerate([("[HOST]\n**Hello** there. [show logo]", "00:00:00", "00:00:04"), ("HOST: More words here", "00:00:04", "00:00:09")], 1):
        (d / f"00{i}_{a.replace(':','-')}_s{i}.txt").write_text(f"s{i}\nTime: {a} - {b}\nVisual type: animated graphic\nWhy: a|b reason\n\nScript:\n{t}\n\nAI prompt:\nx\n", encoding="utf-8")
    media = tmp_path / "media"; media.mkdir()
    from PIL import Image
    for p in d.glob("*.txt"):
        Image.new("RGB", (192, 108), "white").save(media / (p.stem + ".png"))
    return d, media, tmp_path / "exports"


def test_meta_outputs(shots):
    d, media, ex = shots
    r = write_metadata(str(d), {"fps": 30, "timeline_start_tc": "01:00:00:00"}, export_dir=str(ex), media_dir=str(media))
    assert r["clips"] == 2 and not r["missing_media"]
    srt = (ex / "subtitle.srt").read_text(encoding="utf-8")
    assert "**" not in srt and "[" not in srt and "HOST" not in srt and "Hello there." in srt
    mk = (ex / "markers.edl").read_text()
    assert "|M:001_00-00-00_s1 - animated-graphic: a/b reason" in mk and "|" not in mk.split("|M:")[1].split("|D:")[0]
    edl = (ex / "timeline.edl").read_text()
    assert "001  AX       V     C        00:00:00:00 00:00:04:00 01:00:00:00 01:00:04:00" in edl
    assert "* FROM CLIP NAME: 001_00-00-00_s1.png" in edl
    root = ET.fromstring((ex / "timeline.xml").read_text().split("\n", 2)[2])
    tracks = root.findall("./sequence/media/video/track")
    assert len(tracks) == 2 and not tracks[0].findall("clipitem") and len(tracks[1].findall("clipitem")) == 2
    c = tracks[1].findall("clipitem")[1]
    assert c.find("start").text == "120" and c.find("end").text == "270" and c.find("file/pathurl").text.startswith("file://")
    assert root.find("./sequence/timecode/string").text == "01:00:00:00"
    notes = (ex / "RESOLVE_IMPORT_NOTES.txt").read_text()
    assert "01:00:00:00" in notes and "VIDEO TRACK 2" in notes and "svg" in notes.lower()


def test_meta_with_ai_captions(shots):
    d, media, ex = shots
    r = write_metadata(str(d), {"fps": 30}, export_dir=str(ex), media_dir=str(media), client=AI({"1": "Hello there.", "2": "More words"}))
    assert r["captions_ai_edited"] >= 1
    assert "More words\n" in (ex / "subtitle.srt").read_text(encoding="utf-8")


def test_missing_media_is_reported_not_fatal(shots):
    d, media, ex = shots
    (media / "002_00-00-04_s2.png").unlink()
    r = write_metadata(str(d), {"fps": 30}, export_dir=str(ex), media_dir=str(media))
    assert r["clips"] == 1 and r["missing_media"] == ["002_00-00-04_s2"]


def test_bibliography_split_and_sources_file(tmp_path):
    text = "[HOST]\n" + "Some spoken line about kratom and research. " * 6 + "\n\nReferences\n1. Smith J. Study of X. 2020. https://doi.org/10.1/abc\n2. Lee K. Another. 2021.\n"
    body, refs = ingest.split_references(text)
    assert "Smith" not in body and "Smith" in refs
    f = tmp_path / "s.txt"; f.write_text(text, encoding="utf-8")

    class P:
        no_wait = True
        def generate_text(self, prompt, system=None, google_search=False):
            nums = [int(x) for x in re.findall(r"^\[(\d+)\]", prompt, re.M)]
            return json.dumps([{"start": nums[0], "end": nums[-1], "visual_type": "still image", "slug": "a", "prompt": "p", "rationale": "r"}]), {}, None
    info = ingest.build(str(f), None, P(), log=lambda *_: None)
    out = Path(info["processed"])
    assert (out / "sources.txt").exists() and "doi.org" in (out / "sources.txt").read_text() and info["sources_lines"] == 2
    assert "Smith" not in (out / "master_shot_list.csv").read_text(encoding="utf-8-sig")


def test_a_short_sources_word_in_the_body_is_not_a_bibliography():
    body, refs = ingest.split_references("Intro line one two three four five.\nSources\nOnly one line after")
    assert refs == ""


def test_pdf_reader_auto_installs_then_reads(monkeypatch, tmp_path):
    import builtins, sys
    real = builtins.__import__
    calls = {"installed": False}
    def fake_import(name, *a, **k):
        if name == "pypdf" and not calls["installed"]:
            raise ImportError("no pypdf")
        return real(name, *a, **k)
    monkeypatch.setattr(builtins, "__import__", fake_import)
    monkeypatch.setattr(ingest, "_auto_install", lambda pkg: calls.update(installed=True) or True)
    p = tmp_path / "a.pdf"; p.write_bytes(b"%PDF-1.4 not really")
    with pytest.raises(ingest.IngestError) as e:       # installs, then fails on the bogus file (not on the missing add-on)
        ingest.read_script(str(p))
    assert calls["installed"] and "add-on" not in str(e.value)
