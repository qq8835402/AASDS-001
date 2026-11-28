# -*- coding: utf-8 -*-
"""Unit tests for the AASDS-001 offline release verifier (ASCII only)."""

from __future__ import annotations

import hashlib
import io
import json
import subprocess
import sys
import tempfile
import zipfile
from pathlib import Path

import pytest

SCRIPTS_DIR = Path(__file__).resolve().parents[1] / "scripts"
sys.path.insert(0, str(SCRIPTS_DIR))

import aasds_release_verifier as verifier  # noqa: E402

SCRIPT = SCRIPTS_DIR / "aasds_release_verifier.py"
REPO_ROOT = Path(__file__).resolve().parents[2]
REF_DIR = REPO_ROOT / "giie-task-20261126-c" / "refs"
C7_OUT = REPO_ROOT / "giie-task-20261126-c7" / "out"
MANIFEST_NAME = "MANIFEST.json"
EMPTY_MARK = "\u539f\u6587\u672a\u6807\u6ce8"
NO_CHANGE = "\u65e0\u53d8\u66f4"
UNLABELED = "\u672a\u6807\u6ce8"
ROUTE_MARKER = "R1_WEAPON_UPGRADE"

try:
    import aasds_release_packager as packager  # noqa: E402
except ImportError:  # pragma: no cover - optional after drop-in
    packager = None


def _write_json(path: Path, data, sig=False):
    payload = json.dumps(data, ensure_ascii=False, indent=2)
    encoding = "utf-8-sig" if sig else "utf-8"
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("w", encoding=encoding, newline="\n") as handle:
        handle.write(payload)
        handle.write("\n")
    return path


def _write_bytes(path: Path, payload: bytes):
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("wb") as handle:
        handle.write(payload)
    return path


