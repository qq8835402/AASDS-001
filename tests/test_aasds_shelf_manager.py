# -*- coding: utf-8 -*-
"""Unit tests for the AASDS-001 shelf manager (ASCII only)."""

from __future__ import annotations

import json
import shutil
import subprocess
import sys
from pathlib import Path

import pytest

SCRIPTS_DIR = Path(__file__).resolve().parents[1] / "scripts"
REPO_ROOT = Path(__file__).resolve().parents[1]
PARENT_DIR = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(SCRIPTS_DIR))

import aasds_shelf_manager as manager  # noqa: E402

SCRIPT = SCRIPTS_DIR / "aasds_shelf_manager.py"
UTF8_BOM = b"\xef\xbb\xbf"
EMPTY_MARK = "\u539f\u6587\u672a\u6807\u6ce8"
MANIFEST_NAME = "MANIFEST.json"
CATALOG_NAME = "catalog.html"

# Bilingual shelf-summary markers (Chinese via escapes only).
SUMMARY_TITLE = "Shelf summary / \u5165\u67b6\u6458\u8981"
SUMMARY_RELEASE = "release / \u53d1\u5e03\u5b50\u76ee\u5f55"
SUMMARY_CATALOG = "catalog / \u603b\u4e66\u67b6"
SUMMARY_DIFF = "diff / \u53d8\u66f4\u62a5\u544a"

# Optional box-only preview inputs (copied, never modified).
C9_OUT = PARENT_DIR / "giie-task-20261126-c9" / "out"
C9_PREVIEW_JSON = C9_OUT / "preview_input.json"
C9_PREVIEW_PREV = C9_OUT / "preview_prev.json"
C9_PREVIEW_ASSETS = C9_OUT / "preview_assets"
C7_MACAO_BUNDLED = (
    PARENT_DIR
    / "giie-task-20261126-c7"
    / "out"
    / "macao_2026_events_release"
    / "macao_2026_events_bundled.json"
)

# 1x1 transparent PNG (67 bytes)
MIN_PNG = (
    b"\x89PNG\r\n\x1a\n"
    b"\x00\x00\x00\rIHDR\x00\x00\x00\x01\x00\x00\x00\x01"
    b"\x08\x06\x00\x00\x00\x1f\x15\xc4\x89"
    b"\x00\x00\x00\nIDATx\x9cc\x00\x01\x00\x00\x05\x00\x01\r\n-\xb4"
    b"\x00\x00\x00\x00IEND\xaeB`\x82"
)

SCRIPT_TASKS = {
    "intelligence_dossier_skin.py": "giie-task-20261126-c2",
    "resort_concierge_skin.py": "giie-task-20261126-c3",
    "aasds_skin_router.py": "giie-task-20261126-c4",
    "aasds_media_bundler.py": "giie-task-20261126-c5",
    "aasds_preflight_checklist.py": "giie-task-20261126-c6",
    "aasds_release_packager.py": "giie-task-20261126-c7",
    "aasds_release_verifier.py": "giie-task-20261126-c8",
    "aasds_pipeline_cli.py": "giie-task-20261126-c9",
    "aasds_catalog_builder.py": "giie-task-20261126-c10",
    "aasds_shelf_manager.py": "giie-task-20261126-c11",
}

TEST_TASKS = {
    "test_intelligence_dossier_skin.py": "giie-task-20261126-c2",
    "test_resort_concierge_skin.py": "giie-task-20261126-c3",
    "test_aasds_skin_router.py": "giie-task-20261126-c4",
    "test_aasds_media_bundler.py": "giie-task-20261126-c5",
    "test_aasds_preflight_checklist.py": "giie-task-20261126-c6",
    "test_aasds_release_packager.py": "giie-task-20261126-c7",
    "test_aasds_release_verifier.py": "giie-task-20261126-c8",
    "test_aasds_pipeline_cli.py": "giie-task-20261126-c9",
    "test_aasds_catalog_builder.py": "giie-task-20261126-c10",
    "test_aasds_shelf_manager.py": "giie-task-20261126-c11",
}


