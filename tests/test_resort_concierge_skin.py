# -*- coding: utf-8 -*-
"""Unit tests for the resort concierge skin renderer (ASCII only)."""

from __future__ import annotations

import json
import os
import re
import subprocess
import sys
import tempfile
from pathlib import Path

import pytest

SCRIPTS_DIR = Path(__file__).resolve().parents[1] / "scripts"
sys.path.insert(0, str(SCRIPTS_DIR))

import resort_concierge_skin as skin  # noqa: E402

UNLABELED = "\u672a\u6807\u6ce8"
EMPTY_MARK = "\u539f\u6587\u672a\u6807\u6ce8"
SOURCE_MISSING = "\u4fe1\u6e90\u7f3a\u5931"
WATERMARK = "AI \u89c6\u89c9\u6982\u5ff5\u56fe \u00b7 \u4ec5\u4f9b\u53c2\u8003"
SPACE_UNLABELED = "\u7a7a\u95f4\u672a\u6807\u6ce8"
SEASON_UNLABELED = "\u5b63\u8282\u672a\u6807\u6ce8"
UNNAMED_PUBLICATION = "\u672a\u547d\u540d\u51fa\u7248\u7269"
UNNAMED_EVENT = "\u672a\u547d\u540d\u76db\u4e8b"

REF_DIR = Path("/workspace/giie-task-20261126-c/refs")

CDN_NEEDLES = (
    "fonts.googleapis.com",
    "fonts.gstatic.com",
    "googleapis.com",
    "gstatic.com",
    "cdnjs",
    "unpkg.com",
    "unpkg",
    "jsdelivr",
    "cdn.jsdelivr.net",
    "ajax.googleapis",
    "bootstrapcdn",
    "fontawesome",
    "esm.sh",
    "maps.googleapis.com",
    "fonts.googleapis",
    "cloudflare",
)


def _sample_data():
    return {
        "publication_meta": {
            "publication_id": "PUB-1",
            "title": "Sample Resort Guide",
            "subtitle": "Subtitle text",
            "brand_code": "AASDS-001",
            "edition": "Edition 1",
            "cover_image": "cover.jpg",
        },
        "sources": [
            {
                "source_id": "SRC-URL",
                "name": "Remote Source",
                "url": "https://example.com/src",
            },
            {
                "source_id": "SRC-LOCAL",
                "name": "Local Source",
                "kind": "local_file",
                "locator": "notes.txt#L1",
                "quote": "quoted line",
            },
        ],
        "events": [
            {
                "event_id": "EVT-01",
                "title": "Spring Fair",
                "title_en": "Spring Fair EN",
                "season": "Spring",
                "date_range": "2026-03-01 to 2026-03-10",
                "district": "District A",
                "category": "Festival",
                "admission": "Free",
                "highlight": "A highlight",
                "source_ref": "SRC-URL",
                "media_status": "real_photo",
                "ai_visual": False,
                "ai_visual_label": "REAL_PHOTO_LOCKED",
                "image": "photo.jpg",
                "accent": "#f59e0b",
            },
            {
                "event_id": "EVT-02",
                "title": "AI Pending Event",
                "season": "Winter",
                "district": "District B",
                "category": "Exhibition",
                "source_ref": "SRC-LOCAL",
                "media_status": "ai_visual_pending",
                "ai_visual": True,
                "ai_visual_label": "AI_VISUAL_PENDING",
            },
            {
                "event_id": "EVT-03",
                "title": "Missing source event",
                "season": "Autumn",
                "source_ref": "SRC-DOES-NOT-EXIST",
            },
            {
                "event_id": "EVT-04",
                "title": "No ref event",
                "category": EMPTY_MARK,
                "admission": EMPTY_MARK,
                "district": "",
            },
        ],
    }


def _write_json(path, data, bom=False):
    payload = json.dumps(data, ensure_ascii=False)
    raw = payload.encode("utf-8")
    if bom:
        raw = b"\xef\xbb\xbf" + raw
    path.write_bytes(raw)


