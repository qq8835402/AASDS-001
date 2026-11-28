# -*- coding: utf-8 -*-
"""Unit tests for the AASDS-001 multi-skin router (ASCII only)."""

from __future__ import annotations

import json
import subprocess
import sys
from pathlib import Path

import pytest

SCRIPTS_DIR = Path(__file__).resolve().parents[1] / "scripts"
sys.path.insert(0, str(SCRIPTS_DIR))

import aasds_skin_router as router  # noqa: E402

UNLABELED = "\u672a\u6807\u6ce8"
EMPTY_MARK = "\u539f\u6587\u672a\u6807\u6ce8"
SOURCE_MISSING = "\u4fe1\u6e90\u7f3a\u5931"
WATERMARK = "AI \u89c6\u89c9\u6982\u5ff5\u56fe \u00b7 \u4ec5\u4f9b\u53c2\u8003"
NAV_DOSSIER = "\u5546\u52a1\u60c5\u62a5\u5185\u53c2\u7248"
NAV_CONCIERGE = "\u5962\u534e\u5ea6\u5047\u793c\u5bbe\u7248"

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


def _write_json(path: Path, data, sig=False):
    payload = json.dumps(data, ensure_ascii=False, indent=2)
    encoding = "utf-8-sig" if sig else "utf-8"
    with path.open("w", encoding=encoding) as handle:
        handle.write(payload)
    return path


def _out_names(out_dir: Path):
    return sorted(path.name for path in out_dir.iterdir() if path.is_file())


def _embed_payload(html_text: str):
    marker = 'id="aasds-data"'
    assert marker in html_text
    start = html_text.find(">", html_text.find(marker)) + 1
    end = html_text.find("</script>", start)
    return json.loads(html_text[start:end])


def _minimal_ok_html(source_data, watermark=True, ai_frame=True, missing_marker=True):
    frames = []
    if ai_frame:
        badge = WATERMARK if watermark else ""
        frames.append(
            '<figure class="media-frame ai_visual is-pending">'
            '<span class="ai-visual-badge">%s</span></figure>' % badge
        )
    frames.append('<figure class="media-frame photo"><img src="photo.jpg" alt="x"></figure>')
    frames.append('<figure class="media-frame media-none"></figure>')
    alert = SOURCE_MISSING if missing_marker else ""
    payload = json.dumps(source_data, ensure_ascii=False)
    payload = payload.replace("<", "\\u003c")
    return (
        "<!DOCTYPE html><html><body>"
        + "".join(frames)
        + "<p>%s</p>" % alert
        + '<script type="application/json" id="aasds-data">%s</script>' % payload
        + "</body></html>"
    )


def test_skin_dossier_writes_only_dossier_html(tmp_path):
    inp = _write_json(tmp_path / "macao_2026_events.json", _sample_data())
    out_dir = tmp_path / "out"
    result = router.render_and_export(inp, out_dir, skin="dossier")
    assert result["skins"] == ["dossier"]
    expected = out_dir / "macao_2026_events_dossier.html"
    assert expected.is_file()
    assert _out_names(out_dir) == ["macao_2026_events_dossier.html"]
    with expected.open("r", encoding="utf-8") as handle:
        html_text = handle.read()
    router.audit_html_gates(html_text, _sample_data())
    payload = _embed_payload(html_text)
    assert payload["publication_meta"]["publication_id"] == "PUB-1"
    assert "id=\"aasds-data\"" in html_text
    assert "application/json" in html_text
    assert SOURCE_MISSING in html_text
    assert WATERMARK in html_text


def test_skin_concierge_writes_only_concierge_html(tmp_path):
    inp = _write_json(tmp_path / "sample.json", _sample_data())
    out_dir = tmp_path / "out"
    result = router.render_and_export(inp, out_dir, skin="concierge")
    assert result["skins"] == ["concierge"]
    expected = out_dir / "sample_concierge.html"
    assert expected.is_file()
    assert _out_names(out_dir) == ["sample_concierge.html"]
    with expected.open("r", encoding="utf-8") as handle:
        html_text = handle.read()
    router.audit_html_gates(html_text, _sample_data())
    assert _embed_payload(html_text)["events"][0]["event_id"] == "EVT-01"