def _sample_data(publication_id="PUB-1", title="Sample Dossier", edition="Edition 2"):
    return {
        "publication_meta": {
            "publication_id": publication_id,
            "title": title,
            "subtitle": "Subtitle text",
            "brand_code": "AASDS-001",
            "edition": edition,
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


def _prepare(
    tmp_path,
    name="publication_data.json",
    sig=True,
    publication_id="PUB-1",
    title="Sample Dossier",
    edition="Edition 2",
    assets=None,
):
    if assets is None:
        assets = tmp_path / "assets"
        _write_bytes(assets / "cover.png", MIN_PNG)
        _write_bytes(assets / "photos" / "event.png", MIN_PNG)
    data = _sample_data(publication_id, title, edition)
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
    names = manager.REQUIRED_SCRIPTS if scripts is None else scripts
    for name in names:
        _write_text(scripts_dir / name, script_body)
    test_names = manager.REQUIRED_TESTS if tests is None else tests
    for name in test_names:
        stem = Path(name).stem.replace("test_", "", 1)
        _write_text(tests_dir / name, _stub_test_source(stem))
    return root


def _first_existing(paths):
    for path in paths:
        if path.is_file():
            return path
    return None


def _source_script(name):
    candidates = [REPO_ROOT / "scripts" / name]
    task = SCRIPT_TASKS.get(name)
    if task:
        candidates.append(PARENT_DIR / task / "scripts" / name)
    return _first_existing(candidates)


def _source_test(name):
    candidates = [REPO_ROOT / "tests" / name]
    task = TEST_TASKS.get(name)
    if task:
        candidates.append(PARENT_DIR / task / "tests" / name)
    return _first_existing(candidates)


def _link_or_copy(src, dest):
    dest.parent.mkdir(parents=True, exist_ok=True)
    if dest.exists() or dest.is_symlink():
        dest.unlink()
    try:
        dest.symlink_to(src.resolve())
    except OSError:
        shutil.copy2(src, dest)


def _assemble_full_tree(dest):
    missing = []
    for name in manager.REQUIRED_SCRIPTS:
        src = _source_script(name)
        if src is None:
            missing.append("scripts/" + name)
        else:
            _link_or_copy(src, dest / "scripts" / name)
    for name in manager.REQUIRED_TESTS:
        src = _source_test(name)
        if src is None:
            missing.append("tests/" + name)
        else:
            _link_or_copy(src, dest / "tests" / name)
    if missing:
        pytest.skip(
            "cannot assemble 10-module tree, missing: %s" % ", ".join(missing)
        )
    return dest


def test_multi_edition_consecutive_release_refreshes_catalog(tmp_path, capsys):
    assets, first_inp, _first = _prepare(
        tmp_path,
        name="zeta_source.json",
        publication_id="PUB-ZETA",
        title="Zeta Shelf Title",
        edition="Edition Z",
    )
    _assets, second_inp, _second = _prepare(
        tmp_path,
        name="alpha_source.json",
        publication_id="PUB-ALPHA",
        title="Alpha Shelf Title",
        edition="Edition A",
        assets=assets,
    )
    releases_root = tmp_path / "shelf"

    code1 = manager.main(
        [
            "release",
            "--input",
            str(first_inp),
            "--assets-dir",
            str(assets),
            "--releases-root",
            str(releases_root),
            "--release-name",
            "zeta_pack",
        ]
    )
    out1 = capsys.readouterr()
    assert code1 == 0, out1.err
    catalog = releases_root / CATALOG_NAME
    assert catalog.is_file()
    html1 = catalog.read_text(encoding="utf-8")
    assert "PUB-ZETA" in html1
    assert "Zeta Shelf Title" in html1
    assert "PUB-ALPHA" not in html1
    first_bytes = catalog.read_bytes()
    assert first_bytes[:3] != UTF8_BOM

    code2 = manager.main(
        [
            "release",
            "--input",
            str(second_inp),
            "--assets-dir",
            str(assets),
            "--releases-root",
            str(releases_root),
            "--release-name",
            "alpha_pack",
        ]
    )
    out2 = capsys.readouterr()
    assert code2 == 0, out2.err
    assert SUMMARY_TITLE in out2.out
    assert SUMMARY_CATALOG in out2.out
    assert str(catalog) in out2.out
    html = catalog.read_text(encoding="utf-8")
    assert "PUB-ZETA" in html
    assert "PUB-ALPHA" in html
    assert "Zeta Shelf Title" in html
    assert "Alpha Shelf Title" in html
    # C10 orders cards by lexicographic release directory name.
    assert html.index("PUB-ALPHA") < html.index("PUB-ZETA")
    assert (releases_root / "zeta_pack" / MANIFEST_NAME).is_file()
    assert (releases_root / "alpha_pack" / MANIFEST_NAME).is_file()
    assert catalog.read_bytes() != first_bytes


def test_fail_closed_on_quality_gate_keeps_existing_catalog(
    tmp_path, monkeypatch, capsys
):
    assets, inp, _data = _prepare(tmp_path)
    releases_root = tmp_path / "shelf"
    releases_root.mkdir()
    catalog = releases_root / CATALOG_NAME
    original = b"<html>OLD_CATALOG_MARKER</html>\n"
    catalog.write_bytes(original)

    def boom(*_args, **_kwargs):
        raise manager.aasds_skin_router.HtmlQualityGateError(
            "gate failed: forced factory gate error"
        )

    monkeypatch.setattr(manager.aasds_pipeline_cli, "publish_release", boom)
    catalog_calls = []
    monkeypatch.setattr(
        manager.aasds_catalog_builder,
        "write_catalog",
        lambda *a, **k: catalog_calls.append((a, k)),
    )

    code = manager.main(
        [
            "release",
            "--input",
            str(inp),
            "--assets-dir",
            str(assets),
            "--releases-root",
            str(releases_root),
        ]
    )
    captured = capsys.readouterr()
    assert code == 2
    assert not catalog_calls
    assert catalog.read_bytes() == original
    assert "release failed" in captured.err
    assert "forced factory gate error" in captured.err
    assert SUMMARY_TITLE not in captured.out
    default_dir = releases_root / (inp.stem + "_release")
    assert not (default_dir / MANIFEST_NAME).exists()


def test_fail_closed_missing_input_does_not_write_catalog(tmp_path, capsys):
    assets, _inp, _data = _prepare(tmp_path)
    releases_root = tmp_path / "shelf"
    releases_root.mkdir()
    catalog = releases_root / CATALOG_NAME
    original = b"<html>OLD_CATALOG_MARKER</html>\n"
    catalog.write_bytes(original)
    missing = tmp_path / "does_not_exist.json"

    code = manager.main(
        [
            "release",
            "--input",
            str(missing),
            "--assets-dir",
            str(assets),
            "--releases-root",
            str(releases_root),
        ]
    )
    captured = capsys.readouterr()
    assert code == 2
    assert catalog.read_bytes() == original
    assert "release failed" in captured.err
    assert SUMMARY_TITLE not in captured.out


def test_catalog_failure_after_publish_leaves_artifacts(
    tmp_path, monkeypatch, capsys
):
    assets, inp, _data = _prepare(tmp_path)
    releases_root = tmp_path / "shelf"
    releases_root.mkdir()
    catalog = releases_root / CATALOG_NAME
    original = b"<html>OLD_CATALOG_MARKER</html>\n"
    catalog.write_bytes(original)

    def boom(*_args, **_kwargs):
        raise manager.aasds_catalog_builder.CatalogError(
            "forced catalog failure"
        )

    monkeypatch.setattr(manager.aasds_catalog_builder, "write_catalog", boom)

    code = manager.main(
        [
            "release",
            "--input",
            str(inp),
            "--assets-dir",
            str(assets),
            "--releases-root",
            str(releases_root),
        ]
    )
    captured = capsys.readouterr()
    assert code == 2
    release_dir = releases_root / (inp.stem + "_release")
    assert (release_dir / MANIFEST_NAME).is_file()
    assert catalog.read_bytes() == original
    assert "release failed" in captured.err
    assert "catalog refresh failed" in captured.err
    assert "forced catalog failure" in captured.err
    assert SUMMARY_TITLE not in captured.out


def test_audit_tree_success_on_complete_ten_module_tree(tmp_path, capsys):
    root = _assemble_full_tree(tmp_path / "repo")
    code = manager.main(["audit-tree", "--root", str(root)])
    captured = capsys.readouterr()
    assert code == 0, captured.err
    assert "audit-tree ok" in captured.out
    assert "10 scripts" in captured.out
    assert captured.err == ""
    result = manager.run_audit_tree(root)
    assert result["ok"] is True
    assert result["scripts_checked"] == 10
    assert result["tests_checked"] >= 10


def test_audit_tree_rejects_missing_script(tmp_path, capsys):
    root = _make_stub_repo(tmp_path / "repo")
    missing = root / "scripts" / "aasds_catalog_builder.py"
    missing.unlink()
    code = manager.main(["audit-tree", "--root", str(root)])
    captured = capsys.readouterr()
    assert code == 2
    assert "audit-tree failed" in captured.err
    assert "aasds_catalog_builder.py" in captured.err
    assert "missing" in captured.err
    assert "audit-tree ok" not in captured.out


def test_audit_tree_rejects_missing_encoding_literal(tmp_path, capsys):
    root = _make_stub_repo(tmp_path / "repo")
    weak = root / "scripts" / "aasds_shelf_manager.py"
    _write_text(weak, 'open("x", "r", encoding="utf-8-sig")\n')
    code = manager.main(["audit-tree", "--root", str(root)])
    captured = capsys.readouterr()
    assert code == 2
    assert "aasds_shelf_manager.py" in captured.err
    assert "utf-8" in captured.err
    assert "missing" in captured.err


def test_audit_tree_rejects_non_ascii_test_file(tmp_path, capsys):
    root = _make_stub_repo(tmp_path / "repo")
    dirty = root / "tests" / "test_aasds_shelf_manager.py"
    dirty.write_bytes(b"def test_dirty():\n    value = '\xe4\xb8\xad'\n")
    code = manager.main(["audit-tree", "--root", str(root)])
    captured = capsys.readouterr()
    assert code == 2
    assert "audit-tree failed" in captured.err
    assert "test_aasds_shelf_manager.py" in captured.err
    assert "non-ASCII" in captured.err
    assert "audit-tree ok" not in captured.out


def test_audit_tree_rejects_utf8_bom_on_test_file(tmp_path, capsys):
    root = _make_stub_repo(tmp_path / "repo")
    bombed = root / "tests" / "test_aasds_catalog_builder.py"
    bombed.write_bytes(UTF8_BOM + b"def test_ok():\n    assert True\n")
    code = manager.main(["audit-tree", "--root", str(root)])
    captured = capsys.readouterr()
    assert code == 2
    assert "test_aasds_catalog_builder.py" in captured.err
    assert "BOM" in captured.err


def test_audit_tree_rejects_extra_glob_non_ascii(tmp_path, capsys):
    root = _make_stub_repo(tmp_path / "repo")
    extra = root / "tests" / "test_aasds_bonus.py"
    extra.write_bytes(b"# bonus \xe2\x9c\x93\nassert True\n")
    code = manager.main(["audit-tree", "--root", str(root)])
    captured = capsys.readouterr()
    assert code == 2
    assert "test_aasds_bonus.py" in captured.err
    assert "non-ASCII" in captured.err


def test_encodings_declared_in_shelf_manager_source():
    source_path = Path(manager.__file__)
    source = source_path.read_text(encoding="utf-8")
    assert 'encoding="utf-8-sig"' in source
    assert 'encoding="utf-8"' in source
    assert manager.UTF8_SIG_LITERAL_RE.search(source) is not None
    assert manager.UTF8_WRITE_LITERAL_RE.search(source) is not None
    raw = source_path.read_bytes()
    assert raw[:3] != UTF8_BOM
    used_read = False
    used_write = False
    for line in source.splitlines():
        stripped = line.strip()
        if stripped.startswith("#"):
            continue
        if 'open(' in line and 'encoding="utf-8-sig"' in line:
            used_read = True
        if 'open(' in line and 'encoding="utf-8"' in line and "utf-8-sig" not in line:
            used_write = True
    assert used_read, "utf-8-sig read helper is not used"
    assert used_write, "utf-8 write helper is not used"


def test_default_release_name_skin_and_custom_name(tmp_path, capsys):
    parser = manager.build_parser()
    args = parser.parse_args(
        [
            "release",
            "--input",
            "edition.json",
            "--assets-dir",
            "media",
            "--releases-root",
            "shelf",
        ]
    )
    assert args.skin == "all"
    assert args.make_zip is False
    assert args.prev_json is None
    assert args.release_name is None
    assert manager.default_release_name("edition.json") == "edition_release"
    assert manager.default_release_name(Path("path/foo.bar.json")) == "foo.bar_release"

    assets, inp, _data = _prepare(tmp_path, name="winter_book.json")
    releases_root = tmp_path / "shelf"
    code = manager.main(
        [
            "release",
            "--input",
            str(inp),
            "--assets-dir",
            str(assets),
            "--releases-root",
            str(releases_root),
        ]
    )
    captured = capsys.readouterr()
    assert code == 0, captured.err
    default_dir = releases_root / "winter_book_release"
    assert default_dir.is_dir()
    assert (default_dir / MANIFEST_NAME).is_file()
    assert SUMMARY_RELEASE in captured.out
    assert str(default_dir) in captured.out

    custom_name = "custom_shelf_folder"
    code2 = manager.main(
        [
            "release",
            "--input",
            str(inp),
            "--assets-dir",
            str(assets),
            "--releases-root",
            str(releases_root),
            "--release-name",
            custom_name,
            "--skin",
            "all",
        ]
    )
    captured2 = capsys.readouterr()
    assert code2 == 0, captured2.err
    custom_dir = releases_root / custom_name
    assert (custom_dir / MANIFEST_NAME).is_file()
    assert str(custom_dir) in captured2.out
    html = (releases_root / CATALOG_NAME).read_text(encoding="utf-8")
    assert "custom_shelf_folder" in html
    assert "winter_book_release" in html


def test_zip_summary_and_prev_json_diff_sidecar(tmp_path, capsys):
    assets, inp, data = _prepare(tmp_path)
    prev = _write_json(tmp_path / "previous.json", _previous_data(data), sig=True)
    releases_root = tmp_path / "shelf"
    code = manager.main(
        [
            "release",
            "--input",
            str(inp),
            "--assets-dir",
            str(assets),
            "--releases-root",
            str(releases_root),
            "--zip",
            "--prev-json",
            str(prev),
        ]
    )
    captured = capsys.readouterr()
    assert code == 0, captured.err
    release_dir = releases_root / (inp.stem + "_release")
    zip_path = releases_root / (release_dir.name + ".zip")
    diff_path = release_dir / ("%s_diff.md" % inp.stem)
    catalog = releases_root / CATALOG_NAME
    assert zip_path.is_file()
    assert diff_path.is_file()
    assert catalog.is_file()
    out = captured.out
    assert SUMMARY_TITLE in out
    assert "zip: %s" % zip_path in out or str(zip_path) in out
    assert SUMMARY_DIFF in out
    assert str(diff_path) in out
    assert SUMMARY_CATALOG in out
    assert str(catalog) in out
    assert diff_path.read_bytes()[:3] != UTF8_BOM
    assert zip_path.read_bytes()[:2] == b"PK"


def test_importable_api_and_text_helpers(tmp_path):
    assert callable(manager.build_parser)
    assert callable(manager.main)
    assert callable(manager.release_to_shelf)
    assert callable(manager.run_audit_tree)
    assert callable(manager.format_shelf_summary)
    assert callable(manager.format_audit_ok)
    assert callable(manager.format_audit_failure)
    assert callable(manager.default_release_name)
    assert callable(manager.ensure_releases_root)
    assert callable(manager.validate_release_name)
    assert issubclass(manager.ShelfManagerError, Exception)

    payload = "hello \u5165\u67b6"
    bombed = tmp_path / "bombed.txt"
    with bombed.open("w", encoding="utf-8-sig", newline="\n") as handle:
        handle.write(payload)
    assert manager._read_text(bombed) == payload

    written = manager._write_text(tmp_path / "out.txt", payload)
    raw = written.read_bytes()
    assert raw[:3] != UTF8_BOM
    assert raw.decode("utf-8") == payload + "\n"


def test_cli_subprocess_roundtrip(tmp_path):
    assets, inp, _data = _prepare(tmp_path)
    releases_root = tmp_path / "shelf"
    proc = _run(
        [
            "release",
            "--input",
            str(inp),
            "--assets-dir",
            str(assets),
            "--releases-root",
            str(releases_root),
            "--release-name",
            "cli_pack",
        ]
    )
    assert proc.returncode == 0, proc.stderr
    assert SUMMARY_TITLE in proc.stdout
    catalog = releases_root / CATALOG_NAME
    assert catalog.is_file()
    assert str(catalog) in proc.stdout
    assert (releases_root / "cli_pack" / MANIFEST_NAME).is_file()
    assert catalog.read_bytes()[:3] != UTF8_BOM


def test_argparse_errors_exit_2():
    cases = [
        [],
        ["release"],
        ["audit-tree"],
        ["release", "--input", "a.json"],
        ["release", "--input", "a.json", "--assets-dir", "media"],
        ["audit-tree", "--root"],
        ["nope"],
    ]
    for args in cases:
        proc = _run(args)
        assert proc.returncode == 2, "expected exit 2 for %r, got %s\n%s" % (
            args,
            proc.returncode,
            proc.stderr,
        )


def test_releases_root_created_if_missing(tmp_path, capsys):
    assets, inp, _data = _prepare(tmp_path)
    releases_root = tmp_path / "nested" / "shelf"
    assert not releases_root.exists()
    code = manager.main(
        [
            "release",
            "--input",
            str(inp),
            "--assets-dir",
            str(assets),
            "--releases-root",
            str(releases_root),
        ]
    )
    captured = capsys.readouterr()
    assert code == 0, captured.err
    assert releases_root.is_dir()
    assert (releases_root / CATALOG_NAME).is_file()
    assert (releases_root / (inp.stem + "_release") / MANIFEST_NAME).is_file()


def test_releases_root_is_file_exits_2(tmp_path, capsys):
    assets, inp, _data = _prepare(tmp_path)
    releases_root = tmp_path / "not_a_dir"
    releases_root.write_text("x", encoding="utf-8")
    catalog_guess = tmp_path / CATALOG_NAME
    code = manager.main(
        [
            "release",
            "--input",
            str(inp),
            "--assets-dir",
            str(assets),
            "--releases-root",
            str(releases_root),
        ]
    )
    captured = capsys.readouterr()
    assert code == 2
    assert "not a directory" in captured.err
    assert SUMMARY_TITLE not in captured.out
    assert not catalog_guess.exists()


def test_release_name_escape_rejected(tmp_path, capsys):
    assets, inp, _data = _prepare(tmp_path)
    releases_root = tmp_path / "shelf"
    releases_root.mkdir()
    catalog = releases_root / CATALOG_NAME
    original = b"<html>OLD_CATALOG_MARKER</html>\n"
    catalog.write_bytes(original)
    outside = tmp_path / "escaped"
    bad_names = (
        "../escaped",
        "..",
        ".",
        "/tmp/abs_release",
        "C:windows",
        "C:/abs",
        "foo\\bar",
        "foo/bar",
    )
    for name in bad_names:
        code = manager.main(
            [
                "release",
                "--input",
                str(inp),
                "--assets-dir",
                str(assets),
                "--releases-root",
                str(releases_root),
                "--release-name",
                name,
            ]
        )
        captured = capsys.readouterr()
        assert code == 2, "expected exit 2 for %r, stderr=%s" % (
            name,
            captured.err,
        )
        assert "invalid --release-name" in captured.err
        assert SUMMARY_TITLE not in captured.out
        assert catalog.read_bytes() == original
        assert not outside.exists()


@pytest.mark.skipif(
    not C9_PREVIEW_JSON.is_file() or not C9_PREVIEW_ASSETS.is_dir(),
    reason="C9 preview publication is not present",
)
def test_optional_preview_release_smoke(tmp_path, capsys):
    work = tmp_path / "preview_copy"
    src_json = work / "preview_input.json"
    src_json.parent.mkdir(parents=True, exist_ok=True)
    shutil.copy2(C9_PREVIEW_JSON, src_json)
    assets = work / "assets"
    shutil.copytree(C9_PREVIEW_ASSETS, assets)
    if C9_PREVIEW_PREV.is_file():
        prev = work / "preview_prev.json"
        shutil.copy2(C9_PREVIEW_PREV, prev)
    else:
        prev = None
    releases_root = tmp_path / "preview_shelf"
    args = [
        "release",
        "--input",
        str(src_json),
        "--assets-dir",
        str(assets),
        "--releases-root",
        str(releases_root),
        "--zip",
    ]
    if prev is not None:
        args.extend(["--prev-json", str(prev)])
    original_json = C9_PREVIEW_JSON.read_bytes()
    code = manager.main(args)
    captured = capsys.readouterr()
    assert code == 0, captured.err
    assert C9_PREVIEW_JSON.read_bytes() == original_json
    catalog = releases_root / CATALOG_NAME
    assert catalog.is_file()
    assert catalog.read_bytes()[:3] != UTF8_BOM
    html = catalog.read_text(encoding="utf-8")
    assert "http://cdn" not in html.lower()
    assert "https://cdn" not in html.lower()
    assert (releases_root / "preview_input_release" / MANIFEST_NAME).is_file()
    assert SUMMARY_TITLE in captured.out
    if prev is not None:
        diff_path = (
            releases_root
            / "preview_input_release"
            / "preview_input_diff.md"
        )
        assert diff_path.is_file()


def test_test_file_is_pure_ascii():
    path = Path(__file__)
    raw = path.read_bytes()
    assert raw[:3] != UTF8_BOM
    text = raw.decode("utf-8")
    for index, char in enumerate(text):
        assert ord(char) < 128, "non-ASCII at offset %s: %r" % (index, char)
