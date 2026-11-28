# -*- coding: utf-8 -*-
"""Unit tests for the AASDS-001 unified pipeline console (ASCII only)."""

from __future__ import annotations

import json
import subprocess
import sys
from pathlib import Path

import pytest

SCRIPTS_DIR = Path(__file__).resolve().parents[1] / "scripts"
sys.path.insert(0, str(SCRIPTS_DIR))

import aasds_pipeline_cli as pipeline  # noqa: E402
import aasds_release_verifier as verifier  # noqa: E402

SCRIPT = SCRIPTS_DIR / "aasds_pipeline_cli.py"
REF_DIR = Path(__file__).resolve().parents[2] / "giie-task-20261126-c" / "refs"
MANIFEST_NAME = "MANIFEST.json"
UTF8_BOM = b"\xef\xbb\xbf"
EMPTY_MARK = "\u539f\u6587\u672a\u6807\u6ce8"

# Bilingual factory-summary markers (Chinese via escapes only).
SUMMARY_TITLE = "Factory summary / \u51fa\u5382\u6458\u8981"
SUMMARY_ARTIFACTS = "artifacts / \u4ea7\u7269\u6570\u91cf"
SUMMARY_VERIFY = "verify / \u9a8c\u7b7e"
SUMMARY_DIFF = "diff / \u53d8\u66f4\u62a5\u544a"

# 1x1 transparent PNG (67 bytes)
MIN_PNG = (
    b"\x89PNG\r\n\x1a\n"
    b"\x00\x00\x00\rIHDR\x00\x00\x00\x01\x00\x00\x00\x01"
    b"\x08\x06\x00\x00\x00\x1f\x15\xc4\x89"
    b"\x00\x00\x00\nIDATx\x9cc\x00\x01\x00\x00\x05\x00\x01\r\n-\xb4"
    b"\x00\x00\x00\x00IEND\xaeB`\x82"
)


REQUIRED_SCRIPTS = pipeline.REQUIRED_SCRIPTS
REQUIRED_TESTS = pipeline.REQUIRED_TESTS


def _sample_data():
    return {
        "publication_meta": {
            "publication_id": "PUB-1",
            "title": "Sample Dossier",
            "subtitle": "Subtitle text",
            "brand_code": "AASDS-001",
            "edition": "Edition 2",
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
                "event_id": "EVT-04",
                "title": "No ref event",
                "category": EMPTY_MARK,
                "admission": EMPTY_MARK,
                "district": "",
            },
        ],
    }


def _previous_data(current):
    previous = json.loads(json.dumps(current))
    previous["publication_meta"]["edition"] = "Edition 1"
    previous["publication_meta"]["title"] = "Winter Dossier"
    events = previous["events"]
    events[0]["title"] = "Winter Fair"
    events.append(
        {
            "event_id": "EVT-DROP",
            "title": "Removed Parade",
            "district": "District Z",
            "source_ref": "SRC-URL",
        }
    )
    previous["events"] = events
    previous["sources"].append(
        {"source_id": "SRC-DROP", "name": "Dropped Source"}
    )
    return previous


def _write_json(path, data, sig=False):
    payload = json.dumps(data, ensure_ascii=False, indent=2)
    encoding = "utf-8-sig" if sig else "utf-8"
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("w", encoding=encoding, newline="\n") as handle:
        handle.write(payload)
    return path


def _write_bytes(path, payload):
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("wb") as handle:
        handle.write(payload)
    return path


def _write_text(path, text, encoding="utf-8"):
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("w", encoding=encoding, newline="\n") as handle:
        handle.write(text)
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


def _stub_script_source():
    return (
        "def _read():\n"
        '    open("x", "r", encoding="utf-8-sig")\n'
        "def _write():\n"
        '    open("x", "w", encoding="utf-8")\n'
    )


def _stub_test_source(name="sample"):
    return "def test_%s():\n    assert True\n" % name


