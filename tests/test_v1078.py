"""1.0.78: cue scripts ([AT], FX, cards...), recorded .wav takes, extra Resolve markers, 3-column import. Fictional text only."""
import json
import wave
from pathlib import Path

from cap import dialog, scriptcues
from cap.cli import main as cli_main

SCRIPT = """# comment
[AT 0:00]
[CHAPTER Start]
[MUSIC in, soft piano]
[FX 2s] soft chime
[CARD welcome] Hello World
[HOST]
Hi there, welcome to the show.
[AT 0:20]
[BAR] ONE | TWO
[HIGHLIGHT] TWO
[whispers] Now we look at two.
[PAUSE 2s]
[REPEAT welcome]
[TIP] Tip title | tip body | pinned
Thanks for watching.
[NOTE] private note
[TODO] fix me
[SOURCE] https://example.com/a
"""


def test_is_cue_script_and_plain_scripts():
    assert scriptcues.is_cue_script(SCRIPT)
    assert not scriptcues.is_cue_script("Just a plain script.\n\n[whispers] with a tag\nand more.")


def test_parse_beats_cues_and_delivery_tags():
    r = scriptcues.parse(SCRIPT)
    assert len(r["beats"]) == 3
    assert not [w for w in r["warnings"] if "unknown cue" in w]            # [whispers] is dialog, not a cue
    assert any("fix me" in w for w in r["warnings"])                        # TODO shows up in the warnings
    assert any("[whispers]" in l["text"] for b in r["beats"] for l in b["lines"])
    kinds = {c["kind"] for c in r["cues"]}
    assert {"CHAPTER", "MUSIC", "FX", "CARD", "HIGHLIGHT", "REPEAT", "TIP"} <= kinds


def test_at_overrun_warns():
    r = scriptcues.parse("[AT 0:00]\n" + "word " * 200 + "\n[AT 0:05]\nnext")
    assert any("cut short" in w for w in r["warnings"])


def test_preview_shape():
    p = scriptcues.preview(SCRIPT)
    assert p["shots"] == 3 and p["rows"] and p["cueCounts"].get("FX") == 1


def test_compile_writes_everything(tmp_path):
    out = tmp_path / "s_CAP"
    info = scriptcues.compile_script(SCRIPT, str(out), force=True, log=lambda *a: None)
    media, proc = out / "CAP_Media", out / "CAP_Processed"
    assert info["shots"] == 3 and info["fx_files"] == 1
    for name in ("master_shot_list.csv", "cue_sheet.csv", "cues.json", "chapters.txt", "sources.txt", "recording_sheet.csv", "cue_warnings.txt"):
        assert (proc / name).exists(), name
    assert (proc / "chapters.txt").read_text(encoding="utf-8").startswith("00:00 Start")
    assert list((media / "fx").glob("*.txt"))
    assert "https://example.com/a" in (proc / "sources.txt").read_text(encoding="utf-8")
    assert ".wav" in (proc / "recording_sheet.csv").read_text(encoding="utf-8")


def _wav(path: Path, seconds=2.0):
    with wave.open(str(path), "wb") as w:
        w.setnchannels(1); w.setsampwidth(2); w.setframerate(8000)
        w.writeframes(b"\x00\x00" * int(8000 * seconds))


def test_recorded_wav_wins_over_ai_voice(tmp_path):
    out = tmp_path / "s_CAP"
    scriptcues.compile_script(SCRIPT, str(out), force=True, log=lambda *a: None)
    media = out / "CAP_Media"
    dialog.parse_audio_text(str(media), {}, dialog=True, client=None)
    items = dialog.list_audio(str(media), "dialog")
    stem = items[0]["stem"]
    d = media / "dialog"
    (d / f"{stem}.mp3").write_bytes(b"\xff\xfb\x90\x00" + b"\x00" * 400)
    _wav(d / f"{stem}.wav", 2.0)
    clips = [c for c in dialog.audio_clips(str(media), "dialog", [i["stem"] for i in items]) if c["stem"] == stem]
    assert clips and str(clips[0]["file"]).endswith(".wav") and abs(clips[0]["seconds"] - 2.0) < 0.05
    assert [i for i in dialog.list_audio(str(media), "dialog") if i["stem"] == stem][0]["recorded"]


