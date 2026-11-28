# -*- coding: utf-8 -*-
"""Unit tests for the AASDS-001 one-shot release packager (ASCII only)."""

from __future__ import annotations

import hashlib
import json
import re
import subprocess
import sys
import zipfile
from pathlib import Path

import pytest

SCRIPTS_DIR = Path(__file__).resolve().parents[1] / "scripts"
sys.path.insert(0, str(SCRIPTS_DIR))

import aasds_release_packager as packager  # noqa: E402

SCRIPT = SCRIPTS_DIR / "aasds_release_packager.py"
REF_DIR = Path(__file__).resolve().parents[2] / "giie-task-20261126-c" / "refs"
MANIFEST_NAME = "MANIFEST.json"
EMPTY_MARK = "\u539f\u6587\u672a\u6807\u6ce8"

# 1x1 transparent PNG (67 bytes)
MIN_PNG = (
    b"\x89PNG\r\n\x1a\n"
    b"\x00\x00\x00\rIHDR\x00\x00\x00\x01\x00\x00\x00\x01"
    b"\x08\x06\x00\x00\x00\x1f\x15\xc4\x89"
    b"\x00\x00\x00\nIDATx\x9cc\x00\x01\x00\x00\x05\x00\x01\r\n-\xb4"
    b"\x00\x00\x00\x00IEND\xaeB`\x82"
)