def _make_stub_repo(root, scripts=None, tests=None):
    scripts_dir = root / "scripts"
    tests_dir = root / "tests"
    scripts_dir.mkdir(parents=True, exist_ok=True)
    tests_dir.mkdir(parents=True, exist_ok=True)
    script_body = _stub_script_source()
    for name in REQUIRED_SCRIPTS if scripts is None else scripts:
        _write_text(scripts_dir / name, script_body)
    for name in REQUIRED_TESTS if tests is None else tests:
        stem = Path(name).stem.replace("test_", "", 1)
        _write_text(tests_dir / name, _stub_test_source(stem))
    return root


def test_publish_zip_and_prev_json_writes_diff_and_leaves_inputs_unchanged(
    tmp_path, monkeypatch
):
    assets, inp, data = _prepare(tmp_path)
    prev = _write_json(tmp_path / "previous.json", _previous_data(data), sig=True)
    input_before = inp.read_bytes()
    prev_before = prev.read_bytes()
    release_dir = tmp_path / "nested" / "pub_release"

    calls = []
    real_verify = verifier.verify_release

    def wrapped_verify(target):
        calls.append(Path(target))
        return real_verify(target)

    monkeypatch.setattr(
        pipeline.aasds_release_verifier, "verify_release", wrapped_verify
    )

    code = pipeline.main(
        [
            "publish",
            "--input",
            str(inp),
            "--assets-dir",
            str(assets),
            "--release-dir",
            str(release_dir),
            "--zip",
            "--prev-json",
            str(prev),
        ]
    )
    assert code == 0

    assert inp.read_bytes() == input_before
    assert prev.read_bytes() == prev_before

    stem = inp.stem
    manifest_path = release_dir / MANIFEST_NAME
    bundled = release_dir / ("%s_bundled.json" % stem)
    checklist = release_dir / ("%s_checklist.md" % stem)
    dossier = release_dir / ("%s_dossier.html" % stem)
    concierge = release_dir / ("%s_concierge.html" % stem)
    index = release_dir / "index.html"
    diff_path = release_dir / ("%s_diff.md" % stem)
    zip_path = release_dir.parent / (release_dir.name + ".zip")

    assert manifest_path.is_file()
    assert bundled.is_file()
    assert checklist.is_file()
    assert dossier.is_file()
    assert concierge.is_file()
    assert index.is_file()
    assert zip_path.is_file()
    assert diff_path.is_file()
    assert diff_path.read_bytes()[:3] != UTF8_BOM

    diff_text = diff_path.read_text(encoding="utf-8")
    assert "EVT-DROP" in diff_text
    assert "EVT-01" in diff_text
    assert "Winter Fair" in diff_text
    assert "Spring Fair" in diff_text

    assert len(calls) == 2
    assert calls[0] == release_dir
    assert calls[1] == zip_path

    # The sidecar is a post-sign file: zip verify must still pass.
    zip_result = verifier.verify_release(zip_path)
    assert zip_result["kind"] == "zip"
    assert zip_result["artifact_count"] >= 4


def test_publish_summary_on_stdout(tmp_path, capsys):
    assets, inp, data = _prepare(tmp_path)
    prev = _write_json(tmp_path / "previous.json", _previous_data(data), sig=True)
    release_dir = tmp_path / "pub_release"
    code = pipeline.main(
        [
            "publish",
            "--input",
            str(inp),
            "--assets-dir",
            str(assets),
            "--release-dir",
            str(release_dir),
            "--zip",
            "--prev-json",
            str(prev),
        ]
    )
    out = capsys.readouterr().out
    assert code == 0
    assert SUMMARY_TITLE in out
    assert SUMMARY_ARTIFACTS in out
    assert SUMMARY_VERIFY in out
    assert "directory OK" in out
    assert "zip OK" in out
    zip_path = release_dir.parent / (release_dir.name + ".zip")
    diff_path = release_dir / ("%s_diff.md" % inp.stem)
    assert str(zip_path) in out
    assert SUMMARY_DIFF in out
    assert str(diff_path) in out


