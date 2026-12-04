import pytest
from cap import generators as gen


def test_bare_ampersand_is_repaired():
    svg = gen.extract_svg('<svg xmlns="http://www.w3.org/2000/svg"><text>R&D & more &amp; ok</text></svg>')
    assert "R&amp;D &amp; more &amp; ok" in svg


def test_unrecoverable_raises_valueerror_subclass():
    with pytest.raises(gen.SvgInvalid):
        gen.extract_svg('<svg xmlns="http://www.w3.org/2000/svg"><text>oops</svg>')
    with pytest.raises(ValueError):
        gen.extract_svg("no svg here")


def test_fallback_is_valid():
    import xml.etree.ElementTree as ET
    ET.fromstring(gen.fallback_svg("001_00-00-00_a&b", "A <weird> brief & more, 6 seconds"))


def test_run_survives_bad_svg_twice(tmp_path):
    from cap.config import load_config
    from cap.pipeline import run
    (tmp_path / "001_00-00-00_a.txt").write_text("a\nTime: 00:00:00 - 00:00:02\nVisual type: infographic\n\nAI prompt:\nA simple chart of three bars showing growth over time\n", encoding="utf-8")
    (tmp_path / "002_00-00-02_b.txt").write_text("b\nTime: 00:00:02 - 00:00:04\nVisual type: infographic\n\nAI prompt:\nA different diagram of a cycle with four labelled arrows\n", encoding="utf-8")

    class Bad:
        no_wait = True
        calls = 0
        def generate_text(self, prompt, system=None, google_search=False):
            Bad.calls += 1
            return '<svg xmlns="http://www.w3.org/2000/svg"><text>broken</svg>', {"model": "m"}, None

    cfg = dict(load_config(), seconds_between_requests=0)
    res = run(str(tmp_path), cfg, {}, client=Bad(), out_dir=str(tmp_path / "out"), log=lambda *_: None)
    assert [r["status"] for r in res["results"]] == ["generated", "generated"]
    assert all(r.get("fallback") for r in res["results"]) and Bad.calls == 4
    assert (tmp_path / "out" / "001_00-00-00_a.svg").exists()
