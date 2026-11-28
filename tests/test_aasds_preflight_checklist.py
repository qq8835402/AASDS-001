# -*- coding: utf-8 -*-
"""Unit tests for the AASDS-001 preflight checklist generator (ASCII only)."""

from __future__ import annotations

import json
import subprocess
import sys
from pathlib import Path

import pytest

SCRIPTS_DIR = Path(__file__).resolve().parents[1] / "scripts"
sys.path.insert(0, str(SCRIPTS_DIR))

import aasds_preflight_checklist as checklist  # noqa: E402

EMPTY_MARK = "\u539f\u6587\u672a\u6807\u6ce8"
UNLABELED = "\u672a\u6807\u6ce8"
HEAD_OVERVIEW = "\u51fa\u7248\u6982\u89c8"
HEAD_VISUAL = "\u89c6\u89c9\u7d20\u6750\u5bf9\u8d26\u8868"
HEAD_EVIDENCE = "\u8bc1\u636e\u6eaf\u6e90\u7f3a\u53e3\u6e05\u5355"
HEAD_FIELDS = "\u5b57\u6bb5\u7a7a\u503c\u63d0\u9192"
LABEL_EVENTS = "\u603b\u4e8b\u4ef6\u6570"
LABEL_SOURCES = "\u603b\u4fe1\u6e90\u6570"
LABEL_INLINED = "\u5df2\u5185\u8054 Base64"
LABEL_RELATIVE = "\u76f8\u5bf9\u8def\u5f84"
LABEL_WITH_IMAGE = "\u6709\u56fe"
LABEL_PENDING = "is-pending \u5f85\u8865\u56fe"
HEAD_PENDING_LIST = "is-pending \u5f85\u8865\u56fe\u6e05\u5355"
HEAD_NONE_LIST = "\u65e0\u914d\u56fe\u6e05\u5355"
HEAD_INTERCEPT = "\u62e6\u622a/\u5916\u94fe"
NO_GAP = "\u65e0\u7f3a\u53e3"
NO_EMPTY = "\u65e0\u7a7a\u503c"
SCRIPT = SCRIPTS_DIR / "aasds_preflight_checklist.py"
REF_DIR = Path("/workspace/giie-task-20261126-c/refs")
PNG_DATA_URI = "data:image/png;base64,iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAQAAAC1HAwCAAAAC0lEQVR42mP8/x8AAwMCAO+ip1s="


def _write_json(path: Path, data, sig=False):
    payload = json.dumps(data, ensure_ascii=False, indent=2)
    encoding = "utf-8-sig" if sig else "utf-8"
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("w", encoding=encoding, newline="\n") as handle:
        handle.write(payload)
    return path


def _read_text(path: Path, encoding="utf-8"):
    with path.open("r", encoding=encoding) as handle:
        return handle.read()


def _run(args, cwd=None):
    return subprocess.run(
        [sys.executable, str(SCRIPT), *args],
        capture_output=True,
        text=True,
        check=False,
        cwd=cwd,
    )


def _section(markdown: str, heading: str, *stop_headings: str) -> str:
    start = markdown.find(heading)
    assert start >= 0, "missing heading: %s" % heading
    end = len(markdown)
    for stop in stop_headings:
        pos = markdown.find(stop, start + len(heading))
        if pos != -1:
            end = min(end, pos)
    return markdown[start:end]