def _sha256(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def _artifact(rel: str, raw: bytes) -> dict:
    return {"path": rel, "bytes": len(raw), "sha256": _sha256(raw)}


def _publication(suffix="1", events=None, sources=None, meta=None):
    doc = {
        "publication_meta": meta
        or {
            "publication_id": "PUB-%s" % suffix,
            "title": "Sample Dossier %s" % suffix,
            "edition": "Edition %s" % suffix,
        },
        "sources": sources
        if sources is not None
        else [
            {
                "source_id": "SRC-A",
                "name": "Source A",
                "url": "https://example.com/a",
            }
        ],
        "events": events
        if events is not None
        else [
            {
                "event_id": "EVT-01",
                "title": "Spring Fair",
                "district": "District A",
                "source_ref": "SRC-A",
            }
        ],
    }
    return doc


def _manifest(files: dict, skin_mode="all") -> bytes:
    artifacts = [_artifact(name, raw) for name, raw in sorted(files.items())]
    data = {
        "skin_mode": skin_mode,
        "bundled_stats": {"inlined": 0},
        "artifacts": artifacts,
    }
    text = json.dumps(data, ensure_ascii=False, indent=2) + "\n"
    return text.encode("utf-8")


def _build_release_dir(root: Path, files: dict, include_manifest=True, skin_mode="all"):
    root.mkdir(parents=True, exist_ok=True)
    for name, raw in files.items():
        _write_bytes(root / name, raw)
    if include_manifest:
        _write_bytes(root / MANIFEST_NAME, _manifest(files, skin_mode=skin_mode))
    return root


def _build_zip(path: Path, files: dict, prefix="pub_release", extra_members=None, include_manifest=True, skin_mode="all"):
    path.parent.mkdir(parents=True, exist_ok=True)
    payload = dict(files)
    if include_manifest:
        payload[MANIFEST_NAME] = _manifest(files, skin_mode=skin_mode)
    with zipfile.ZipFile(path, "w", compression=zipfile.ZIP_DEFLATED) as archive:
        for name, raw in payload.items():
            arcname = "%s/%s" % (prefix, name) if prefix else name
            archive.writestr(arcname, raw)
        if extra_members:
            for arcname, raw in extra_members:
                archive.writestr(arcname, raw)
    return path


def _simple_files():
    note = b"checklist body\n"
    data = b'{"ok": true}\n'
    return {
        "notes_checklist.md": note,
        "payload.json": data,
    }


def _run(args, cwd=None):
    return subprocess.run(
        [sys.executable, str(SCRIPT), *args],
        capture_output=True,
        text=True,
        check=False,
        cwd=cwd,
    )


def test_directory_verify_success(tmp_path):
    release_dir = _build_release_dir(tmp_path / "pub_release", _simple_files())
    before = {
        path: path.read_bytes()
        for path in release_dir.iterdir()
        if path.is_file()
    }
    result = verifier.verify_release(release_dir)
    assert result["kind"] == "directory"
    assert result["artifact_count"] == 2
    assert "notes_checklist.md" in result["artifacts"]
    assert result["gates_audited"] == []
    assert verifier.main(["verify", "--target", str(release_dir)]) == 0
    after = {
        path: path.read_bytes()
        for path in release_dir.iterdir()
        if path.is_file()
    }
    assert after == before


def test_zip_verify_success_in_memory_and_rejects_traversal(tmp_path, monkeypatch):
    files = _simple_files()
    zip_path = _build_zip(tmp_path / "pub_release.zip", files, prefix="pub_release")

    def _forbid(*_args, **_kwargs):
        raise AssertionError("zip members must not be extracted to disk")

    monkeypatch.setattr(zipfile.ZipFile, "extract", _forbid)
    monkeypatch.setattr(zipfile.ZipFile, "extractall", _forbid)
    monkeypatch.setattr(tempfile, "mkdtemp", _forbid)
    monkeypatch.setattr(tempfile, "mkstemp", _forbid)
    monkeypatch.setattr(tempfile, "TemporaryDirectory", _forbid)
    monkeypatch.setattr(tempfile, "NamedTemporaryFile", _forbid)
    monkeypatch.setattr(tempfile, "TemporaryFile", _forbid)

    result = verifier.verify_release(zip_path)
    assert result["kind"] == "zip"
    assert result["artifact_count"] == 2
    assert result.get("zip_root") == "pub_release"
    assert verifier.main(["verify", "--target", str(zip_path)]) == 0

    extracted = list(tmp_path.rglob("notes_checklist.md"))
    assert extracted == []

    flat_zip = _build_zip(tmp_path / "flat.zip", files, prefix="")
    flat_result = verifier.verify_release(flat_zip)
    assert flat_result["kind"] == "zip"
    assert flat_result.get("zip_root") == ""
    assert flat_result["artifact_count"] == 2

    bad_zip = tmp_path / "traversal.zip"
    with zipfile.ZipFile(bad_zip, "w") as archive:
        archive.writestr("pub_release/MANIFEST.json", _manifest(files))
        for name, raw in files.items():
            archive.writestr("pub_release/%s" % name, raw)
        archive.writestr("../evil.txt", b"tamper\n")
    code = verifier.main(["verify", "--target", str(bad_zip)])
    assert code == 2

    captured = io.StringIO()
    monkeypatch.setattr(sys, "stderr", captured)
    assert verifier.main(["verify", "--target", str(bad_zip)]) == 2
    err = captured.getvalue()
    assert "evil.txt" in err
    assert "traversal" in err.lower() or "unsafe" in err.lower()


def test_fail_closed_on_single_byte_tamper(tmp_path, capsys):
    files = _simple_files()
    release_dir = _build_release_dir(tmp_path / "pub_release", files)
    target = release_dir / "notes_checklist.md"
    raw = bytearray(target.read_bytes())
    raw[0] = raw[0] ^ 0x01
    target.write_bytes(bytes(raw))

    assert verifier.main(["verify", "--target", str(release_dir)]) == 2
    err = capsys.readouterr().err
    assert "notes_checklist.md" in err
    assert "SHA-256" in err

    zip_path = _build_zip(tmp_path / "pub_release.zip", files, prefix="pub_release")
    with zipfile.ZipFile(zip_path, "r") as original:
        contents = {info.filename: original.read(info.filename) for info in original.infolist()}
    tampered = tmp_path / "tampered.zip"
    with zipfile.ZipFile(tampered, "w") as archive:
        for name, payload in contents.items():
            if name.endswith("notes_checklist.md"):
                buf = bytearray(payload)
                buf[0] = buf[0] ^ 0x01
                payload = bytes(buf)
            archive.writestr(name, payload)
    assert verifier.main(["verify", "--target", str(tampered)]) == 2
    err = capsys.readouterr().err
    assert "notes_checklist.md" in err
    assert "SHA-256" in err


def test_fail_closed_on_ghost_file(tmp_path, capsys):
    files = _simple_files()
    release_dir = _build_release_dir(tmp_path / "pub_release", files)
    (release_dir / "notes.txt").write_text("unregistered\n", encoding="utf-8")
    assert verifier.main(["verify", "--target", str(release_dir)]) == 2
    err = capsys.readouterr().err
    assert "notes.txt" in err
    assert "ghost" in err.lower()

    zip_path = _build_zip(
        tmp_path / "ghost.zip",
        files,
        prefix="pub_release",
        extra_members=[("pub_release/notes.txt", b"unregistered\n")],
    )
    assert verifier.main(["verify", "--target", str(zip_path)]) == 2
    err = capsys.readouterr().err
    assert "notes.txt" in err
    assert "ghost" in err.lower()


def test_fail_closed_on_quality_gate_failure(tmp_path, capsys):
    bundled = json.dumps(_publication(), ensure_ascii=False).encode("utf-8")
    dirty_html = (
        b"<!DOCTYPE html><html><head></head><body>"
        b'<script src="https://cdnjs.cloudflare.com/ajax/libs/x.js"></script>'
        b"</body></html>\n"
    )
    files = {
        "sample_bundled.json": bundled,
        "sample_dossier.html": dirty_html,
    }
    release_dir = _build_release_dir(tmp_path / "gated", files)
    assert verifier.main(["verify", "--target", str(release_dir)]) == 2
    err = capsys.readouterr().err
    assert "sample_dossier.html" in err
    assert "Gate 1" in err


def test_diff_report_generation(tmp_path):
    old_doc = _publication(
        suffix="1",
        meta={
            "publication_id": "PUB-1",
            "title": "Winter Lookbook",
            "edition": "Edition 1",
        },
        sources=[
            {"source_id": "SRC-KEEP", "name": "Keep Source", "url": "https://old.example"},
            {"source_id": "SRC-DROP", "name": "Dropped Source"},
            {"source_id": "SRC-EMPTY", "name": EMPTY_MARK},
        ],
        events=[
            {
                "event_id": "EVT-KEEP",
                "title": "Old Fair",
                "district": "District A",
                "highlight": "Plain highlight",
                "admission": EMPTY_MARK,
                "score": 3,
                "source_ref": "SRC-KEEP",
            },
            {
                "event_id": "EVT-DROP",
                "title": "Removed Parade",
                "district": "District B",
                "source_ref": "SRC-DROP",
            },
            {
                "event_id": "EVT-MINOR",
                "title": "Stable Title",
                "district": "North",
                "source_ref": "SRC-KEEP",
            },
        ],
    )
    new_doc = _publication(
        suffix="2",
        meta={
            "publication_id": "PUB-1",
            "title": "Spring Lookbook",
            "edition": "Edition 2",
        },
        sources=[
            {"source_id": "SRC-KEEP", "name": "Keep Source", "url": "https://new.example"},
            {"source_id": "SRC-NEW", "name": "Added Source"},
            {"source_id": "SRC-EMPTY", "name": ""},
        ],
        events=[
            {
                "event_id": "EVT-KEEP",
                "title": "New Fair",
                "district": "District A",
                "highlight": "Notes with %s token" % ROUTE_MARKER,
                "admission": "",
                "score": 5,
                "source_ref": "SRC-KEEP",
            },
            {
                "event_id": "EVT-ADD",
                "title": "Added Market",
                "district": "District C",
                "source_ref": "SRC-NEW",
            },
            {
                "event_id": "EVT-MINOR",
                "title": "Stable Title",
                "district": "South",
                "source_ref": "SRC-KEEP",
            },
        ],
    )
    old_path = _write_json(tmp_path / "old.json", old_doc, sig=True)
    new_path = _write_json(tmp_path / "new.json", new_doc, sig=True)
    out_path = tmp_path / "nested" / "reports" / "diff.md"

    result = verifier.write_diff_report(old_path, new_path, out_path)
    assert out_path.is_file()
    assert result["output_path"] == out_path
    raw = out_path.read_bytes()
    assert raw[:3] != b"\xef\xbb\xbf"

    with out_path.open("r", encoding="utf-8") as handle:
        text = handle.read()
    assert "EVT-ADD" in text
    assert "EVT-DROP" in text
    assert "EVT-KEEP" in text
    assert "SRC-NEW" in text
    assert "SRC-DROP" in text
    assert "SRC-KEEP" in text
    assert "Old Fair" in text
    assert "New Fair" in text
    assert "Added Market" in text
    assert "Removed Parade" in text
    assert "EVT-MINOR" in text
    assert "North" in text and "South" in text
    assert "https://old.example" in text
    assert "https://new.example" in text
    assert ROUTE_MARKER in text
    assert "3" in text and "5" in text
    assert NO_CHANGE in text

    proc = _run(
        [
            "diff",
            "--old",
            str(old_path),
            "--new",
            str(new_path),
            "--output",
            str(tmp_path / "cli-diff.md"),
        ]
    )
    assert proc.returncode == 0, proc.stderr
    cli_raw = (tmp_path / "cli-diff.md").read_bytes()
    assert cli_raw[:3] != b"\xef\xbb\xbf"


def test_diff_invalid_json_does_not_write_report(tmp_path):
    good = _write_json(tmp_path / "good.json", _publication())
    bad = tmp_path / "bad.json"
    bad.write_text("{not json", encoding="utf-8")
    existing = tmp_path / "out" / "keep.md"
    existing.parent.mkdir(parents=True, exist_ok=True)
    existing.write_bytes(b"keep-me")
    code = verifier.main(
        ["diff", "--old", str(good), "--new", str(bad), "--output", str(existing)]
    )
    assert code == 2
    assert existing.read_bytes() == b"keep-me"


def test_encodings_declared_in_verifier_source():
    source = Path(verifier.__file__).read_text(encoding="utf-8")
    assert 'encoding="utf-8-sig"' in source
    assert 'encoding="utf-8"' in source


def test_cli_missing_target_and_unreadable_zip(tmp_path, capsys):
    missing = tmp_path / "no-such-release"
    assert verifier.main(["verify", "--target", str(missing)]) == 2
    err = capsys.readouterr().err
    assert "not found" in err.lower() or "missing" in err.lower()

    fake_zip = tmp_path / "broken.zip"
    fake_zip.write_bytes(b"this is not a zip")
    assert verifier.main(["verify", "--target", str(fake_zip)]) == 2
    err = capsys.readouterr().err
    assert "zip" in err.lower()


def test_listed_artifact_missing_fails(tmp_path, capsys):
    files = _simple_files()
    release_dir = _build_release_dir(tmp_path / "pub_release", files)
    (release_dir / "payload.json").unlink()
    assert verifier.main(["verify", "--target", str(release_dir)]) == 2
    err = capsys.readouterr().err
    assert "payload.json" in err


@pytest.mark.skipif(packager is None, reason="sealed packager is not importable")
def test_packager_release_optional_roundtrip(tmp_path):
    assets = tmp_path / "assets"
    assets.mkdir()
    inp = _write_json(tmp_path / "publication_data.json", _publication(), sig=True)
    release_dir = tmp_path / "nested" / "pub_release"
    packed = packager.pack_release(
        inp, assets, release_dir, skin="all", make_zip=True
    )
    result = verifier.verify_release(release_dir)
    assert result["artifact_count"] >= 4
    assert result["gates_audited"]
    assert all(
        name.endswith("_dossier.html") or name.endswith("_concierge.html")
        for name in result["gates_audited"]
    )
    assert "index.html" not in result["gates_audited"]
    zip_path = packed.get("zip_path")
    assert zip_path is not None and Path(zip_path).is_file()
    zip_result = verifier.verify_release(zip_path)
    assert zip_result["kind"] == "zip"
    assert zip_result["artifact_count"] == result["artifact_count"]
    assert verifier.main(["verify", "--target", str(release_dir)]) == 0
    assert verifier.main(["verify", "--target", str(zip_path)]) == 0


@pytest.mark.skipif(
    not (C7_OUT / "publication_data_release").is_dir(),
    reason="C7 preview release directory is not present",
)
def test_c7_preview_release_optional_smoke():
    release_dir = C7_OUT / "publication_data_release"
    result = verifier.verify_release(release_dir)
    assert result["artifact_count"] >= 1
    assert result["kind"] == "directory"
    zip_path = C7_OUT / "publication_data_release.zip"
    if zip_path.is_file():
        zip_result = verifier.verify_release(zip_path)
        assert zip_result["kind"] == "zip"
        assert zip_result["artifact_count"] == result["artifact_count"]


@pytest.mark.skipif(
    not (REF_DIR / "publication_data.json").is_file(),
    reason="reference publication JSON is not present",
)
def test_reference_json_diff_optional_smoke(tmp_path):
    src = REF_DIR / "publication_data.json"
    data = json.loads(src.read_text(encoding="utf-8-sig"))
    new_data = json.loads(json.dumps(data))
    events = new_data.get("events") or []
    if events and isinstance(events[0], dict):
        events[0]["title"] = (events[0].get("title") or "x") + " (edited)"
    out_path = tmp_path / "ref-diff.md"
    verifier.write_diff_report(src, _write_json(tmp_path / "new.json", new_data), out_path)
    raw = out_path.read_bytes()
    assert raw[:3] != b"\xef\xbb\xbf"
    assert out_path.read_text(encoding="utf-8")


def test_test_file_is_pure_ascii():
    text = Path(__file__).read_text(encoding="utf-8")
    for index, char in enumerate(text):
        assert ord(char) < 128, "non-ASCII at offset %s: %r" % (index, char)
