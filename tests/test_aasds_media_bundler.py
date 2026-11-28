# -*- coding: utf-8 -*-
"""Unit tests for the AASDS-001 offline media bundler (ASCII only)."""

from __future__ import annotations

import base64
import json
import shutil
import subprocess
import sys
from pathlib import Path

import pytest

SCRIPTS_DIR = Path(__file__).resolve().parents[1] / "scripts"
sys.path.insert(0, str(SCRIPTS_DIR))

import aasds_media_bundler as bundler  # noqa: E402

EMPTY_MARK = "\u539f\u6587\u672a\u6807\u6ce8"
SCRIPT = SCRIPTS_DIR / "aasds_media_bundler.py"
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

# 1x1 transparent PNG (67 bytes)
MIN_PNG = (
    b"\x89PNG\r\n\x1a\n"
    b"\x00\x00\x00\rIHDR\x00\x00\x00\x01\x00\x00\x00\x01"
    b"\x08\x06\x00\x00\x00\x1f\x15\xc4\x89"
    b"\x00\x00\x00\nIDATx\x9cc\x00\x01\x00\x00\x05\x00\x01\r\n-\xb4"
    b"\x00\x00\x00\x00IEND\xaeB`\x82"
)
MIN_JPEG = b"\xff\xd8\xff\xd9"
MIN_WEBP = b"RIFF\x1a\x00\x00\x00WEBPVP8L\x0d\x00\x00\x00\x2f\x00\x00\x00\x10\x00\x00"
MIN_SVG = b'<svg xmlns="http://www.w3.org/2000/svg" width="1" height="1"></svg>'
PNG_DATA_URI = "data:image/png;base64," + base64.b64encode(MIN_PNG).decode("ascii")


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


def _read_json(path: Path):
    with path.open("r", encoding="utf-8") as handle:
        return json.load(handle)


def _write_bytes(path: Path, payload: bytes):
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("wb") as handle:
        handle.write(payload)
    return path


def _decode_data_uri(value: str) -> bytes:
    assert value.startswith("data:image/")
    assert ";base64," in value
    _, payload = value.split(";base64,", 1)
    assert payload == payload.strip()
    assert " " not in payload and "\n" not in payload
    return base64.b64decode(payload, validate=True)


def _run(args, cwd=None):
    return subprocess.run(
        [sys.executable, str(SCRIPT), *args],
        capture_output=True,
        text=True,
        check=False,
        cwd=cwd,
    )


def _embed_payload(html_text: str):
    marker = 'id="aasds-data"'
    assert marker in html_text
    start = html_text.find(">", html_text.find(marker)) + 1
    end = html_text.find("</script>", start)
    return json.loads(html_text[start:end])


def _visible_outside_embed(html_text: str) -> str:
    marker = 'id="aasds-data"'
    if marker not in html_text:
        return html_text
    start = html_text.find("<script", html_text.find(marker) - 80)
    if start < 0:
        start = html_text.find(marker)
    end = html_text.find("</script>", html_text.find(marker))
    if end >= 0:
        end += len("</script>")
    return html_text[:start] + html_text[end:]


def test_base64_inlining_roundtrip_and_input_unchanged(tmp_path):
    assets = tmp_path / "assets"
    cover = _write_bytes(assets / "cover.png", MIN_PNG)
    photo = _write_bytes(assets / "photos" / "event.jpg", MIN_JPEG)
    data = _sample_data()
    data["publication_meta"]["cover_image"] = "cover.png"
    data["events"][0]["image"] = "photos/event.jpg"
    inp = _write_json(tmp_path / "input.json", data)
    original_text = inp.read_bytes()
    out_json = tmp_path / "nested" / "bundled.json"

    stats = bundler.bundle_file(inp, assets, out_json)

    assert stats["inlined"] == 2
    assert stats["missing_degraded"] == 0
    assert stats["intercepted"] == 0
    assert inp.read_bytes() == original_text
    assert out_json.is_file()
    bundled = _read_json(out_json)
    cover_uri = bundled["publication_meta"]["cover_image"]
    event_uri = bundled["events"][0]["image"]
    assert cover_uri.startswith("data:image/png;base64,")
    assert event_uri.startswith("data:image/jpeg;base64,")
    assert _decode_data_uri(cover_uri) == MIN_PNG
    assert _decode_data_uri(event_uri) == MIN_JPEG
    assert bundled["events"][0]["media_status"] == "real_photo"
    with out_json.open("rb") as handle:
        raw = handle.read()
    assert not raw.startswith(b"\xef\xbb\xbf")