def test_skin_all_writes_both_and_index(tmp_path):
    inp = _write_json(tmp_path / "bundle.json", _sample_data())
    out_dir = tmp_path / "out"
    result = router.render_and_export(inp, out_dir, skin="all")
    assert result["skins"] == ["dossier", "concierge"]
    names = _out_names(out_dir)
    assert names == [
        "bundle_concierge.html",
        "bundle_dossier.html",
        "index.html",
    ]
    with (out_dir / "index.html").open("r", encoding="utf-8") as handle:
        index_html = handle.read()
    for needle in CDN_NEEDLES:
        assert needle.lower() not in index_html.lower()
    assert "@import" not in index_html.lower()
    assert 'src="http' not in index_html.lower()
    assert 'href="http' not in index_html.lower()
    assert "bundle_dossier.html" in index_html
    assert "bundle_concierge.html" in index_html
    assert NAV_DOSSIER in index_html
    assert NAV_CONCIERGE in index_html
    assert "<style>" in index_html
    assert "file://" not in index_html


def test_skin_auto_routes_to_dossier_on_r1_marker(tmp_path):
    data = _sample_data()
    data["events"][0]["highlight"] = "flag R1_WEAPON_UPGRADE in notes"
    assert router.route_skin(data) == "dossier"
    inp = _write_json(tmp_path / "intel.json", data)
    out_dir = tmp_path / "out"
    result = router.render_and_export(inp, out_dir, skin="auto")
    assert result["skins"] == ["dossier"]
    assert _out_names(out_dir) == ["intel_dossier.html"]


def test_skin_auto_routes_to_dossier_on_r2_nested_marker(tmp_path):
    data = _sample_data()
    data["events"][1]["intel"] = {"code": "R2_OPP_VALIDATION"}
    assert router.route_skin(data) == "dossier"
    inp = _write_json(tmp_path / "nested.json", data)
    out_dir = tmp_path / "out"
    router.render_and_export(inp, out_dir, skin="auto")
    assert _out_names(out_dir) == ["nested_dossier.html"]


def test_skin_auto_routes_to_concierge_without_markers(tmp_path):
    data = _sample_data()
    assert router.route_skin(data) == "concierge"
    inp = _write_json(tmp_path / "leisure.json", data)
    out_dir = tmp_path / "out"
    result = router.render_and_export(inp, out_dir, skin="auto")
    assert result["skins"] == ["concierge"]
    assert _out_names(out_dir) == ["leisure_concierge.html"]


def test_route_skin_matches_marker_in_event_key():
    data = _sample_data()
    data["events"][0]["R1_WEAPON_UPGRADE"] = "present"
    assert router.route_skin(data) == "dossier"


def test_cli_default_is_all():
    parser = router.build_parser()
    args = parser.parse_args(["--input", "in.json", "--out-dir", "out"])
    assert args.skin == "all"


def test_cli_smoke_writes_files_and_exits_zero(tmp_path):
    inp = _write_json(tmp_path / "cli.json", _sample_data())
    out_dir = tmp_path / "cli-out"
    proc = subprocess.run(
        [
            sys.executable,
            str(SCRIPTS_DIR / "aasds_skin_router.py"),
            "--input",
            str(inp),
            "--out-dir",
            str(out_dir),
        ],
        capture_output=True,
        text=True,
    )
    assert proc.returncode == 0, proc.stderr
    assert _out_names(out_dir) == [
        "cli_concierge.html",
        "cli_dossier.html",
        "index.html",
    ]


def test_cli_errors_missing_file_and_invalid_json(tmp_path):
    out_dir = tmp_path / "out"
    missing = tmp_path / "no-such.json"
    code = router.main(
        ["--input", str(missing), "--out-dir", str(out_dir), "--skin", "dossier"]
    )
    assert code != 0
    assert not out_dir.exists() or _out_names(out_dir) == []

    bad = tmp_path / "bad.json"
    with bad.open("w", encoding="utf-8") as handle:
        handle.write("{not-json")
    code = router.main(
        ["--input", str(bad), "--out-dir", str(out_dir), "--skin", "dossier"]
    )
    assert code != 0
    if out_dir.exists():
        assert _out_names(out_dir) == []