def _visible_html(html):
    return re.sub(
        r'<script type="application/json" id="aasds-data">.*?</script>',
        "",
        html,
        flags=re.S,
    )


def test_normal_render_contains_structure_and_embed():
    data = _sample_data()
    html = skin.render_html(data)
    assert "Sample Resort Guide" in html
    assert "PUB-1" in html
    assert "AASDS-001" in html
    assert "Spring Fair" in html
    assert "AI Pending Event" in html
    assert 'id="aasds-data"' in html
    assert 'type="application/json"' in html
    assert "skin-resort-concierge" in html
    assert "masthead" in html
    assert 'id="cover"' in html
    assert "cover-spread" in html
    assert 'id="timeline"' in html
    assert 'class="timeline' in html
    assert "timeline-item" in html
    assert "timeline-group" in html
    assert "locate-today" in html
    assert 'id="districts"' in html
    assert "district-board" in html
    assert "district-card" in html
    assert "district-group" in html
    assert "event-index" in html
    assert 'id="event-spread"' in html
    assert "<dialog" in html
    assert 'class="event-spread"' in html
    assert "theme-toggle" in html
    assert 'data-theme="day"' in html
    assert "colophon" in html
    assert "source-badge" in html
    assert 'data-event-id="EVT-01"' in html
    assert 'lang="zh-Hans"' in html
    embedded = re.search(
        r'<script type="application/json" id="aasds-data">(.*?)</script>',
        html,
        re.S,
    )
    assert embedded, "embedded JSON script is missing"
    payload = json.loads(embedded.group(1))
    assert payload["publication_meta"]["publication_id"] == "PUB-1"
    assert len(payload["events"]) == 4
    assert payload["events"][0]["title"] == "Spring Fair"


def test_empty_value_handling_and_html_escaping():
    data = _sample_data()
    data["events"].append(
        {
            "event_id": "EVT-05",
            "title": "<script>alert(1)</script> & more",
            "title_en": "",
            "category": EMPTY_MARK,
            "admission": None,
            "district": "   ",
            "season": EMPTY_MARK,
            "highlight": EMPTY_MARK,
        }
    )
    html = skin.render_html(data)
    assert "<script>alert(1)</script>" not in html
    assert "&lt;script&gt;alert(1)&lt;/script&gt;" in html
    assert "&amp; more" in html
    visible = _visible_html(html)
    assert EMPTY_MARK not in visible
    assert UNLABELED in visible
    assert SPACE_UNLABELED in visible
    assert SEASON_UNLABELED in visible
    ev4 = re.search(
        r'<article class="district-card"[^>]*data-event-id="EVT-04".*?</article>',
        html,
        re.S,
    )
    ev5 = re.search(
        r'<article class="district-card"[^>]*data-event-id="EVT-05".*?</article>',
        html,
        re.S,
    )
    assert ev4, "EVT-04 card missing"
    assert ev5, "EVT-05 card missing"
    assert SPACE_UNLABELED in ev4.group(0)
    assert SPACE_UNLABELED in ev5.group(0)
    assert EMPTY_MARK not in ev4.group(0)
    assert EMPTY_MARK not in ev5.group(0)
    assert 'class="title-en"' not in ev5.group(0)
    assert 'class="highlight"' not in ev5.group(0)