def _rich_data():
    return {
        "publication_meta": {
            "publication_id": "PUB-1",
            "title": "Sample Dossier",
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
            },
            {"name": "ignored source without id"},
            "not-a-source",
        ],
        "events": [
            {
                "event_id": "EVT-PHOTO-INLINE",
                "title": "Inlined Photo Event",
                "season": "Spring",
                "date_range": "2026-03-01 to 2026-03-10",
                "district": "District A",
                "category": "Festival",
                "admission": "Free",
                "source_ref": "SRC-URL",
                "media_status": "real_photo",
                "ai_visual": False,
                "ai_visual_label": "REAL_PHOTO_LOCKED",
                "image": PNG_DATA_URI,
            },
            {
                "event_id": "EVT-PHOTO-REL",
                "title": "Relative Photo Event",
                "season": "Summer",
                "date_range": "2026-07-01",
                "district": "District B",
                "category": "Parade",
                "admission": "Ticket",
                "source_ref": "SRC-LOCAL",
                "media_status": "real_photo",
                "ai_visual": "false",
                "image": "photos/foo.jpg",
            },
            {
                "event_id": "EVT-AI-IMG",
                "title": "AI With Image Event",
                "season": "Autumn",
                "date_range": "2026-10-01",
                "district": "District C",
                "category": "Exhibit",
                "admission": "Free",
                "source_ref": "SRC-URL",
                "ai_visual": True,
                "ai_visual_label": "should-not-drive-class",
                "image": "photos/ai-concept.png",
            },
            {
                "event_id": "EVT-AI-PENDING",
                "title": "AI Pending Event",
                "season": "Winter",
                "date_range": "2026-12-01",
                "district": "District D",
                "category": "Exhibition",
                "admission": "Free",
                "source_ref": "SRC-LOCAL",
                "media_status": "ai_visual_pending",
                "ai_visual": "true",
            },
            {
                "event_id": "EVT-NONE",
                "title": "No Art Event",
                "season": "Spring",
                "date_range": "2026-04-01",
                "district": "District A",
                "category": "Talk",
                "admission": "Free",
                "source_ref": "SRC-URL",
            },
            {
                "event_id": "EVT-REMOTE",
                "title": "Remote Image Event",
                "season": "Spring",
                "date_range": "2026-05-01",
                "district": "District E",
                "category": "Show",
                "admission": "Free",
                "source_ref": "SRC-URL",
                "media_status": "real_photo",
                "ai_visual": False,
                "image": "https://cdn.example.com/photo.jpg",
            },
            {"title": "Skipped event without event_id", "image": "photos/x.jpg"},
            "not-an-event",
        ],
    }


def test_full_statistics_bom_read_no_bom_write_input_unmutated(tmp_path):
    data = _rich_data()
    inp = _write_json(tmp_path / "input.json", data, sig=True)
    original = inp.read_bytes()
    assert original.startswith(b"\xef\xbb\xbf")
    out = tmp_path / "nested" / "checklist.md"

    result = checklist.write_checklist(inp, out)
    markdown = result["markdown"]
    written = out.read_bytes()

    assert inp.read_bytes() == original
    assert written[:3] != b"\xef\xbb\xbf"
    with out.open("r", encoding="utf-8") as handle:
        from_disk = handle.read()
    assert from_disk == markdown
    assert HEAD_OVERVIEW in markdown
    assert HEAD_VISUAL in markdown
    assert "PUB-1" in markdown
    assert "Sample Dossier" in markdown
    assert "Edition 1" in markdown
    assert "%s | 6" % LABEL_EVENTS in markdown
    assert "%s | 2" % LABEL_SOURCES in markdown

    visual = _section(markdown, HEAD_VISUAL, "## %s" % HEAD_EVIDENCE)
    photo = _section(visual, "### photo", "### ai_visual")
    assert "- \u8ba1\u6570\uff1a2" in photo
    assert "%s\uff1a1" % LABEL_INLINED in photo
    assert "%s\uff1a1" % LABEL_RELATIVE in photo

    ai = _section(visual, "### ai_visual", "### media-none")
    assert "%s\uff1a1" % LABEL_WITH_IMAGE in ai
    assert "%s\uff1a1" % LABEL_PENDING in ai
    pending = _section(ai, HEAD_PENDING_LIST, "### media-none")
    assert "EVT-AI-PENDING" in pending
    assert "AI Pending Event" in pending
    assert "EVT-AI-IMG" not in pending

    none = _section(visual, "### media-none", "### %s" % HEAD_INTERCEPT)
    none_list = _section(none, HEAD_NONE_LIST, "### %s" % HEAD_INTERCEPT)
    assert "EVT-NONE" in none_list
    assert "No Art Event" in none_list
    assert "EVT-PHOTO-INLINE" not in none_list
    assert "EVT-PHOTO-REL" not in none_list
    assert "EVT-AI-IMG" not in none_list

    intercept = _section(visual, HEAD_INTERCEPT, "## %s" % HEAD_EVIDENCE)
    assert "EVT-REMOTE" in intercept
    assert "https://cdn.example.com/photo.jpg" not in markdown or "EVT-REMOTE" in intercept
    assert "%s\uff1a1" % LABEL_INLINED in photo
    assert "EVT-REMOTE" not in photo