def test_bundle_publication_does_not_mutate_input_and_accepts_safe_absolute(tmp_path):
    assets = tmp_path / "assets"
    _write_bytes(assets / "cover.png", MIN_PNG)
    _write_bytes(assets / "shot.webp", MIN_WEBP)
    data = _sample_data()
    data["publication_meta"]["cover_image"] = "cover.png"
    data["events"][0]["image"] = str((assets / "shot.webp").resolve())
    snapshot = json.dumps(data, ensure_ascii=False)
    bundled, stats = bundler.bundle_publication(data, assets)
    assert json.dumps(data, ensure_ascii=False) == snapshot
    assert stats["inlined"] == 2
    assert bundled["events"][0]["image"].startswith("data:image/webp;base64,")
    assert _decode_data_uri(bundled["events"][0]["image"]) == MIN_WEBP
    assert bundled["publication_meta"]["cover_image"].startswith(
        "data:image/png;base64,"
    )


def test_bom_safe_read_and_utf8_write(tmp_path):
    assets = tmp_path / "assets"
    _write_bytes(assets / "icon.svg", MIN_SVG)
    data = _sample_data()
    data["publication_meta"]["cover_image"] = "icon.svg"
    inp = _write_json(tmp_path / "bom.json", data, sig=True)
    with inp.open("rb") as handle:
        assert handle.read(3) == b"\xef\xbb\xbf"
    out_json = tmp_path / "out.json"
    stats = bundler.bundle_file(inp, assets, out_json)
    assert stats["inlined"] == 1
    bundled = _read_json(out_json)
    assert bundled["publication_meta"]["title"] == "Sample Dossier"
    uri = bundled["publication_meta"]["cover_image"]
    assert uri.startswith("data:image/svg+xml;base64,")
    assert _decode_data_uri(uri) == MIN_SVG
    with out_json.open("rb") as handle:
        assert handle.read(3) != b"\xef\xbb\xbf"


def test_encodings_declared_in_bundler_and_test_io(tmp_path):
    source = Path(bundler.__file__).read_text(encoding="utf-8")
    assert 'encoding="utf-8-sig"' in source
    assert 'encoding="utf-8"' in source
    assets = tmp_path / "assets"
    assets.mkdir()
    data = _sample_data()
    inp = tmp_path / "roundtrip.json"
    with inp.open("w", encoding="utf-8") as handle:
        json.dump(data, handle, ensure_ascii=False)
    out_json = tmp_path / "bundled.json"
    bundler.bundle_file(inp, assets, out_json)
    with out_json.open("r", encoding="utf-8") as handle:
        bundled = json.load(handle)
    assert bundled["publication_meta"]["publication_id"] == "PUB-1"


def test_missing_image_degrade_non_ai_ai_and_cover(tmp_path):
    assets = tmp_path / "assets"
    assets.mkdir()
    data = _sample_data()
    data["publication_meta"]["cover_image"] = "missing-cover.png"
    data["events"][0]["image"] = "missing-photo.jpg"
    data["events"][1]["image"] = "missing-ai.webp"
    bundled, stats = bundler.bundle_publication(data, assets)
    assert stats["missing_degraded"] == 3
    assert stats["inlined"] == 0
    assert bundled["publication_meta"]["cover_image"] == ""
    assert bundled["events"][0]["image"] == ""
    assert bundled["events"][0]["media_status"] == "none"
    assert bundled["events"][1]["image"] == ""
    assert bundled["events"][1]["media_status"] == "ai_visual_pending"
    assert bundled["events"][1]["ai_visual"] is True


def test_empty_and_unlabeled_image_fields_stay_empty(tmp_path):
    assets = tmp_path / "assets"
    assets.mkdir()
    data = _sample_data()
    data["publication_meta"]["cover_image"] = EMPTY_MARK
    data["events"][0]["image"] = ""
    data["events"][1]["image"] = None
    data["events"][2]["image"] = "   "
    bundled, stats = bundler.bundle_publication(data, assets)
    assert stats["inlined"] == 0
    assert stats["missing_degraded"] == 0
    assert stats["intercepted"] == 0
    assert bundled["publication_meta"]["cover_image"] == ""
    assert bundled["events"][0]["image"] == ""
    assert bundled["events"][1]["image"] == ""
    assert bundled["events"][2]["image"] == ""
    assert bundled["events"][0]["media_status"] == "real_photo"


