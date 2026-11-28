# -*- coding: utf-8 -*-
"""Unit tests for the intelligence dossier skin renderer (ASCII only)."""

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

import intelligence_dossier_skin as skin  # noqa: E402

UNLABELED = "\u672a\u6807\u6ce8"
EMPTY_MARK = "\u539f\u6587\u672a\u6807\u6ce8"
SOURCE_MISSING = "\u4fe1\u6e90\u7f3a\u5931"
WATERMARK = "AI \u89c6\u89c9\u6982\u5ff5\u56fe \u00b7 \u4ec5\u4f9b\u53c2\u8003"
SHOW = "\u663e\u793a"
TOTAL = "\u5171"
ITEMS = "\u6761"
PHOTO_LABEL = "\u5b9e\u62cd"
AI_BUCKET = "AI \u6982\u5ff5\u56fe"
NO_MEDIA = "\u65e0\u914d\u56fe"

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
            "title": "Sample Dossier",
            "subtitle": "Subtitle text",
            "brand_code": "AASDS-001",
            "edition": "Edition 1",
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


def test_normal_render_contains_structure_and_embed():
    data = _sample_data()
    html = skin.render_html(data)
    assert "Sample Dossier" in html
    assert "PUB-1" in html
    assert "Spring Fair" in html
    assert "AI Pending Event" in html
    assert 'id="aasds-data"' in html
    assert 'type="application/json"' in html
    assert "skin-intelligence-dossier" in html
    assert "dossier-shell" in html
    assert "span-12" in html
    assert "span-8" in html
    assert "span-4" in html
    assert "filter-bar" in html
    assert 'data-filter-key="season"' in html
    assert 'data-filter-key="district"' in html
    assert 'data-filter-key="category"' in html
    assert 'data-filter-key="media"' in html
    assert "filter-chip" in html
    assert "filter-clear" in html
    assert "result-count" in html
    assert "matrix-wrap" in html
    assert 'class="matrix"' in html
    assert "record-list" in html
    assert "source-ledger" in html
    assert "<dialog" in html
    assert 'id="record-detail"' in html
    assert "source-badge" in html
    assert "evidence-url" in html
    assert "evidence-local" in html
    assert "evidence-missing" in html
    count_text = "%s 4 / %s 4 %s" % (SHOW, TOTAL, ITEMS)
    assert count_text in html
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
    assert UNLABELED in html
    # The empty-marker literal must not appear as a visible cell value.
    # It may survive only inside the embedded JSON as an escaped sequence.
    visible = re.sub(
        r'<script type="application/json" id="aasds-data">.*?</script>',
        "",
        html,
        flags=re.S,
    )
    assert EMPTY_MARK not in visible
    assert 'class="is-empty"' in html
    ev4 = re.search(
        r'<tr[^>]*data-event-id="EVT-04".*?</tr>',
        html,
        re.S,
    )
    assert ev4, "EVT-04 row missing"
    assert UNLABELED in ev4.group(0)


def test_missing_source_interception():
    html = skin.render_html(_sample_data())
    ev1 = re.search(r'<tr[^>]*data-event-id="EVT-01".*?</tr>', html, re.S)
    ev2 = re.search(r'<tr[^>]*data-event-id="EVT-02".*?</tr>', html, re.S)
    ev3 = re.search(r'<tr[^>]*data-event-id="EVT-03".*?</tr>', html, re.S)
    ev4 = re.search(r'<tr[^>]*data-event-id="EVT-04".*?</tr>', html, re.S)
    assert ev1 and ev2 and ev3 and ev4
    assert "evidence-url" in ev1.group(0)
    assert "SRC-URL" in ev1.group(0)
    assert "evidence-local" in ev2.group(0)
    assert "SRC-LOCAL" in ev2.group(0)
    assert "evidence-missing" in ev3.group(0)
    assert SOURCE_MISSING in ev3.group(0)
    assert "evidence-missing" in ev4.group(0)
    assert SOURCE_MISSING in ev4.group(0)
    missing_btn = re.search(
        r'<button[^>]*class="[^"]*evidence-missing[^"]*"',
        ev3.group(0),
    )
    assert missing_btn is None, "missing-source badge must not be a button"