def test_evidence_gap_missing_and_unmatched_not_matching(tmp_path):
    data = {
        "publication_meta": {
            "publication_id": "PUB-GAP",
            "title": "Gap Fixture",
            "edition": "E1",
        },
        "sources": [{"source_id": "SRC-OK", "name": "Ok Source"}],
        "events": [
            {
                "event_id": "EVT-OK",
                "title": "Matched Source Event",
                "source_ref": "SRC-OK",
                "season": "Spring",
                "district": "A",
                "category": "Fest",
                "admission": "Free",
                "date_range": "2026-01-01",
            },
            {
                "event_id": "EVT-MISSING-REF",
                "title": "Missing Source Event",
                "season": "Spring",
                "district": "A",
                "category": "Fest",
                "admission": "Free",
                "date_range": "2026-01-01",
            },
            {
                "event_id": "EVT-EMPTY-REF",
                "title": "Empty Ref Event",
                "source_ref": EMPTY_MARK,
                "season": "Spring",
                "district": "A",
                "category": "Fest",
                "admission": "Free",
                "date_range": "2026-01-01",
            },
            {
                "event_id": "EVT-UNMATCHED",
                "title": "Unmatched Source Event",
                "source_ref": "SRC-DOES-NOT-EXIST",
                "season": "Spring",
                "district": "A",
                "category": "Fest",
                "admission": "Free",
                "date_range": "2026-01-01",
            },
        ],
    }
    inp = _write_json(tmp_path / "gaps.json", data)
    out = tmp_path / "gaps.md"
    markdown = checklist.write_checklist(inp, out)["markdown"]
    section = _section(markdown, HEAD_EVIDENCE, "## %s" % HEAD_FIELDS)
    assert "EVT-MISSING-REF" in section
    assert "Missing Source Event" in section
    assert "EVT-EMPTY-REF" in section
    assert "Empty Ref Event" in section
    assert "EVT-UNMATCHED" in section
    assert "Unmatched Source Event" in section
    assert "SRC-DOES-NOT-EXIST" in section
    assert "EVT-OK" not in section
    assert "Matched Source Event" not in section
    assert NO_GAP not in section
    reminder = "\u8bf7\u4eba\u5de5\u8865\u9f50\u4e00\u624b\u4fe1\u6e90\u3002"
    assert reminder in section


def test_empty_field_reminders_by_field(tmp_path):
    data = {
        "publication_meta": {
            "publication_id": "PUB-FIELDS",
            "title": "Field Fixture",
            "edition": "E1",
        },
        "sources": [{"source_id": "SRC-OK", "name": "Ok"}],
        "events": [
            {
                "event_id": "EVT-FILLED",
                "title": "All Filled",
                "source_ref": "SRC-OK",
                "season": "Spring",
                "district": "District A",
                "category": "Festival",
                "admission": "Free",
                "date_range": "2026-03-01",
            },
            {
                "event_id": "EVT-SEASON",
                "title": "Blank Season",
                "source_ref": "SRC-OK",
                "season": "",
                "district": "District A",
                "category": "Festival",
                "admission": "Free",
                "date_range": "2026-03-01",
            },
            {
                "event_id": "EVT-DISTRICT",
                "title": "Literal District",
                "source_ref": "SRC-OK",
                "season": "Spring",
                "district": EMPTY_MARK,
                "category": "Festival",
                "admission": "Free",
                "date_range": "2026-03-01",
            },
            {
                "event_id": "EVT-CATEGORY",
                "title": "Missing Category",
                "source_ref": "SRC-OK",
                "season": "Spring",
                "district": "District A",
                "admission": "Free",
                "date_range": "2026-03-01",
            },
            {
                "event_id": "EVT-ADMISSION",
                "title": "Whitespace Admission",
                "source_ref": "SRC-OK",
                "season": "Spring",
                "district": "District A",
                "category": "Festival",
                "admission": "   ",
                "date_range": "2026-03-01",
            },
            {
                "event_id": "EVT-DATE",
                "title": "Literal Date",
                "source_ref": "SRC-OK",
                "season": "Spring",
                "district": "District A",
                "category": "Festival",
                "admission": "Free",
                "date_range": EMPTY_MARK,
            },
        ],
    }
    inp = _write_json(tmp_path / "fields.json", data)
    out = tmp_path / "fields.md"
    markdown = checklist.write_checklist(inp, out)["markdown"]
    fields = _section(markdown, HEAD_FIELDS)
    season = _section(fields, "### season", "### district")
    district = _section(fields, "### district", "### category")
    category = _section(fields, "### category", "### admission")
    admission = _section(fields, "### admission", "### date_range")
    date_range = _section(fields, "### date_range")

    assert "EVT-SEASON" in season
    assert "EVT-FILLED" not in season
    assert "EVT-DISTRICT" not in season
    assert "EVT-DISTRICT" in district
    assert "EVT-FILLED" not in district
    assert "EVT-CATEGORY" in category
    assert "EVT-FILLED" not in category
    assert "EVT-ADMISSION" in admission
    assert "EVT-FILLED" not in admission
    assert "EVT-DATE" in date_range
    assert "EVT-FILLED" not in date_range
    assert NO_EMPTY not in season
    assert NO_EMPTY not in district