def test_cli_errors_missing_required_keys(tmp_path):
    incomplete = tmp_path / "incomplete.json"
    with incomplete.open("w", encoding="utf-8") as handle:
        json.dump({"publication_meta": {}, "sources": []}, handle)
    out_dir = tmp_path / "out"
    code = router.main(
        [
            "--input",
            str(incomplete),
            "--out-dir",
            str(out_dir),
            "--skin",
            "concierge",
        ]
    )
    assert code != 0
    if out_dir.exists():
        assert _out_names(out_dir) == []


def test_cli_invalid_skin_exits_nonzero(tmp_path):
    inp = _write_json(tmp_path / "ok.json", _sample_data())
    proc = subprocess.run(
        [
            sys.executable,
            str(SCRIPTS_DIR / "aasds_skin_router.py"),
            "--input",
            str(inp),
            "--out-dir",
            str(tmp_path / "out"),
            "--skin",
            "unknown",
        ],
        capture_output=True,
        text=True,
    )
    assert proc.returncode != 0
    combined = (proc.stderr or "") + (proc.stdout or "")
    assert "skin" in combined.lower() or "invalid" in combined.lower()


def test_bom_safe_read(tmp_path):
    inp = _write_json(tmp_path / "bom.json", _sample_data(), sig=True)
    raw = inp.read_bytes()
    assert raw.startswith(b"\xef\xbb\xbf")
    out_dir = tmp_path / "out"
    router.render_and_export(inp, out_dir, skin="dossier")
    with (out_dir / "bom_dossier.html").open("r", encoding="utf-8") as handle:
        html_text = handle.read()
    assert _embed_payload(html_text)["publication_meta"]["title"] == "Sample Dossier"


def test_encodings_declared_in_router_and_test_io(tmp_path):
    src = (SCRIPTS_DIR / "aasds_skin_router.py").read_text(encoding="utf-8")
    assert 'encoding="utf-8-sig"' in src
    assert 'encoding="utf-8"' in src
    inp = tmp_path / "roundtrip.json"
    with inp.open("w", encoding="utf-8-sig") as handle:
        json.dump(_sample_data(), handle, ensure_ascii=False)
    out_dir = tmp_path / "out"
    router.render_and_export(inp, out_dir, skin="concierge")
    with (out_dir / "roundtrip_concierge.html").open("r", encoding="utf-8") as handle:
        html_text = handle.read()
    assert "aasds-data" in html_text


def test_audit_passes_on_real_render_with_unmatched_source_ref():
    data = _sample_data()
    dossier_html = router.intelligence_dossier_skin.render_html(data)
    concierge_html = router.resort_concierge_skin.render_html(data)
    router.audit_html_gates(dossier_html, data)
    router.audit_html_gates(concierge_html, data)
    assert SOURCE_MISSING in dossier_html
    assert SOURCE_MISSING in concierge_html
    assert EMPTY_MARK not in router._strip_aasds_scripts(dossier_html)
    assert EMPTY_MARK not in router._strip_aasds_scripts(concierge_html)
    assert UNLABELED in dossier_html
    assert WATERMARK in dossier_html
    assert WATERMARK in concierge_html


def test_gate1_cdn_and_external_resources_fuse():
    data = _sample_data()
    base = _minimal_ok_html(data)
    router.audit_html_gates(base, data)

    with pytest.raises(router.HtmlQualityGateError) as exc_cdn:
        router.audit_html_gates(
            base.replace(
                "</body>",
                '<script src="https://cdnjs.cloudflare.com/ajax/libs/x.js"></script></body>',
            ),
            data,
        )
    assert "Gate 1" in str(exc_cdn.value)

    with pytest.raises(router.HtmlQualityGateError) as exc_script:
        router.audit_html_gates(
            base.replace(
                "</body>",
                '<script src="https://example.com/app.js"></script></body>',
            ),
            data,
        )
    assert "Gate 1" in str(exc_script.value)

    with pytest.raises(router.HtmlQualityGateError) as exc_import:
        router.audit_html_gates(
            base.replace(
                "<body>",
                "<body><style>@import url('https://fonts.googleapis.com/css?family=X');</style>",
            ),
            data,
        )
    assert "Gate 1" in str(exc_import.value)

    with pytest.raises(router.HtmlQualityGateError) as exc_img:
        router.audit_html_gates(
            base.replace(
                "</body>",
                '<img src="https://example.com/pic.jpg" alt="x"></body>',
            ),
            data,
        )
    assert "Gate 1" in str(exc_img.value)

    with pytest.raises(router.HtmlQualityGateError) as exc_proto:
        router.audit_html_gates(
            base.replace(
                "</body>",
                '<link rel="stylesheet" href="//unpkg.com/x.css"></body>',
            ),
            data,
        )
    assert "Gate 1" in str(exc_proto.value)