def test_unsupported_extension_cleared_like_missing(tmp_path):
    assets = tmp_path / "assets"
    _write_bytes(assets / "notes.gif", b"GIF89a")
    data = _sample_data()
    data["publication_meta"]["cover_image"] = "notes.gif"
    data["events"][0]["image"] = "notes.gif"
    bundled, stats = bundler.bundle_publication(data, assets)
    assert stats["missing_degraded"] == 2
    assert stats["inlined"] == 0
    assert bundled["publication_meta"]["cover_image"] == ""
    assert bundled["events"][0]["image"] == ""
    assert bundled["events"][0]["media_status"] == "none"


def test_path_traversal_and_absolute_escape_are_intercepted(tmp_path):
    assets = tmp_path / "assets"
    assets.mkdir()
    decoy = _write_bytes(tmp_path / "secret.jpg", MIN_JPEG)
    decoy_b64 = base64.b64encode(MIN_JPEG).decode("ascii")
    data = _sample_data()
    data["publication_meta"]["cover_image"] = "../secret.jpg"
    data["events"][0]["image"] = "..\\secret.jpg"
    data["events"][1]["image"] = str(decoy.resolve())
    data["events"][2] = dict(data["events"][2])
    data["events"][2]["image"] = "photos/../../secret.jpg"
    data["events"][3] = dict(data["events"][3])
    data["events"][3]["image"] = str(tmp_path / "no-such-outside.png")
    bundled, stats = bundler.bundle_publication(data, assets)
    assert stats["intercepted"] == 5
    assert stats["inlined"] == 0
    assert bundled["publication_meta"]["cover_image"] == ""
    assert bundled["events"][0]["image"] == ""
    assert bundled["events"][0]["media_status"] == "none"
    assert bundled["events"][1]["image"] == ""
    assert bundled["events"][1]["media_status"] == "ai_visual_pending"
    assert bundled["events"][2]["image"] == ""
    assert bundled["events"][3]["image"] == ""
    dumped = json.dumps(bundled, ensure_ascii=False)
    assert decoy_b64 not in dumped
    assert MIN_JPEG not in dumped.encode("utf-8")


def test_remote_urls_intercepted_cli_exits_zero(tmp_path):
    assets = tmp_path / "assets"
    assets.mkdir()
    data = _sample_data()
    data["publication_meta"]["cover_image"] = "http://evil.example/cover.jpg"
    data["events"][0]["image"] = "https://cdn.example/a.png"
    data["events"][1]["image"] = "//cdn.example/x.jpg"
    inp = _write_json(tmp_path / "remote.json", data)
    out_json = tmp_path / "bundled.json"
    proc = _run(
        [
            "--input",
            str(inp),
            "--assets-dir",
            str(assets),
            "--out-json",
            str(out_json),
        ]
    )
    assert proc.returncode == 0, proc.stderr
    bundled = _read_json(out_json)
    assert bundled["publication_meta"]["cover_image"] == ""
    assert bundled["events"][0]["image"] == ""
    assert bundled["events"][1]["image"] == ""
    assert bundled["events"][1]["media_status"] == "ai_visual_pending"
    assert "intercepted=3" in proc.stderr


def test_javascript_file_and_invalid_data_uri_intercepted(tmp_path):
    assets = tmp_path / "assets"
    assets.mkdir()
    data = _sample_data()
    data["publication_meta"]["cover_image"] = "javascript:alert(1)"
    data["events"][0]["image"] = "file:///tmp/secret.jpg"
    data["events"][1]["image"] = "data:text/html;base64,PGh0bWw+"
    bundled, stats = bundler.bundle_publication(data, assets)
    assert stats["intercepted"] == 3
    assert bundled["publication_meta"]["cover_image"] == ""
    assert bundled["events"][0]["image"] == ""
    assert bundled["events"][1]["image"] == ""
    assert bundled["events"][1]["media_status"] == "ai_visual_pending"