def test_empty_and_partial_data_no_crash(tmp_path):
    cases = [
        {},
        {"publication_meta": {}, "sources": [], "events": []},
        {"publication_meta": {"title": EMPTY_MARK}},
        {
            "publication_meta": "bad",
            "sources": {"not": "a list"},
            "events": [
                {"title": "no id"},
                {"event_id": ""},
                {"event_id": EMPTY_MARK, "title": "literal id"},
                "skip-me",
            ],
        },
    ]
    for index, data in enumerate(cases):
        markdown = checklist.build_checklist(data)
        assert isinstance(markdown, str)
        assert HEAD_OVERVIEW in markdown
        assert HEAD_VISUAL in markdown
        assert HEAD_EVIDENCE in markdown
        assert HEAD_FIELDS in markdown
        assert "%s | 0" % LABEL_EVENTS in markdown
        assert "%s | 0" % LABEL_SOURCES in markdown
        assert NO_GAP in markdown
        for key in ("season", "district", "category", "admission", "date_range"):
            block = _section(
                _section(markdown, HEAD_FIELDS),
                "### %s" % key,
                *["### %s" % other for other in (
                    "season",
                    "district",
                    "category",
                    "admission",
                    "date_range",
                ) if other != key],
            )
            assert NO_EMPTY in block

        inp = _write_json(tmp_path / ("partial-%s.json" % index), data)
        out = tmp_path / "out" / ("partial-%s.md" % index)
        proc = _run(["--input", str(inp), "--output", str(out)])
        assert proc.returncode == 0, proc.stderr
        assert out.is_file()
        with out.open("r", encoding="utf-8") as handle:
            text = handle.read()
        assert text
        assert HEAD_OVERVIEW in text

    empty_overview = checklist.build_checklist({})
    overview = _section(empty_overview, HEAD_OVERVIEW, "## %s" % HEAD_VISUAL)
    assert overview.count(UNLABELED) >= 3


def test_cli_missing_file_and_invalid_json(tmp_path):
    missing = tmp_path / "no-such.json"
    out = tmp_path / "out.md"
    proc = _run(["--input", str(missing), "--output", str(out)])
    assert proc.returncode != 0
    assert "input file not found" in proc.stderr
    assert not out.exists()

    bad = tmp_path / "bad.json"
    with bad.open("w", encoding="utf-8", newline="\n") as handle:
        handle.write("{not json")
    proc = _run(["--input", str(bad), "--output", str(out)])
    assert proc.returncode != 0
    assert "invalid JSON" in proc.stderr
    assert not out.exists()

    array_root = tmp_path / "array.json"
    with array_root.open("w", encoding="utf-8", newline="\n") as handle:
        handle.write("[1, 2]")
    proc = _run(["--input", str(array_root), "--output", str(out)])
    assert proc.returncode != 0
    assert "JSON root must be an object" in proc.stderr
    assert not out.exists()