def test_gate1_fuse_prevents_write(tmp_path):
    inp = _write_json(tmp_path / "sample.json", _sample_data())
    out_dir = tmp_path / "out"

    def _inject(_name, html_text):
        return html_text.replace(
            "</body>",
            '<script src="https://cdn.jsdelivr.net/npm/x.js"></script></body>',
        )

    with pytest.raises(router.HtmlQualityGateError) as exc:
        router.render_and_export(
            inp, out_dir, skin="dossier", html_transform=_inject
        )
    assert "Gate 1" in str(exc.value)
    assert not out_dir.exists() or _out_names(out_dir) == []
    assert not (out_dir / "sample_dossier.html").exists()


def test_skin_all_fail_closed_writes_nothing_when_one_skin_fails(tmp_path):
    inp = _write_json(tmp_path / "sample.json", _sample_data())
    out_dir = tmp_path / "out"

    def _inject(name, html_text):
        if name == "concierge":
            return html_text.replace(
                "</body>",
                '<img src="https://example.org/x.png" alt="x"></body>',
            )
        return html_text

    with pytest.raises(router.HtmlQualityGateError) as exc:
        router.render_and_export(inp, out_dir, skin="all", html_transform=_inject)
    assert "Gate 1" in str(exc.value)
    assert not out_dir.exists() or _out_names(out_dir) == []
    assert not (out_dir / "index.html").exists()
    assert not (out_dir / "sample_dossier.html").exists()
    assert not (out_dir / "sample_concierge.html").exists()


def test_gate2_watermark_fuses():
    data = _sample_data()
    ok = _minimal_ok_html(data)
    router.audit_html_gates(ok, data)

    with pytest.raises(router.HtmlQualityGateError) as exc_missing:
        router.audit_html_gates(
            _minimal_ok_html(data, watermark=False, ai_frame=True), data
        )
    assert "Gate 2" in str(exc_missing.value)

    extra = ok.replace(
        "</body>",
        '<figure class="ai_visual media-frame">no badge here</figure></body>',
    )
    with pytest.raises(router.HtmlQualityGateError) as exc_mismatch:
        router.audit_html_gates(extra, data)
    assert "Gate 2" in str(exc_mismatch.value)

    photo_dirty = ok.replace(
        '<figure class="media-frame photo"><img src="photo.jpg" alt="x"></figure>',
        '<figure class="media-frame photo"><span>%s</span></figure>' % WATERMARK,
    )
    with pytest.raises(router.HtmlQualityGateError) as exc_photo:
        router.audit_html_gates(photo_dirty, data)
    assert "Gate 2" in str(exc_photo.value)

    none_dirty = ok.replace(
        '<figure class="media-frame media-none"></figure>',
        '<div class="media-frame media-none"><p>%s</p></div>' % WATERMARK,
    )
    with pytest.raises(router.HtmlQualityGateError) as exc_none:
        router.audit_html_gates(none_dirty, data)
    assert "Gate 2" in str(exc_none.value)


def test_gate2_fuse_prevents_write(tmp_path):
    inp = _write_json(tmp_path / "sample.json", _sample_data())
    out_dir = tmp_path / "out"

    def _strip_wm(_name, html_text):
        return html_text.replace(WATERMARK, "")

    with pytest.raises(router.HtmlQualityGateError) as exc:
        router.render_and_export(
            inp, out_dir, skin="concierge", html_transform=_strip_wm
        )
    assert "Gate 2" in str(exc.value)
    assert not out_dir.exists() or _out_names(out_dir) == []


