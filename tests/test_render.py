"""Rendering: self-contained output, no script breakout, nothing left unfilled."""

from __future__ import annotations

import json
import re

import pytest

from algoreel.render import build_html, write_reel
from algoreel.spec import build_spec
from algoreel.themes import THEMES
from tests.scenes import ALL_SCENES, EVERY_SCENE, GOOD_SORT


def _spec_json_slice(html: str) -> str:
    m = re.search(r"window\.SPEC = (.*?);\n", html, re.S)
    assert m, "spec embed not found"
    return m.group(1)


def test_html_is_selfcontained_except_google_fonts():
    html = build_html(build_spec(GOOD_SORT, seed=42, theme="terminal"))
    assert "@@" not in html
    assert "window.SPEC" in html and '"seed":42' in html
    assert "__READY__" in html and "__tick" in html and "__DURATION__" in html
    urls = re.findall(r'https?://[^\s"\'<>)]+', html)
    assert urls, "expected the Google Fonts link"
    for u in urls:
        assert u.startswith("https://fonts.googleapis.com"), f"unexpected external ref: {u}"


@pytest.mark.parametrize("theme", list(THEMES))
@pytest.mark.parametrize("scene", ALL_SCENES, ids=lambda s: s["title"][:18])
def test_every_theme_and_scene_renders(theme, scene):
    html = build_html(build_spec(scene, seed=9, theme=theme))
    assert "@@" not in html and "window.SPEC" in html


def test_no_raw_angle_bracket_in_embedded_spec_json():
    evil = json.loads(json.dumps(GOOD_SORT))
    evil["title"] = "</script><script>alert(1)</script>"
    evil["takeaway"] = "a < b && b > c"
    evil["cta"] = "<img src=x onerror=alert(2)>"
    html = build_html(build_spec(evil, seed=1, theme="synth"))
    embedded = _spec_json_slice(html)
    assert "<" not in embedded
    assert "\\u003c" in embedded
    spec = json.loads(embedded)
    assert spec["title"] == evil["title"]
    assert spec["cta"] == evil["cta"]
    assert html.count("<script") == html.count("</script>")
    assert "</script><script>alert(1)" not in html


def test_title_is_escaped_in_the_dom_chrome():
    evil = {**GOOD_SORT, "title": 'Sort & "compare" <b>fast</b>'}
    html = build_html(build_spec(evil, seed=1, theme="terminal"))
    head = html[: html.index("window.SPEC")]
    assert "<b>fast</b>" not in head
    assert "&lt;b&gt;fast&lt;/b&gt;" in head


def test_engine_and_template_are_inlined():
    html = build_html(build_spec(GOOD_SORT, seed=1, theme="terminal"))
    assert "applyEvent" in html and "initialState" in html
    assert html.count('<canvas id="stage"') == 1


def test_spec_json_is_the_compact_form():
    """The tapes are big; pretty-printing them would double every file."""
    html = build_html(build_spec(GOOD_SORT, seed=1, theme="terminal"))
    embedded = _spec_json_slice(html)
    assert '": "' not in embedded, "spec was pretty-printed into the page"
    assert ", \"" not in embedded


@pytest.mark.parametrize("scene", EVERY_SCENE, ids=lambda s: s["scene"])
def test_write_reel_outputs_html_and_spec(scene, tmp_path):
    spec = build_spec(scene, seed=7, theme="blueprint")
    out = write_reel(spec, tmp_path, "myreel")
    html = (tmp_path / "myreel.html").read_text()
    saved = json.loads((tmp_path / "myreel.spec.json").read_text())
    assert out["html"].endswith("myreel.html")
    assert "window.SPEC" in html
    assert saved["theme"] == "blueprint" and saved["scene"] == scene["scene"]


def test_fonts_are_finalized_idempotently():
    spec = build_spec(GOOD_SORT, seed=1, theme="chalk")
    a = build_html(spec)
    b = build_html(spec)
    assert a == b
    assert spec["fonts"]["display_weight"] > 0