def test_encodings_declared_and_output_has_no_bom(tmp_path):
    source = Path(checklist.__file__).read_text(encoding="utf-8")
    assert 'encoding="utf-8-sig"' in source
    assert 'encoding="utf-8"' in source

    data = _rich_data()
    inp = _write_json(tmp_path / "enc.json", data, sig=True)
    out = tmp_path / "enc.md"
    checklist.write_checklist(inp, out)
    raw = out.read_bytes()
    assert raw[:3] != b"\xef\xbb\xbf"
    with out.open("r", encoding="utf-8") as handle:
        text = handle.read()
    assert HEAD_OVERVIEW in text
    assert text.encode("utf-8") == raw or raw.decode("utf-8") == text


def test_filled_publication_has_no_evidence_or_field_gaps():
    data = {
        "publication_meta": {
            "publication_id": "PUB-OK",
            "title": "Clean",
            "edition": "E1",
        },
        "sources": [{"source_id": "SRC-OK", "name": "Ok"}],
        "events": [
            {
                "event_id": "EVT-OK",
                "title": "Clean Event",
                "source_ref": "SRC-OK",
                "season": "Spring",
                "district": "A",
                "category": "Fest",
                "admission": "Free",
                "date_range": "2026-01-01",
                "media_status": "real_photo",
                "ai_visual": False,
                "image": "photos/foo.jpg",
            }
        ],
    }
    markdown = checklist.build_checklist(data)
    evidence = _section(markdown, HEAD_EVIDENCE, "## %s" % HEAD_FIELDS)
    assert NO_GAP in evidence
    assert "EVT-OK" not in evidence
    fields = _section(markdown, HEAD_FIELDS)
    for key in ("season", "district", "category", "admission", "date_range"):
        others = [
            item
            for item in ("season", "district", "category", "admission", "date_range")
            if item != key
        ]
        block = _section(fields, "### %s" % key, *["### %s" % item for item in others])
        assert NO_EMPTY in block
        assert "EVT-OK" not in block


def test_ai_visual_label_does_not_drive_media_class():
    data = {
        "publication_meta": {"publication_id": "PUB-LBL", "title": "L", "edition": "E"},
        "sources": [{"source_id": "SRC-OK", "name": "Ok"}],
        "events": [
            {
                "event_id": "EVT-FAKE-AI-LABEL",
                "title": "Photo despite AI label",
                "source_ref": "SRC-OK",
                "season": "Spring",
                "district": "A",
                "category": "Fest",
                "admission": "Free",
                "date_range": "2026-01-01",
                "ai_visual": False,
                "media_status": "real_photo",
                "ai_visual_label": "AI_VISUAL_PENDING",
                "image": "photos/foo.jpg",
            }
        ],
    }
    markdown = checklist.build_checklist(data)
    visual = _section(markdown, HEAD_VISUAL, "## %s" % HEAD_EVIDENCE)
    photo = _section(visual, "### photo", "### ai_visual")
    pending = _section(visual, HEAD_PENDING_LIST, "### media-none")
    none = _section(visual, HEAD_NONE_LIST, "### %s" % HEAD_INTERCEPT)
    assert "%s\uff1a1" % LABEL_RELATIVE in photo
    assert "EVT-FAKE-AI-LABEL" not in pending
    assert "EVT-FAKE-AI-LABEL" not in none


@pytest.mark.skipif(not REF_DIR.is_dir(), reason="reference JSON dir not present")
@pytest.mark.parametrize(
    "name",
    ("publication_data.json", "macao_2026_events.json"),
)
def test_reference_json_smoke_optional(tmp_path, name):
    src = REF_DIR / name
    if not src.is_file():
        pytest.skip("reference JSON not present: %s" % name)
    out = tmp_path / (Path(name).stem + ".md")
    proc = _run(["--input", str(src), "--output", str(out)])
    assert proc.returncode == 0, proc.stderr
    assert out.is_file()
    raw = out.read_bytes()
    assert raw[:3] != b"\xef\xbb\xbf"
    assert len(raw) > 0
    with out.open("r", encoding="utf-8") as handle:
        text = handle.read()
    assert HEAD_OVERVIEW in text
    assert HEAD_VISUAL in text
    assert HEAD_EVIDENCE in text
    assert HEAD_FIELDS in text