def test_gate3_missing_or_unparseable_embed_fuses():
    data = _sample_data()
    ok = _minimal_ok_html(data)
    missing = ok.replace(
        '<script type="application/json" id="aasds-data">',
        '<script type="application/json" id="other-data">',
    )
    with pytest.raises(router.HtmlQualityGateError) as exc_missing:
        router.audit_html_gates(missing, data)
    assert "Gate 3" in str(exc_missing.value)

    broken = ok.replace(
        '<script type="application/json" id="aasds-data">',
        '<script type="application/json" id="aasds-data">{not-json',
    ).replace("</script>", "}</script>", 1)
    # The replacement above may not yield invalid JSON reliably; force it.
    broken = (
        "<!DOCTYPE html><html><body>"
        '<figure class="media-frame ai_visual"><span>%s</span></figure>'
        % WATERMARK
        + '<script type="application/json" id="aasds-data">{not-json}</script>'
        + "<p>%s</p></body></html>" % SOURCE_MISSING
    )
    with pytest.raises(router.HtmlQualityGateError) as exc_bad:
        router.audit_html_gates(broken, data)
    assert "Gate 3" in str(exc_bad.value)


def test_gate3_accepts_unicode_escaped_less_than():
    data = _sample_data()
    html_text = _minimal_ok_html(data)
    assert "\\u003c" in html_text or "<" not in json.dumps(data).replace("<", "\\u003c")
    router.audit_html_gates(html_text, data)


def test_gate4_dirty_literal_outside_embed_fuses():
    data = _sample_data()
    ok = _minimal_ok_html(data)
    router.audit_html_gates(ok, data)
    dirty = ok.replace("<p>%s</p>" % SOURCE_MISSING, "<p>%s / %s</p>" % (SOURCE_MISSING, EMPTY_MARK))
    with pytest.raises(router.HtmlQualityGateError) as exc:
        router.audit_html_gates(dirty, data)
    assert "Gate 4" in str(exc.value)


def test_gate4_allows_literal_only_inside_embed():
    data = _sample_data()
    html_text = _minimal_ok_html(data)
    assert EMPTY_MARK in html_text
    router.audit_html_gates(html_text, data)


def test_gate5_missing_source_without_marker_fuses():
    data = _sample_data()
    html_text = _minimal_ok_html(data, missing_marker=False)
    with pytest.raises(router.HtmlQualityGateError) as exc:
        router.audit_html_gates(html_text, data)
    assert "Gate 5" in str(exc.value)


def test_gate5_not_required_when_all_sources_resolve():
    data = _sample_data()
    data["events"] = [event for event in data["events"] if event["event_id"] in ("EVT-01", "EVT-02")]
    html_text = _minimal_ok_html(data, missing_marker=False)
    router.audit_html_gates(html_text, data)


def test_gate5_happy_path_unmatched_source_ref_passes_with_real_skins(tmp_path):
    data = _sample_data()
    inp = _write_json(tmp_path / "missing-src.json", data)
    out_dir = tmp_path / "out"
    router.render_and_export(inp, out_dir, skin="all")
    for name in ("missing-src_dossier.html", "missing-src_concierge.html"):
        with (out_dir / name).open("r", encoding="utf-8") as handle:
            html_text = handle.read()
        assert SOURCE_MISSING in html_text
        router.audit_html_gates(html_text, data)


def _skip_if_missing(path: Path):
    if not path.is_file():
        pytest.skip("reference JSON not present: %s" % path)


@pytest.mark.parametrize(
    "filename",
    ["macao_2026_events.json", "publication_data.json"],
)
def test_reference_json_smoke(tmp_path, filename):
    data_path = REF_DIR / filename
    _skip_if_missing(data_path)
    with data_path.open("r", encoding="utf-8-sig") as handle:
        data = json.load(handle)
    out_dir = tmp_path / "out"
    router.render_and_export(data_path, out_dir, skin="all")
    stem = data_path.stem
    for name in ("%s_dossier.html" % stem, "%s_concierge.html" % stem, "index.html"):
        assert (out_dir / name).is_file()
    for skin_name in ("dossier", "concierge"):
        path = out_dir / ("%s_%s.html" % (stem, skin_name))
        with path.open("r", encoding="utf-8") as handle:
            html_text = handle.read()
        router.audit_html_gates(html_text, data)
        _embed_payload(html_text)
        remainder = router._strip_aasds_scripts(html_text)
        assert EMPTY_MARK not in remainder
        lowered = html_text.lower()
        for needle in CDN_NEEDLES:
            assert needle.lower() not in lowered