def _sample_data():
    return {
        "publication_meta": {
            "publication_id": "PUB-1",
            "title": "Sample Dossier",
            "subtitle": "Subtitle text",
            "brand_code": "AASDS-001",
            "edition": "Edition 1",
            "cover_image": "cover.png",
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
                "image": "photos/event.png",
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
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("w", encoding=encoding, newline="\n") as handle:
        handle.write(payload)
    return path


def _write_bytes(path: Path, payload: bytes):
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("wb") as handle:
        handle.write(payload)
    return path


def _prepare(tmp_path, name="publication_data.json", sig=True):
    assets = tmp_path / "assets"
    _write_bytes(assets / "cover.png", MIN_PNG)
    _write_bytes(assets / "photos" / "event.png", MIN_PNG)
    data = _sample_data()
    inp = _write_json(tmp_path / name, data, sig=sig)
    return assets, inp, data


def _run(args, cwd=None):
    return subprocess.run(
        [sys.executable, str(SCRIPT), *args],
        capture_output=True,
        text=True,
        check=False,
        cwd=cwd,
    )


def _sha256(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def _load_manifest(path: Path) -> dict:
    with path.open("r", encoding="utf-8") as handle:
        return json.load(handle)


def test_full_delivery_pipeline_writes_artifacts_and_leaves_input_unchanged(
    tmp_path,
):
    assets, inp, data = _prepare(tmp_path)
    before = inp.read_bytes()
    release_dir = tmp_path / "nested" / "pub_release"
    result = packager.pack_release(
        inp, assets, release_dir, skin="all", make_zip=False
    )

    assert inp.read_bytes() == before
    stem = inp.stem
    bundled = release_dir / ("%s_bundled.json" % stem)
    checklist = release_dir / ("%s_checklist.md" % stem)
    dossier = release_dir / ("%s_dossier.html" % stem)
    concierge = release_dir / ("%s_concierge.html" % stem)
    index = release_dir / "index.html"
    manifest_path = release_dir / MANIFEST_NAME

    assert bundled.is_file()
    assert checklist.is_file()
    assert dossier.is_file()
    assert concierge.is_file()
    assert index.is_file()
    assert manifest_path.is_file()
    assert result["bundled_json"] == bundled
    assert result["skin_mode"] == "all"

    with bundled.open("r", encoding="utf-8") as handle:
        bundled_data = json.load(handle)
    cover = bundled_data["publication_meta"]["cover_image"]
    photo = bundled_data["events"][0]["image"]
    assert cover.startswith("data:image/png;base64,")
    assert photo.startswith("data:image/png;base64,")
    assert bundled_data["publication_meta"]["publication_id"] == "PUB-1"
    assert result["bundled_stats"]["inlined"] >= 1

    index_text = index.read_text(encoding="utf-8")
    assert "%s_dossier.html" % stem in index_text
    assert "%s_concierge.html" % stem in index_text
    assert "%s_bundled_dossier.html" % stem not in index_text
    assert "%s_bundled_concierge.html" % stem not in index_text
    assert not (release_dir / ("%s_bundled_dossier.html" % stem)).exists()

    assert not (tmp_path / "nested" / "pub_release.zip").exists()


def test_manifest_sha256_authenticity_and_stats(tmp_path):
    assets, inp, _data = _prepare(tmp_path)
    release_dir = tmp_path / "pub_release"
    packager.pack_release(inp, assets, release_dir, skin="all")

    manifest_path = release_dir / MANIFEST_NAME
    raw = manifest_path.read_bytes()
    assert raw[:3] != b"\xef\xbb\xbf"
    manifest = _load_manifest(manifest_path)

    assert manifest["skin_mode"] == "all"
    stats = manifest["bundled_stats"]
    assert isinstance(stats, dict)
    for key in ("inlined", "missing_degraded", "intercepted", "already_data_uri"):
        assert key in stats
    assert stats["inlined"] >= 1

    artifacts = manifest["artifacts"]
    assert isinstance(artifacts, list)
    assert artifacts == sorted(artifacts, key=lambda item: item["path"])
    names = [item["path"] for item in artifacts]
    assert MANIFEST_NAME not in names
    assert all("/" not in name or not Path(name).is_absolute() for name in names)

    stem = inp.stem
    for expected in (
        "%s_bundled.json" % stem,
        "%s_checklist.md" % stem,
        "%s_dossier.html" % stem,
        "%s_concierge.html" % stem,
        "index.html",
    ):
        assert expected in names, "missing artifact: %s" % expected

    for item in artifacts:
        path = release_dir / item["path"]
        assert path.is_file(), item["path"]
        raw_file = path.read_bytes()
        assert item["bytes"] == len(raw_file)
        assert item["sha256"] == hashlib.sha256(raw_file).hexdigest()
        assert item["sha256"] == item["sha256"].lower()
        assert re.fullmatch(r"[0-9a-f]{64}", item["sha256"])


def test_zip_archive_integrity(tmp_path):
    assets, inp, _data = _prepare(tmp_path)
    release_dir = tmp_path / "pub_release"
    proc = _run(
        [
            "--input",
            str(inp),
            "--assets-dir",
            str(assets),
            "--release-dir",
            str(release_dir),
            "--zip",
        ]
    )
    assert proc.returncode == 0, proc.stderr

    zip_path = tmp_path / "pub_release.zip"
    assert zip_path.is_file()
    assert zip_path.parent == release_dir.parent
    assert not (release_dir / zip_path.name).exists()

    manifest = _load_manifest(release_dir / MANIFEST_NAME)
    folder = release_dir.name
    expected = {"%s/%s" % (folder, MANIFEST_NAME)}
    for item in manifest["artifacts"]:
        expected.add("%s/%s" % (folder, item["path"]))

    with zipfile.ZipFile(zip_path, "r") as archive:
        names = archive.namelist()
        file_members = [name for name in names if not name.endswith("/")]
        for name in names:
            assert not name.startswith("/"), name
            assert not name.startswith("\\"), name
            assert not re.match(r"^[A-Za-z]:[/\\]", name), name
            assert ":" not in Path(name).parts[0], name
            assert not Path(name).is_absolute()
        assert set(file_members) == expected

        manifest_member = "%s/%s" % (folder, MANIFEST_NAME)
        assert archive.read(manifest_member) == (
            release_dir / MANIFEST_NAME
        ).read_bytes()

        for item in manifest["artifacts"]:
            member = "%s/%s" % (folder, item["path"])
            raw = archive.read(member)
            disk = (release_dir / item["path"]).read_bytes()
            assert raw == disk
            assert len(raw) == item["bytes"]
            assert hashlib.sha256(raw).hexdigest() == item["sha256"]


def test_fail_closed_on_quality_gate_failure(tmp_path, monkeypatch):
    assets, inp, _data = _prepare(tmp_path)
    release_dir = tmp_path / "pub_release"
    zip_path = tmp_path / "pub_release.zip"
    stem = inp.stem
    checklist = release_dir / ("%s_checklist.md" % stem)
    manifest_path = release_dir / MANIFEST_NAME

    def _fail(input_path, out_dir, skin="all", html_transform=None):
        raise packager.aasds_skin_router.HtmlQualityGateError(
            "Gate 1 (zero CDN / no external fetch): forbidden @import found"
        )

    monkeypatch.setattr(
        packager.aasds_skin_router, "render_and_export", _fail
    )

    with pytest.raises(packager.aasds_skin_router.HtmlQualityGateError):
        packager.pack_release(
            inp, assets, release_dir, skin="all", make_zip=True
        )

    bundled = release_dir / ("%s_bundled.json" % stem)
    assert bundled.is_file()
    assert not manifest_path.exists()
    assert not checklist.exists()
    assert not zip_path.exists()
    assert list(release_dir.glob("*.html")) == []

    code = packager.main(
        [
            "--input",
            str(inp),
            "--assets-dir",
            str(assets),
            "--release-dir",
            str(release_dir),
            "--zip",
        ]
    )
    assert code != 0
    assert bundled.is_file()
    assert not manifest_path.exists()
    assert not checklist.exists()
    assert not zip_path.exists()
    assert list(release_dir.glob("*.html")) == []


def test_encodings_declared_and_text_artifacts_have_no_bom(tmp_path):
    source = Path(packager.__file__).read_text(encoding="utf-8")
    assert 'encoding="utf-8-sig"' in source
    assert 'encoding="utf-8"' in source

    assets, inp, _data = _prepare(tmp_path, sig=True)
    release_dir = tmp_path / "pub_release"
    packager.pack_release(inp, assets, release_dir, skin="all")

    manifest_raw = (release_dir / MANIFEST_NAME).read_bytes()
    checklist_raw = (
        release_dir / ("%s_checklist.md" % inp.stem)
    ).read_bytes()
    bundled_raw = (release_dir / ("%s_bundled.json" % inp.stem)).read_bytes()
    assert manifest_raw[:3] != b"\xef\xbb\xbf"
    assert checklist_raw[:3] != b"\xef\xbb\xbf"
    assert bundled_raw[:3] != b"\xef\xbb\xbf"
    assert len(checklist_raw) > 0
    with (release_dir / MANIFEST_NAME).open("r", encoding="utf-8") as handle:
        manifest = json.load(handle)
    assert manifest["skin_mode"] == "all"


def test_cli_missing_input_and_invalid_json(tmp_path):
    assets = tmp_path / "assets"
    assets.mkdir()
    release_dir = tmp_path / "pub_release"
    missing = tmp_path / "no-such.json"
    proc = _run(
        [
            "--input",
            str(missing),
            "--assets-dir",
            str(assets),
            "--release-dir",
            str(release_dir),
        ]
    )
    assert proc.returncode != 0
    assert not (release_dir / MANIFEST_NAME).exists()

    bad = tmp_path / "bad.json"
    bad.write_text("{not json", encoding="utf-8")
    proc = _run(
        [
            "--input",
            str(bad),
            "--assets-dir",
            str(assets),
            "--release-dir",
            str(release_dir),
        ]
    )
    assert proc.returncode != 0
    assert "invalid JSON" in (proc.stderr or "")
    assert not (release_dir / MANIFEST_NAME).exists()
    assert not (tmp_path / "pub_release.zip").exists()


def test_default_skin_is_all_and_dossier_omits_index(tmp_path):
    parser = packager.build_parser()
    args = parser.parse_args(
        [
            "--input",
            "a.json",
            "--assets-dir",
            "media",
            "--release-dir",
            "out",
        ]
    )
    assert args.skin == "all"
    assert args.make_zip is False

    assets, inp, _data = _prepare(tmp_path)
    release_dir = tmp_path / "dossier_only"
    result = packager.pack_release(
        inp, assets, release_dir, skin="dossier", make_zip=False
    )
    assert result["skin_mode"] == "dossier"
    stem = inp.stem
    assert (release_dir / ("%s_dossier.html" % stem)).is_file()
    assert not (release_dir / ("%s_concierge.html" % stem)).exists()
    assert not (release_dir / "index.html").exists()
    manifest = _load_manifest(release_dir / MANIFEST_NAME)
    assert manifest["skin_mode"] == "dossier"
    names = [item["path"] for item in manifest["artifacts"]]
    assert "index.html" not in names
    assert "%s_dossier.html" % stem in names
    assert "%s_concierge.html" % stem not in names


@pytest.mark.skipif(not REF_DIR.is_dir(), reason="reference JSON dir not present")
@pytest.mark.parametrize(
    "name",
    ("publication_data.json", "macao_2026_events.json"),
)
def test_reference_json_smoke_optional(tmp_path, name):
    src = REF_DIR / name
    if not src.is_file():
        pytest.skip("reference JSON not present: %s" % name)
    assets = tmp_path / "assets"
    assets.mkdir()
    release_dir = tmp_path / (Path(name).stem + "_release")
    proc = _run(
        [
            "--input",
            str(src),
            "--assets-dir",
            str(assets),
            "--release-dir",
            str(release_dir),
            "--skin",
            "all",
        ]
    )
    assert proc.returncode == 0, proc.stderr
    manifest_path = release_dir / MANIFEST_NAME
    assert manifest_path.is_file()
    raw = manifest_path.read_bytes()
    assert raw[:3] != b"\xef\xbb\xbf"
    manifest = _load_manifest(manifest_path)
    assert manifest["skin_mode"] == "all"
    names = [item["path"] for item in manifest["artifacts"]]
    assert "index.html" in names
    assert ("%s_checklist.md" % Path(name).stem) in names
    assert ("%s_bundled.json" % Path(name).stem) in names


def test_test_file_is_pure_ascii():
    text = Path(__file__).read_text(encoding="utf-8")
    for index, char in enumerate(text):
        assert ord(char) < 128, "non-ASCII at offset %s: %r" % (index, char)
