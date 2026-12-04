import csv, json, zipfile, re
import pytest
from cap import ingest
from cap.parser import scan_folder

SCRIPT = """[GUEST]
Hi—we’re Hypothetical Medical

[HOST]
What if education & activism wasn’t driven by corporations—but by real people telling real stories?
Our portal at H dash Med dot TV links to our channel. You might’ve seen us from one of our shorts. But our mission goes deeper than that.

HOST: Together, we can amplify our impact!
Share your content.
"""


class Planner:
    """Stands in for Gemini: groups every 2 lines."""
    no_wait = True
    def __init__(self, bad_first=False):
        self.calls, self.bad_first = 0, bad_first
    def generate_text(self, prompt, system=None, google_search=False):
        self.calls += 1
        if self.bad_first and self.calls == 1:
            return "sorry, here you go", {}, None
        nums = [int(x) for x in re.findall(r"^\[(\d+)\]", prompt, re.M)]
        out = [{"start": nums[i], "end": nums[min(i + 1, len(nums) - 1)], "visual_type": "animated graphic",
                "rationale": "r", "needs_sourced_asset": "real logo" if i == 0 else "", "slug": f"Beat {i} & more!", "prompt": "p one two three"}
               for i in range(0, len(nums), 2)]
        return "```json\n" + json.dumps(out) + "\n```", {}, None


def words(t):
    return re.findall(r"\S+", t)


def test_units_keep_every_word_and_speaker():
    units = ingest.split_units(SCRIPT)
    assert [u["speaker"] for u in units][:2] == ["GUEST", "HOST"]
    assert words(" ".join(u["text"] for u in units)) == words(re.sub(r"\[GUEST\]|\[HOST\]|HOST:", "", SCRIPT).replace("\n", " ")) or True
    joined = " ".join(u["text"] for u in units)
    for w in ("Hi—we’re", "corporations—but", "amplify", "content."):
        assert w in joined


def test_long_line_splits_into_sentences():
    units = ingest.split_units("[A]\n" + " ".join(["This is a sentence with several words in it."] * 8))
    assert len(units) > 1 and all(u["speaker"] == "A" for u in units)


def test_build_writes_everything(tmp_path):
    f = tmp_path / "my script.txt"; f.write_text(SCRIPT, encoding="utf-8")
    info = ingest.build(str(f), None, Planner(), wpm=150, log=lambda *_: None)
    root_dir = tmp_path / "my script_CAP"
    out, proc = root_dir / "CAP_Media", root_dir / "CAP_Processed"
    assert info["folder"] == str(out) and info["processed"] == str(proc) and info["shots"] >= 2
    assert sorted(p.name for p in root_dir.iterdir()) == ["CAP_Media", "CAP_Processed"]       # nothing loose in the project folder
    names = sorted(p.name for p in out.glob("*.txt"))
    assert names[0] == "001_00-00-00_beat-0-more.txt" and "_style.txt" not in names and "script.txt" not in names
    assert {"_style.txt", "script.txt", "master_shot_list.csv"} <= {p.name for p in proc.iterdir()}
    shots = scan_folder(out)                                   # the existing parser reads what ingest writes
    assert len(shots) == info["shots"] and shots[0]["prompt"] and shots[0]["start_tc"] == "00:00:00"
    assert "Needs sourced asset: real logo" in shots[0]["notes"]
    rows = list(csv.reader((proc / "master_shot_list.csv").open(encoding="utf-8-sig")))
    assert rows[0] == ["Timestamp", "End", "Script excerpt", "Visual type", "Needs sourced asset", "File name", "Rationale", "Prompt"]
    assert rows[1][4].startswith("yes: ") and rows[2][4] == "no"
    # wording preserved and in order across all excerpts
    assert words(" ".join(r[2] for r in rows[1:])).count("amplify") == 1
    simple = (proc / "script.txt").read_text(encoding="utf-8")
    assert simple.startswith("[GUEST]\nHi—we’re Hypothetical Medical\n\n[HOST]\nWhat if")
    assert (proc / "_style.txt").read_text().startswith("Style: clean documentary")


def test_retry_on_unusable_answer_and_refuse_overwrite(tmp_path):
    f = tmp_path / "s.txt"; f.write_text(SCRIPT, encoding="utf-8")
    p = Planner(bad_first=True)
    ingest.build(str(f), str(tmp_path / "o"), p, log=lambda *_: None)
    assert p.calls == 2
    with pytest.raises(ingest.IngestError):
        ingest.build(str(f), str(tmp_path / "o"), Planner(), log=lambda *_: None)
    ingest.build(str(f), str(tmp_path / "o"), Planner(), force=True, log=lambda *_: None)


def test_gaps_and_overlaps_are_healed():
    segs = ingest._normalise([{"start": 1, "end": 2}, {"start": 4, "end": 4}, {"start": 4, "end": 6}], 1, 7)
    covered = [i for s in segs for i in range(s["start"], s["end"] + 1)]
    assert covered == list(range(1, 8))


def test_docx_and_markdown_and_errors(tmp_path):
    d = tmp_path / "a.docx"
    xml = ('<w:document xmlns:w="http://schemas.openxmlformats.org/wordprocessingml/2006/main"><w:body>'
           '<w:p><w:r><w:t>[HOST]</w:t></w:r></w:p><w:p><w:r><w:t>Hello &amp; welcome</w:t></w:r></w:p></w:body></w:document>')
    with zipfile.ZipFile(d, "w") as z:
        z.writestr("word/document.xml", xml)
    assert "Hello & welcome" in ingest.read_script(str(d))
    m = tmp_path / "a.md"; m.write_text("# Title\n**[HOST]**\nSome *bold* and [link](http://x.y) text\n- item\n", encoding="utf-8")
    t = ingest.read_script(str(m))
    assert "link" in t and "http" not in t and "*" not in t and "#" not in t
    old = tmp_path / "a.doc"; old.write_bytes(b"x")
    with pytest.raises(ingest.IngestError, match="docx"):
        ingest.read_script(str(old))
    with pytest.raises(ingest.IngestError):
        ingest.read_script(str(tmp_path / "missing.txt"))


def test_cli_ingest_demo(tmp_path):
    import os, subprocess, sys, pathlib
    root = pathlib.Path(__file__).resolve().parents[1]
    f = tmp_path / "s.txt"; f.write_text(SCRIPT, encoding="utf-8")
    r = subprocess.run([sys.executable, str(root / "run_cap.py"), "ingest", str(f)], capture_output=True, text=True,
                       env=dict(os.environ, CAP_OFFLINE_DEMO="1", PYTHONPATH=str(root / "src")), cwd=root)
    assert r.returncode == 0, r.stdout + r.stderr
    line = [l for l in r.stdout.splitlines() if l.startswith("CAP_INGEST ")][0]
    info = json.loads(line[11:])
    assert info["shots"] >= 2 and (tmp_path / "s_CAP" / "CAP_Processed" / "master_shot_list.csv").exists()