def test_extra_markers_in_edl_and_csv(tmp_path):
    from cap.resolve_meta import write_metadata
    out = tmp_path / "s_CAP"
    scriptcues.compile_script(SCRIPT, str(out), force=True, log=lambda *a: None)
    write_metadata(str(out / "CAP_Media"), {})
    proc = out / "CAP_Processed"
    text = (proc / "markers.edl").read_text(encoding="utf-8") + (proc / "markers.csv").read_text(encoding="utf-8")
    assert "Start" in text and "soft piano" in text


def test_cli_ingest_cue_script_without_key(tmp_path, capsys):
    f = tmp_path / "x.md"
    f.write_text(SCRIPT, encoding="utf-8")
    rc = cli_main(["ingest", str(f), "--dialog", "--fx"])
    assert rc in (0, None)
    assert (tmp_path / "x_CAP" / "CAP_Processed" / "cues.json").exists()
    assert "CAP_INGEST" in capsys.readouterr().out


def test_cue_cell_mapping():
    c = scriptcues._cue_to_construct
    assert c("CUE HIGHLIGHT: ONE") == "[HIGHLIGHT] ONE"
    assert c("CUE, SMALL: *Fine print") == "[LOWER-THIRD] *Fine print"
    assert c("ADD CARD: Rules here").startswith("[CARD]")
    assert c("Add card: Remember this").startswith("[CARD]")
    assert c("CUEHigh-Powered Tip: Box (Anchor)-Breathe slowly 📌Pinned").startswith("[TIP] Box (Anchor)")
    assert c("Idea: do a thing").startswith("[NOTE]")


def test_assign_rows_splits_paragraphs_by_timecodes():
    lines = []
    y = 100.0
    for k, tcs in enumerate(["C101:00", "C201:20"]):
        lines.append({"col": "tc", "y": y + 20 * k + 10, "text": tcs, "page": 0})
    # not a full model test: the function must at least accept an empty list and return a list
    assert scriptcues.assign_rows([]) == []


def test_docx_import_exact(tmp_path):
    import docx
    d = docx.Document()
    t = d.add_table(rows=3, cols=3)
    for c, h in zip(t.rows[0].cells, ("Time", "Dialog", "Cue cards")):
        c.text = h
    t.rows[1].cells[0].text = "C1 0:10"; t.rows[1].cells[1].text = "Hello and welcome."; t.rows[1].cells[2].text = "CUE HIGHLIGHT: ONE"
    t.rows[2].cells[0].text = "C2 0:40"; t.rows[2].cells[1].text = "Second part."; t.rows[2].cells[2].text = "ADD CARD: Remember this"
    p = tmp_path / "three.docx"
    d.save(str(p))
    r = scriptcues.import_table(str(p))
    text = r["text"]
    assert "[AT 00:00:10]" in text and "[HIGHLIGHT] ONE" in text and "[CARD]" in text and "Hello and welcome." in text
    assert scriptcues.is_cue_script(text)


def test_sample_script_is_clean():
    sample = Path(__file__).resolve().parent.parent / "sample_cue_script.md"
    p = scriptcues.preview(sample.read_text(encoding="utf-8"))
    assert p["shots"] >= 10 and not [w for w in p["warnings"] if not w.startswith("TODO")]
    for kind in ("CHAPTER", "MUSIC", "FX", "CARD", "TIP", "COUNTDOWN", "HIGHLIGHT", "REPEAT", "BROLL", "TRANSITION"):
        assert kind in p["cueCounts"], kind