def test_fail_closed_on_pack_quality_gate_error(tmp_path, monkeypatch, capsys):
    assets, inp, data = _prepare(tmp_path)
    prev = _write_json(tmp_path / "previous.json", _previous_data(data), sig=True)
    release_dir = tmp_path / "pub_release"

    def boom(*_args, **_kwargs):
        raise pipeline.aasds_skin_router.HtmlQualityGateError(
            "gate failed: forced factory gate error"
        )

    monkeypatch.setattr(pipeline.aasds_release_packager, "pack_release", boom)
    verify_calls = []
    monkeypatch.setattr(
        pipeline.aasds_release_verifier,
        "verify_release",
        lambda target: verify_calls.append(target),
    )
    diff_calls = []
    monkeypatch.setattr(
        pipeline.aasds_release_verifier,
        "write_diff_report",
        lambda *a, **k: diff_calls.append((a, k)),
    )

    code = pipeline.main(
        [
            "publish",
            "--input",
            str(inp),
            "--assets-dir",
            str(assets),
            "--release-dir",
            str(release_dir),
            "--zip",
            "--prev-json",
            str(prev),
        ]
    )
    captured = capsys.readouterr()
    assert code == 2
    assert not verify_calls
    assert not diff_calls
    assert not list(release_dir.glob("*_diff.md"))
    assert "publish failed" in captured.err
    assert "forced factory gate error" in captured.err
    assert SUMMARY_TITLE not in captured.out


def test_fail_closed_on_verify_error_skips_diff(tmp_path, monkeypatch, capsys):
    assets, inp, data = _prepare(tmp_path)
    prev = _write_json(tmp_path / "previous.json", _previous_data(data), sig=True)
    release_dir = tmp_path / "pub_release"

    def boom(target):
        raise pipeline.aasds_release_verifier.ReleaseVerifyError(
            "tampered artifact: forced verify failure for %s" % target
        )

    monkeypatch.setattr(pipeline.aasds_release_verifier, "verify_release", boom)
    diff_calls = []
    monkeypatch.setattr(
        pipeline.aasds_release_verifier,
        "write_diff_report",
        lambda *a, **k: diff_calls.append((a, k)),
    )

    code = pipeline.main(
        [
            "publish",
            "--input",
            str(inp),
            "--assets-dir",
            str(assets),
            "--release-dir",
            str(release_dir),
            "--zip",
            "--prev-json",
            str(prev),
        ]
    )
    captured = capsys.readouterr()
    assert code == 2
    assert not diff_calls
    assert not list(release_dir.glob("*_diff.md"))
    assert "publish failed" in captured.err
    assert "forced verify failure" in captured.err
    assert SUMMARY_TITLE not in captured.out
    # Packed output is left in place for diagnosis.
    assert (release_dir / MANIFEST_NAME).is_file()


def test_doctor_pass_on_stub_tree(tmp_path, capsys):
    root = _make_stub_repo(tmp_path / "repo")
    code = pipeline.main(["doctor", "--root", str(root)])
    captured = capsys.readouterr()
    assert code == 0
    assert "doctor ok" in captured.out
    assert "8 scripts" in captured.out
    assert "8 test files" in captured.out
    assert captured.err == ""
    result = pipeline.run_doctor(root)
    assert result["ok"] is True
    assert result["scripts_checked"] == 8
    assert result["tests_checked"] == 8


def test_doctor_rejects_non_ascii_test_file(tmp_path, capsys):
    root = _make_stub_repo(tmp_path / "repo")
    dirty = root / "tests" / "test_aasds_pipeline_cli.py"
    dirty.write_bytes(b"def test_dirty():\n    value = '\xe4\xb8\xad'\n")
    code = pipeline.main(["doctor", "--root", str(root)])
    captured = capsys.readouterr()
    assert code == 2
    assert "doctor failed" in captured.err
    assert "test_aasds_pipeline_cli.py" in captured.err
    assert "non-ASCII" in captured.err
    assert "doctor ok" not in captured.out


def test_doctor_rejects_extra_glob_non_ascii(tmp_path, capsys):
    root = _make_stub_repo(tmp_path / "repo")
    extra = root / "tests" / "test_aasds_bonus.py"
    extra.write_bytes(b"# bonus \xe2\x9c\x93\nassert True\n")
    code = pipeline.main(["doctor", "--root", str(root)])
    captured = capsys.readouterr()
    assert code == 2
    assert "test_aasds_bonus.py" in captured.err
    assert "non-ASCII" in captured.err