def test_existing_data_uri_is_preserved(tmp_path):
    assets = tmp_path / "assets"
    assets.mkdir()
    data = _sample_data()
    data["publication_meta"]["cover_image"] = PNG_DATA_URI
    data["events"][0]["image"] = PNG_DATA_URI
    bundled, stats = bundler.bundle_publication(data, assets)
    assert stats["already_data_uri"] == 2
    assert stats["inlined"] == 0
    assert bundled["publication_meta"]["cover_image"] == PNG_DATA_URI
    assert bundled["events"][0]["image"] == PNG_DATA_URI
    assert bundled["events"][0]["media_status"] == "real_photo"


def test_cli_errors_missing_file_invalid_json_and_missing_assets(tmp_path):
    assets = tmp_path / "assets"
    assets.mkdir()
    out_json = tmp_path / "out.json"
    missing = tmp_path / "no-such.json"
    proc = _run(
        [
            "--input",
            str(missing),
            "--assets-dir",
            str(assets),
            "--out-json",
            str(out_json),
        ]
    )
    assert proc.returncode != 0
    assert not out_json.exists()

    bad = tmp_path / "bad.json"
    with bad.open("w", encoding="utf-8") as handle:
        handle.write("{not-json")
    proc = _run(
        [
            "--input",
            str(bad),
            "--assets-dir",
            str(assets),
            "--out-json",
            str(out_json),
        ]
    )
    assert proc.returncode != 0
    assert "invalid JSON" in proc.stderr

    incomplete = tmp_path / "incomplete.json"
    with incomplete.open("w", encoding="utf-8") as handle:
        json.dump({"publication_meta": {}, "sources": []}, handle)
    proc = _run(
        [
            "--input",
            str(incomplete),
            "--assets-dir",
            str(assets),
            "--out-json",
            str(out_json),
        ]
    )
    assert proc.returncode != 0
    assert "missing required key" in proc.stderr

    inp = _write_json(tmp_path / "ok.json", _sample_data())
    proc = _run(
        [
            "--input",
            str(inp),
            "--assets-dir",
            str(tmp_path / "no-assets"),
            "--out-json",
            str(out_json),
        ]
    )
    assert proc.returncode != 0
    assert "assets directory not found" in proc.stderr


def test_illegal_paths_do_not_cause_nonzero_exit(tmp_path):
    assets = tmp_path / "assets"
    assets.mkdir()
    _write_bytes(tmp_path / "secret.jpg", MIN_JPEG)
    data = _sample_data()
    data["publication_meta"]["cover_image"] = "../secret.jpg"
    data["events"][0]["image"] = "https://cdn.example/x.jpg"
    inp = _write_json(tmp_path / "input.json", data)
    out_json = tmp_path / "bundled.json"
    proc = _run(
        [
            "--input",
            str(inp),
            "--assets-dir",
            str(assets),
            "--out-json",
            str(out_json),
        ]
    )
    assert proc.returncode == 0, proc.stderr
    bundled = _read_json(out_json)
    assert bundled["publication_meta"]["cover_image"] == ""
    assert bundled["events"][0]["image"] == ""


def test_skin_without_out_dir_warns_and_still_bundles(tmp_path):
    assets = tmp_path / "assets"
    assets.mkdir()
    inp = _write_json(tmp_path / "input.json", _sample_data())
    out_json = tmp_path / "bundled.json"
    proc = _run(
        [
            "--input",
            str(inp),
            "--assets-dir",
            str(assets),
            "--out-json",
            str(out_json),
            "--skin",
            "dossier",
        ]
    )
    assert proc.returncode == 0, proc.stderr
    assert "warning:" in proc.stderr
    assert "--skin" in proc.stderr
    assert out_json.is_file()


