"""0.7.9: CAP_Media / CAP_Processed layout and Resolve media paths."""
import re
import shutil
from pathlib import Path

from cap import layout
from cap.parser import scan_folder
from cap.resolve_meta import _file_url, write_metadata

ROOT = Path(__file__).resolve().parents[1]


def test_layout_helpers():
    p = Path("/p/proj")
    assert layout.root_of(p / "CAP_Media") == p and layout.root_of(p / "CAP_Processed") == p and layout.root_of(p) == p
    assert layout.export_dir_for(p / "CAP_Media") == p / "CAP_Processed"
    assert layout.export_dir_for(p / "old_shots") == p / "old_shots"          # old layout: beside the shots


def test_file_url_is_resolve_style():
    u = _file_url(Path("/tmp/My Project/a b.png"))
    assert u.startswith("file://localhost/") and "%20" in u and " " not in u and not u.startswith("file:///")


def test_meta_defaults_to_cap_processed_and_two_projects_do_not_collide(tmp_path):
    outs = []
    for name in ("one", "two"):
        media = tmp_path / name / "CAP_Media"
        shutil.copytree(ROOT / "sample_shots", media)
        pngs = tmp_path / name / "CAP_Media" / "resolve_media"
        pngs.mkdir()
        for s in scan_folder(media):
            (pngs / (Path(s["source_path"]).stem + ".png")).write_bytes(b"\x89PNG\r\n\x1a\n")
        write_metadata(str(media), {"fps": 24}, media_dir=str(pngs), log=lambda *_: None)
        proc = tmp_path / name / "CAP_Processed"
        assert {"timeline.xml", "timeline.edl", "markers.edl", "subtitle.srt", "RESOLVE_IMPORT_NOTES.txt"} <= {p.name for p in proc.iterdir()}
        outs.append(proc)
    assert "file://localhost/" in (outs[0] / "timeline.xml").read_text()
    assert str(tmp_path / "one") in (outs[0] / "timeline.xml").read_text().replace("%20", " ")
    assert str(tmp_path / "two") not in (outs[0] / "timeline.xml").read_text()
    notes = (outs[0] / "RESOLVE_IMPORT_NOTES.txt").read_text()
    assert "resolve_media" in notes and "Relink" in notes and "{media_dir_note}" not in notes
    assert not [p for p in (tmp_path / "one").iterdir() if p.is_file()]          # nothing loose in the project folder