def test_doctor_rejects_missing_script_and_encoding_literal(tmp_path, capsys):
    root = _make_stub_repo(tmp_path / "repo")
    missing = root / "scripts" / "aasds_skin_router.py"
    missing.unlink()
    weak = root / "scripts" / "aasds_pipeline_cli.py"
    _write_text(weak, 'open("x", "r", encoding="utf-8-sig")\n')
    code = pipeline.main(["doctor", "--root", str(root)])
    captured = capsys.readouterr()
    assert code == 2
    assert "aasds_skin_router.py" in captured.err
    assert "missing" in captured.err
    assert "aasds_pipeline_cli.py" in captured.err
    assert "utf-8" in captured.err


def test_doctor_rejects_utf8_bom_on_test_file(tmp_path, capsys):
    root = _make_stub_repo(tmp_path / "repo")
    bombed = root / "tests" / "test_aasds_media_bundler.py"
    bombed.write_bytes(UTF8_BOM + b"def test_ok():\n    assert True\n")
    code = pipeline.main(["doctor", "--root", str(root)])
    captured = capsys.readouterr()
    assert code == 2
    assert "test_aasds_media_bundler.py" in captured.err
    assert "BOM" in captured.err


def test_encodings_declared_in_pipeline_cli_source():
    source = Path(pipeline.__file__).read_text(encoding="utf-8")
    assert 'encoding="utf-8-sig"' in source
    assert 'encoding="utf-8"' in source
    raw = Path(pipeline.__file__).read_bytes()
    assert raw[:3] != UTF8_BOM


def test_default_skin_is_all_and_cli_subprocess_roundtrip(tmp_path):
    parser = pipeline.build_parser()
    args = parser.parse_args(
        [
            "publish",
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
    assert args.prev_json is None

    assets, inp, data = _prepare(tmp_path)
    prev = _write_json(tmp_path / "previous.json", _previous_data(data), sig=True)
    release_dir = tmp_path / "cli_release"
    proc = _run(
        [
            "publish",
            "--input",
            str(inp),
            "--assets-dir",
            str(assets),
            "--release-dir",
            str(release_dir),
            "--zip",
            "--prev-json",
            str(prev),
        ]
    )
    assert proc.returncode == 0, proc.stderr
    assert SUMMARY_TITLE in proc.stdout
    assert "directory OK" in proc.stdout
    assert "zip OK" in proc.stdout
    assert (release_dir / MANIFEST_NAME).is_file()
    assert (release_dir / ("%s_diff.md" % inp.stem)).is_file()
    zip_path = release_dir.parent / (release_dir.name + ".zip")
    assert zip_path.is_file()
    raw_diff = (release_dir / ("%s_diff.md" % inp.stem)).read_bytes()
    assert raw_diff[:3] != UTF8_BOM


@pytest.mark.skipif(
    not (REF_DIR / "publication_data.json").is_file(),
    reason="reference publication JSON is not present",
)
def test_reference_json_publish_optional_smoke(tmp_path, capsys):
    src = REF_DIR / "publication_data.json"
    assets = tmp_path / "assets"
    assets.mkdir()
    release_dir = tmp_path / "ref_release"
    code = pipeline.main(
        [
            "publish",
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
    out = capsys.readouterr().out
    assert code == 0, "optional reference publish failed"
    assert SUMMARY_TITLE in out
    assert (release_dir / MANIFEST_NAME).is_file()
    assert (release_dir / MANIFEST_NAME).read_bytes()[:3] != UTF8_BOM
    assert (release_dir / ("%s_bundled.json" % src.stem)).is_file()
    assert not (release_dir / ("%s_diff.md" % src.stem)).exists()


def test_test_file_is_pure_ascii():
    text = Path(__file__).read_text(encoding="utf-8")
    for index, char in enumerate(text):
        assert ord(char) < 128, "non-ASCII at offset %s: %r" % (index, char)