def test_linked_factory_export_all_passes_sealed_gates(tmp_path):
    assets = tmp_path / "assets"
    _write_bytes(assets / "cover.png", MIN_PNG)
    _write_bytes(assets / "photo.jpg", MIN_JPEG)
    data = _sample_data()
    data["publication_meta"]["cover_image"] = "cover.png"
    data["events"][0]["image"] = "photo.jpg"
    inp = _write_json(tmp_path / "bundle.json", data)
    out_json = tmp_path / "bundled.json"
    out_dir = tmp_path / "html-out"
    proc = _run(
        [
            "--input",
            str(inp),
            "--assets-dir",
            str(assets),
            "--out-json",
            str(out_json),
            "--out-dir",
            str(out_dir),
            "--skin",
            "all",
        ]
    )
    assert proc.returncode == 0, proc.stderr
    names = sorted(path.name for path in out_dir.iterdir() if path.is_file())
    assert names == [
        "bundled_concierge.html",
        "bundled_dossier.html",
        "index.html",
    ]
    bundled = _read_json(out_json)
    assert bundled["publication_meta"]["cover_image"].startswith("data:image/png;base64,")
    import aasds_skin_router as router

    for name in ("bundled_dossier.html", "bundled_concierge.html"):
        html_path = out_dir / name
        with html_path.open("r", encoding="utf-8") as handle:
            html_text = handle.read()
        router.audit_html_gates(html_text, bundled)
        payload = _embed_payload(html_text)
        assert payload["publication_meta"]["cover_image"].startswith(
            "data:image/png;base64,"
        )
        assert payload["events"][0]["image"].startswith("data:image/jpeg;base64,")
        visible = _visible_outside_embed(html_text)
        assert EMPTY_MARK not in visible
        lowered = html_text.lower()
        for needle in CDN_NEEDLES:
            assert needle not in lowered
    with (out_dir / "index.html").open("r", encoding="utf-8") as handle:
        index_html = handle.read()
    assert "http://" not in index_html.lower()
    assert "https://" not in index_html.lower()
    assert 'src="http' not in index_html.lower()


def test_linked_factory_export_dossier_only(tmp_path):
    assets = tmp_path / "assets"
    assets.mkdir()
    inp = _write_json(tmp_path / "only.json", _sample_data())
    out_json = tmp_path / "only.json.bundled.json"
    out_dir = tmp_path / "out"
    proc = _run(
        [
            "--input",
            str(inp),
            "--assets-dir",
            str(assets),
            "--out-json",
            str(out_json),
            "--out-dir",
            str(out_dir),
            "--skin",
            "dossier",
        ]
    )
    assert proc.returncode == 0, proc.stderr
    names = sorted(path.name for path in out_dir.iterdir() if path.is_file())
    assert names == ["only.json.bundled_dossier.html"]
    import aasds_skin_router as router

    html_path = next(out_dir.glob("*_dossier.html"))
    with html_path.open("r", encoding="utf-8") as handle:
        html_text = handle.read()
    router.audit_html_gates(html_text, _read_json(out_json))


def test_stdlib_only_and_no_third_party_imports():
    source = Path(bundler.__file__).read_text(encoding="utf-8")
    forbidden = (
        "import pillow",
        "from pillow",
        "import PIL",
        "from PIL",
        "import requests",
        "from requests",
        "import pytest",
        "from pytest",
        "import numpy",
        "from numpy",
    )
    lowered = source
    for needle in forbidden:
        assert needle not in lowered
    # Sibling router is imported only inside export_bundled_html, lazily.
    assert "import aasds_skin_router" in source


@pytest.mark.skipif(not REF_DIR.is_dir(), reason="reference JSON dir not present")
@pytest.mark.parametrize(
    "filename",
    ["publication_data.json", "macao_2026_events.json"],
)
def test_reference_json_smoke(tmp_path, filename):
    src = REF_DIR / filename
    if not src.is_file():
        pytest.skip("reference file not present")
    assets = tmp_path / "assets"
    assets.mkdir()
    out_json = tmp_path / "bundled.json"
    out_dir = tmp_path / "out"
    proc = _run(
        [
            "--input",
            str(src),
            "--assets-dir",
            str(assets),
            "--out-json",
            str(out_json),
            "--out-dir",
            str(out_dir),
            "--skin",
            "all",
        ]
    )
    assert proc.returncode == 0, proc.stderr
    bundled = _read_json(out_json)
    assert "publication_meta" in bundled
    assert "events" in bundled
    names = sorted(path.name for path in out_dir.iterdir() if path.is_file())
    assert "index.html" in names
    assert any(name.endswith("_dossier.html") for name in names)
    assert any(name.endswith("_concierge.html") for name in names)
    import aasds_skin_router as router

    for html_path in out_dir.glob("*_dossier.html"):
        with html_path.open("r", encoding="utf-8") as handle:
            html_text = handle.read()
        router.audit_html_gates(html_text, bundled)
        visible = _visible_outside_embed(html_text)
        assert EMPTY_MARK not in visible
        _embed_payload(html_text)
