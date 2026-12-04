"""0.7.7: mating MultiText .setting files for text-style SVGs."""
import json
import re

from cap import settings_file as sf

SVG = """<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 1920 1080" width="1920" height="1080">
<style>.kicker{font-size:22px;letter-spacing:4px;fill:#9b1511;font-weight:700} .sub{fill:rgb(90,100,90);font-size:26px}</style>
<rect width="1920" height="1080" fill="#e8ece8"/>
<g id="title" transform="translate(0,0)" font-family="Arial, Helvetica, sans-serif" text-anchor="middle">
 <text class="kicker" x="960" y="430">COMMUNITY &amp; EXPERIENCE</text>
 <text x="960" y="520" font-size="72" font-weight="bold" fill="#0f2a0f"><tspan x="960" y="520">Real Stories,</tspan><tspan x="960" dy="80" fill="#2a9a1a">Real Experiences</tspan></text>
 <text class="sub" x="960" y="700" style="text-transform:uppercase">Personal perspectives</text>
 <text x="960" y="950" font-size="14" font-style="italic" fill="url(#g)">h-med.tv</text>
</g></svg>"""


def test_layers_from_svg():
    L = sf.svg_text_layers(SVG)
    assert [x["text"] for x in L] == ["COMMUNITY & EXPERIENCE", "Real Stories,", "Real Experiences", "PERSONAL PERSPECTIVES", "h-med.tv"]
    k, h1, h2, sub, tag = L
    assert k["bold"] and k["colour"][0] > 0.5 and k["anchor"] == "middle" and k["font"] == "Arial"
    assert h1["bold"] and abs(h1["size_n"] - 72 / 1080) < 1e-3
    assert h2["colour"][1] > h2["colour"][0]            # green wins over inherited colour
    assert abs(h2["y"] - 600) < 1e-6                    # dy accumulates from the tspan above
    assert tag["italic"] and tag["colour"] == (1.0, 1.0, 1.0)
    assert 0.49 < h1["cx"] < 0.51 and 0.4 < h1["cy"] < 0.6

    assert k["cy"] > h1["cy"] > h2["cy"] > sub["cy"]    # top of picture = larger Fusion Y



def test_left_aligned_text_is_centred_by_its_width():
    svg = '<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 1920 1080"><text x="192" y="500" font-size="60">Hello there</text></svg>'
    (t,) = sf.svg_text_layers(svg)
    assert t["anchor"] == "start" and t["cx"] > 192 / 1920 + 0.05           # Fusion's Center is the box middle, not its left edge


def test_setting_structure_and_escaping():
    L = sf.svg_text_layers(SVG.replace("Real Stories,", 'Say "hi" \\ there'))
    s = sf.build_setting(L, "010_00-01-15_real-stories", seconds=5, fps=24)
    assert s.lstrip().startswith("{") and sf.MARKER in s.splitlines()[0]
    assert "Template = MultiText {" in s and 'Output = MediaOut {' in s and 'ActiveTool = "Template"' in s
    assert "GlobalOut = Input { Value = 119, }" in s
    assert "[0] = 1," in s and "[4] = 5" in s                      # TextOrder lists every layer
    for i in range(1, 6):
        for key in ("CharacterLevelStylingBase", "StyledText", "Font", "Style", "Size", "Center", "Justification", "FillNest"):
            assert f'["Text{i}.{key}"] = Input' in s
    assert '["Text6.StyledText"]' not in s
    assert 'Say \\"hi\\" \\\\ there' in s
    assert s.count("{") == s.count("}")


def test_write_mate_and_hand_edit_protection(tmp_path):
    svg = tmp_path / "010_x.svg"
    svg.write_text(SVG, encoding="utf-8")
    out = sf.write_mate(svg)
    assert out and out.name == "010_x.setting"
    out.write_text(out.read_text().replace(sf.MARKER, "mine"), encoding="utf-8")
    assert sf.write_mate(svg) is None                       # hand-edited: untouched
    assert "mine" in out.read_text()
    assert sf.write_mate(svg, force=True)                   # force overrides


def test_fallback_and_empty_svg_get_no_mate(tmp_path):
    a = tmp_path / "a.svg"; a.write_text('<svg xmlns="http://www.w3.org/2000/svg"><text>FALLBACK CARD: x</text></svg>')
    b = tmp_path / "b.svg"; b.write_text('<svg xmlns="http://www.w3.org/2000/svg"><rect width="5" height="5"/></svg>')
    assert sf.write_mate(a) is None and sf.write_mate(b) is None


def test_make_for_folder_uses_visual_type(tmp_path):
    for stem, vt, ph in (("001_a", "on-screen-text", False), ("002_b", "chart", False), ("003_c", "lower-third", True), ("004_d", "title-card", False)):
        (tmp_path / f"{stem}.svg").write_text(SVG, encoding="utf-8")
        (tmp_path / f"{stem}.meta.json").write_text(json.dumps({"visual_type": vt, "placeholder": ph}))
    r = sf.make_for_folder(tmp_path, log=lambda *_: None)
    assert sorted(r["made"]) == ["001_a", "004_d"] and r["skipped"] == 2
    assert not (tmp_path / "002_b.setting").exists() and not (tmp_path / "003_c.setting").exists()
    assert sf.make_for_folder(tmp_path, log=lambda *_: None)["made"] == ["001_a", "004_d"]     # ours: refreshed, not blocked


def test_titles_dir_per_os():
    assert str(sf.titles_dir("win32", appdata="C:/Users/a/AppData/Roaming")).replace("\\", "/").endswith(
        "Blackmagic Design/DaVinci Resolve/Support/Fusion/Templates/Edit/Titles")
    assert "Library/Application Support" in str(sf.titles_dir("darwin", home="/Users/a"))


def test_pipeline_writes_mate_for_text_shot(tmp_path, monkeypatch):
    from cap import pipeline
    from cap.demo import DemoClient
    shots = tmp_path / "shots"; shots.mkdir()
    (shots / "001_00-00-05_hello.txt").write_text("Visual type: On-screen text\nPrompt: Big bold title that says Hello World for the opening of the show\n", encoding="utf-8")
    out = tmp_path / "out"
    res = pipeline.run(str(shots), {"provider": "gemini", "text_model": "x", "has_key": True, "seconds_between_requests": 0,
                                    "generate_every_shot": True, "image_generation_enabled": False}, {}, client=DemoClient(), out_dir=str(out), log=lambda *_: None)
    gen = [r for r in res["results"] if r["status"] == "generated"]
    assert gen, res["results"]
    assert gen[0].get("setting") and (out / "001_00-00-05_hello.setting").exists()


def test_colour_is_written_into_the_style_array_like_resolve_does():
    L = sf.svg_text_layers('<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 1920 1080"><text x="100" y="500" font-size="64" font-weight="bold" fill="#ff5500">ACT 1</text></svg>')
    s = sf.build_setting(L, "x")
    arr = s.split('["Text1.CharacterLevelStylingBase"]')[1].split("Value = \"\"")[0]
    assert "{ 2401, 0, 0, Value = 1 }" in arr and "{ 2402, 0, 0, Value = 0.3333 }" in arr and "{ 2403, 0, 0 }," in arr
    assert arr.count("{ 2401, 0, 0, Value = 1 }") >= 1