def test_missing_source_interception():
    html = skin.render_html(_sample_data())
    ev1 = re.search(
        r'<article class="district-card"[^>]*data-event-id="EVT-01".*?</article>',
        html,
        re.S,
    )
    ev2 = re.search(
        r'<article class="district-card"[^>]*data-event-id="EVT-02".*?</article>',
        html,
        re.S,
    )
    ev3 = re.search(
        r'<article class="district-card"[^>]*data-event-id="EVT-03".*?</article>',
        html,
        re.S,
    )
    ev4 = re.search(
        r'<article class="district-card"[^>]*data-event-id="EVT-04".*?</article>',
        html,
        re.S,
    )
    assert ev1 and ev2 and ev3 and ev4
    assert "SRC-URL" in ev1.group(0)
    assert "Remote Source" in ev1.group(0)
    assert "SRC-LOCAL" in ev2.group(0)
    assert "Local Source" in ev2.group(0)
    assert "quoted line" in ev2.group(0)
    assert SOURCE_MISSING in ev3.group(0)
    assert SOURCE_MISSING in ev4.group(0)
    missing_btn = re.search(
        r'<button[^>]*class="[^"]*source-badge[^"]*is-missing',
        ev3.group(0),
    )
    assert missing_btn is None, "missing-source badge must not be a button"
    assert 'class="source-badge is-missing"' in ev3.group(0)
    assert 'class="source-badge is-missing"' in ev4.group(0)


def test_ai_watermark_generation():
    html = skin.render_html(_sample_data())
    figures = re.findall(r"<figure\b[^>]*>.*?</figure>", html, re.S)
    photo_figs = [
        fig
        for fig in figures
        if 'class="media-frame photo"' in fig or 'class="media-frame photo ' in fig
    ]
    ai_figs = [fig for fig in figures if "ai_visual" in fig.split(">")[0]]
    none_figs = [fig for fig in figures if "media-none" in fig.split(">")[0]]
    assert photo_figs, "expected a real photo frame"
    assert ai_figs, "expected an AI visual frame"
    assert none_figs, "expected a media-none placeholder"
    for fig in ai_figs:
        assert "ai-visual-badge" in fig
        assert WATERMARK in fig
        assert "\u53c2" in fig
        assert "\u53c3" not in fig
        assert "is-pending" in fig or "<img " in fig
    for fig in photo_figs:
        assert WATERMARK not in fig
        assert "ai-visual-badge" not in fig
        assert "ai_visual" not in fig.split(">")[0]
    for fig in none_figs:
        assert WATERMARK not in fig
        assert "ai-visual-badge" not in fig
        assert "ai_visual" not in fig.split(">")[0]
        assert "photo" not in fig.split(">")[0]
    ev2 = re.search(
        r'<article class="district-card"[^>]*data-event-id="EVT-02".*?</article>',
        html,
        re.S,
    )
    assert ev2
    assert "media-frame ai_visual" in ev2.group(0)
    assert "is-pending" in ev2.group(0)
    assert WATERMARK in ev2.group(0)
    ev1 = re.search(
        r'<article class="district-card"[^>]*data-event-id="EVT-01".*?</article>',
        html,
        re.S,
    )
    assert ev1
    assert "media-frame photo" in ev1.group(0)
    assert WATERMARK not in ev1.group(0)


def test_zero_cdn_scan():
    html = skin.render_html(_sample_data())
    lowered = html.lower()
    for needle in CDN_NEEDLES:
        assert needle.lower() not in lowered, "CDN needle found: %s" % needle
    assert re.search(r"@import\s+", html, re.I) is None
    assert (
        re.search(
            r'<link\b[^>]*rel=["\']stylesheet["\'][^>]*href=["\']https?:',
            html,
            re.I,
        )
        is None
    )
    assert re.search(r'<script\b[^>]*src=["\']https?:', html, re.I) is None
    assert re.search(r'<link\b[^>]*href=["\']https?:', html, re.I) is None
    assert 'src="http' not in lowered
    src = (SCRIPTS_DIR / "resort_concierge_skin.py").read_text(encoding="utf-8")
    assert 'encoding="utf-8-sig"' in src
    assert 'encoding="utf-8"' in src


def test_cli_smoke(tmp_path):
    inp = tmp_path / "in.json"
    out = tmp_path / "out.html"
    _write_json(inp, _sample_data())
    script = SCRIPTS_DIR / "resort_concierge_skin.py"
    result = subprocess.run(
        [sys.executable, str(script), "--input", str(inp), "--output", str(out)],
        capture_output=True,
        text=True,
    )
    assert result.returncode == 0, result.stderr
    assert out.is_file()
    with out.open("r", encoding="utf-8") as handle:
        html = handle.read()
    assert "Sample Resort Guide" in html
    assert 'id="aasds-data"' in html