def test_ai_watermark_generation():
    html = skin.render_html(_sample_data())
    figures = re.findall(r"<figure\b[^>]*>.*?</figure>", html, re.S)
    photo_figs = [f for f in figures if 'class="media-frame photo' in f or 'class="media-frame photo"' in f]
    ai_figs = [f for f in figures if "ai_visual" in f.split(">")[0]]
    none_figs = [f for f in figures if "media-none" in f.split(">")[0]]
    assert photo_figs, "expected a real photo frame"
    assert ai_figs, "expected an AI visual frame"
    assert none_figs, "expected a media-none placeholder"
    for fig in ai_figs:
        assert "ai-visual-badge" in fig
        assert WATERMARK in fig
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
    src = (SCRIPTS_DIR / "intelligence_dossier_skin.py").read_text(encoding="utf-8")
    assert 'encoding="utf-8-sig"' in src
    assert 'encoding="utf-8"' in src


def test_cli_smoke(tmp_path):
    inp = tmp_path / "in.json"
    out = tmp_path / "out.html"
    _write_json(inp, _sample_data())
    script = SCRIPTS_DIR / "intelligence_dossier_skin.py"
    result = subprocess.run(
        [sys.executable, str(script), "--input", str(inp), "--output", str(out)],
        capture_output=True,
        text=True,
    )
    assert result.returncode == 0, result.stderr
    assert out.is_file()
    html = out.read_text(encoding="utf-8")
    assert "Sample Dossier" in html
    assert 'id="aasds-data"' in html


def test_bom_safe_read(tmp_path):
    inp = tmp_path / "bom.json"
    out = tmp_path / "bom.html"
    _write_json(inp, _sample_data(), bom=True)
    raw = inp.read_bytes()
    assert raw.startswith(b"\xef\xbb\xbf")
    skin.render_file(str(inp), str(out))
    html = out.read_text(encoding="utf-8")
    assert "Sample Dossier" in html
    assert "EVT-01" in html


def test_cli_errors_missing_file_and_invalid_json(tmp_path):
    script = SCRIPTS_DIR / "intelligence_dossier_skin.py"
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
    bad.write_text("{not-json", encoding="utf-8")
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
    assert "evidence-url" in html
    assert "media-none" in html
    visible = re.sub(
        r'<script type="application/json" id="aasds-data">.*?</script>',
        "",
        html,
        flags=re.S,
    )
    assert 'class="media-frame ai_visual' not in visible
    assert WATERMARK not in visible


@pytest.mark.skipif(
    not (REF_DIR / "publication_data.json").is_file(),
    reason="reference JSON is not present in this checkout",
)
def test_reference_publication_data_smoke():
    data_path = REF_DIR / "publication_data.json"
    with data_path.open("r", encoding="utf-8-sig") as handle:
        data = json.load(handle)
    html = skin.render_html(data)
    ev01 = re.search(r'<article class="record-card"[^>]*data-event-id="EVT-01".*?</article>', html, re.S)
    ev02 = re.search(r'<article class="record-card"[^>]*data-event-id="EVT-02".*?</article>', html, re.S)
    ev03 = re.search(r'<article class="record-card"[^>]*data-event-id="EVT-03".*?</article>', html, re.S)
    ev04 = re.search(r'<article class="record-card"[^>]*data-event-id="EVT-04".*?</article>', html, re.S)
    assert ev01 and ev02 and ev03 and ev04
    assert "media-frame photo" in ev01.group(0)
    assert WATERMARK not in ev01.group(0)
    assert "media-frame ai_visual" in ev02.group(0)
    assert WATERMARK in ev02.group(0)
    assert "media-frame photo" in ev03.group(0)
    assert WATERMARK not in ev03.group(0)
    assert "media-frame ai_visual" in ev04.group(0)
    assert WATERMARK in ev04.group(0)
    assert "evidence-local" in html
    visible = re.sub(
        r'<script type="application/json" id="aasds-data">.*?</script>',
        "",
        html,
        flags=re.S,
    )
    assert EMPTY_MARK not in visible
    assert UNLABELED in visible


def test_render_file_roundtrip_uses_required_encodings(tmp_path):
    inp = tmp_path / "in.json"
    out = tmp_path / "out.html"
    with inp.open("w", encoding="utf-8-sig") as handle:
        handle.write(json.dumps(_sample_data(), ensure_ascii=False))
    skin.render_file(str(inp), str(out))
    with out.open("r", encoding="utf-8") as handle:
        html = handle.read()
    assert "Sample Dossier" in html