def test_bom_safe_read(tmp_path):
    inp = tmp_path / "bom.json"
    out = tmp_path / "bom.html"
    _write_json(inp, _sample_data(), bom=True)
    raw = inp.read_bytes()
    assert raw.startswith(b"\xef\xbb\xbf")
    skin.render_file(str(inp), str(out))
    with out.open("r", encoding="utf-8") as handle:
        html = handle.read()
    assert "Sample Resort Guide" in html
    assert "EVT-01" in html


def test_theme_contract():
    html = skin.render_html(_sample_data())
    assert 'data-theme="day"' in html
    assert '[data-theme="day"]' in html
    assert '[data-theme="night"]' in html
    assert "--bg: #f3eee6" in html
    assert "--bg: #0e1518" in html
    assert "--gold: #a6844a" in html
    assert "--gold: #c9a66b" in html
    assert "aasds.resort_concierge_editorial.theme" in html
    assert "localStorage" in html
    assert "prefers-color-scheme" in html
    assert "function initTheme" in html
    assert "function applyTheme" in html
    assert "function systemTheme" in html
    assert "theme-toggle" in html
    assert "aria-pressed" in html
    assert "filter: invert(" not in html
    src = (SCRIPTS_DIR / "resort_concierge_skin.py").read_text(encoding="utf-8")
    assert "THEME_BOOT" in src or "prefers-color-scheme" in src


def test_cli_errors_missing_file_and_invalid_json(tmp_path):
    script = SCRIPTS_DIR / "resort_concierge_skin.py"
    missing = tmp_path / "no-such.json"
    out = tmp_path / "out.html"
    result = subprocess.run(
        [sys.executable, str(script), "--input", str(missing), "--output", str(out)],
        capture_output=True,
        text=True,
    )
    assert result.returncode != 0
    assert "not found" in result.stderr.lower() or "not found" in result.stderr

    bad = tmp_path / "bad.json"
    with bad.open("w", encoding="utf-8") as handle:
        handle.write("{not-json")
    result = subprocess.run(
        [sys.executable, str(script), "--input", str(bad), "--output", str(out)],
        capture_output=True,
        text=True,
    )
    assert result.returncode != 0
    assert "invalid JSON" in result.stderr

    incomplete = tmp_path / "incomplete.json"
    with incomplete.open("w", encoding="utf-8") as handle:
        handle.write(json.dumps({"publication_meta": {"title": "X"}}))
    result = subprocess.run(
        [sys.executable, str(script), "--input", str(incomplete), "--output", str(out)],
        capture_output=True,
        text=True,
    )
    assert result.returncode != 0
    assert "missing required key" in result.stderr


def test_render_file_roundtrip_uses_required_encodings(tmp_path):
    inp = tmp_path / "in.json"
    out = tmp_path / "out.html"
    with inp.open("w", encoding="utf-8-sig") as handle:
        handle.write(json.dumps(_sample_data(), ensure_ascii=False))
    skin.render_file(str(inp), str(out))
    with out.open("r", encoding="utf-8") as handle:
        html = handle.read()
    assert "Sample Resort Guide" in html
    src = (SCRIPTS_DIR / "resort_concierge_skin.py").read_text(encoding="utf-8")
    assert 'encoding="utf-8-sig"' in src
    assert 'encoding="utf-8"' in src


def test_embed_prevents_script_breakout_and_unsafe_images():
    data = _sample_data()
    data["publication_meta"]["title"] = "</script><script>alert(1)</script>"
    data["events"][0]["image"] = "https://evil.example/x.jpg"
    data["events"].append(
        {
            "event_id": "EVT-REMOTE",
            "title": "Remote image",
            "image": "http://evil.example/y.jpg",
            "ai_visual": False,
        }
    )
    data["events"].append(
        {
            "event_id": "EVT-JS",
            "title": "JS image",
            "image": "javascript:alert(1)",
        }
    )
    html = skin.render_html(data)
    embedded = re.search(
        r'<script type="application/json" id="aasds-data">(.*?)</script>',
        html,
        re.S,
    )
    assert embedded
    assert "</script>" not in embedded.group(1)
    assert "\\u003c" in embedded.group(1)
    payload = json.loads(embedded.group(1))
    assert payload["publication_meta"]["title"].startswith("</script>")
    ev_remote = re.search(
        r'<article class="district-card"[^>]*data-event-id="EVT-REMOTE".*?</article>',
        html,
        re.S,
    )
    ev_js = re.search(
        r'<article class="district-card"[^>]*data-event-id="EVT-JS".*?</article>',
        html,
        re.S,
    )
    ev1 = re.search(
        r'<article class="district-card"[^>]*data-event-id="EVT-01".*?</article>',
        html,
        re.S,
    )
    assert ev_remote and ev_js and ev1
    assert "http://evil.example" not in ev_remote.group(0)
    assert "https://evil.example" not in ev1.group(0)
    assert "javascript:alert" not in ev_js.group(0)
    assert "media-none" in ev_remote.group(0)
    assert "media-none" in ev_js.group(0)
    # Cover relative path is kept; remote event images are dropped.
    assert 'src="cover.jpg"' in html


@pytest.mark.skipif(
    not (REF_DIR / "macao_2026_events.json").is_file(),
    reason="reference JSON is not present in this checkout",
)
def test_reference_macao_events_smoke():
    data_path = REF_DIR / "macao_2026_events.json"
    with data_path.open("r", encoding="utf-8-sig") as handle:
        data = json.load(handle)
    html = skin.render_html(data)
    assert "macao-2026-editorial-lookbook" in html
    assert "MC26-01" in html
    assert "MC26-06" in html
    assert "timeline-item" in html
    assert "district-card" in html
    assert "media-none" in html
    visible = _visible_html(html)
    assert 'class="media-frame ai_visual' not in visible
    assert WATERMARK not in visible
    assert "example.com" not in visible.lower() or "macaotourism.gov.mo" in visible


@pytest.mark.skipif(
    not (REF_DIR / "publication_data.json").is_file(),
    reason="reference JSON is not present in this checkout",
)
def test_reference_publication_data_smoke():
    data_path = REF_DIR / "publication_data.json"
    with data_path.open("r", encoding="utf-8-sig") as handle:
        data = json.load(handle)
    html = skin.render_html(data)
    ev01 = re.search(
        r'<article class="district-card"[^>]*data-event-id="EVT-01".*?</article>',
        html,
        re.S,
    )
    ev02 = re.search(
        r'<article class="district-card"[^>]*data-event-id="EVT-02".*?</article>',
        html,
        re.S,
    )
    ev03 = re.search(
        r'<article class="district-card"[^>]*data-event-id="EVT-03".*?</article>',
        html,
        re.S,
    )
    ev04 = re.search(
        r'<article class="district-card"[^>]*data-event-id="EVT-04".*?</article>',
        html,
        re.S,
    )
    assert ev01 and ev02 and ev03 and ev04
    assert "media-frame photo" in ev01.group(0)
    assert WATERMARK not in ev01.group(0)
    assert "media-frame ai_visual" in ev02.group(0)
    assert WATERMARK in ev02.group(0)
    assert "media-frame photo" in ev03.group(0)
    assert WATERMARK not in ev03.group(0)
    assert "media-frame ai_visual" in ev04.group(0)
    assert WATERMARK in ev04.group(0)
    assert SPACE_UNLABELED in ev04.group(0)
    assert 'class="title-en"' not in ev01.group(0)
    assert 'class="highlight"' not in ev03.group(0)
    visible = _visible_html(html)
    assert EMPTY_MARK not in visible
    assert UNLABELED in visible
    assert "cover.jpg" not in html
    assert "01_" in html
    assert "cover-spread" in html
    assert "media-frame photo" in html
