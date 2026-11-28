"""Tests for the governed publication launcher and GIIE healthcheck.

All characters in this file are ASCII. Tests use the tmp_path fixture and
do not embed the real Window-1 intelligence packs. The Windows .bat file
is inspected as text and is not executed on Linux.
"""

from __future__ import annotations

import sqlite3
import subprocess
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts"))

from giie_healthcheck import (  # noqa: E402
    EXIT_CHECK_FAILED,
    EXIT_OK,
    EXIT_USAGE,
    READ_ENCODING,
    REQUIRED_TABLES,
    WRITE_ENCODING,
    byte_locator,
    check_ascii_no_bom,
    check_ledger,
    check_script_encodings,
    collect_bat_files,
    collect_script_files,
    collect_test_files,
    is_empty_route,
    main,
    read_text,
    run_healthcheck,
    write_text,
)
from giie_v2_engine import (  # noqa: E402
    GIIEV2Engine,
    MaturityState,
)


HEALTHCHECK_PATH = ROOT / "scripts" / "giie_healthcheck.py"
GOVERNED_BAT_PATH = ROOT / "run_governed_publication.bat"
FULL_BAT_PATH = ROOT / "run_full_publication.bat"
OLD_BAT_PATH = ROOT / "run_giie_pipeline.bat"
TEST_PATH = Path(__file__).resolve()

GOVERNED_PATHS = (
    r"reports\aasds_governed_publication.json",
    r"reports\giie_governed_dossier.html",
    r"reports\governed_html",
    r"scripts\giie_publication_filter.py",
    r"scripts\aasds_skin_router.py",
    r"scripts\giie_healthcheck.py",
    r"data\GIIE-TASK-20261126-A4.json",
    "run_governed_publication.bat",
)

GOOD_SCRIPT = (
    '"""Tiny passing GIIE script stub."""\n'
    "\n"
    "def read_text(path):\n"
    '    with open(path, "r", encoding="utf-8-sig") as handle:\n'
    "        return handle.read()\n"
    "\n"
    "def write_text(path, content):\n"
    '    with open(path, "w", encoding="utf-8") as handle:\n'
    "        handle.write(content)\n"
)

GOOD_TEST = "def test_ok():\n    assert True\n"
GOOD_BAT = "@echo off\r\necho ok\r\n"


def _stub_tree(tmp_path: Path, name: str = "repo") -> Path:
    """Build a tiny passing tree with one test, one script, and one root bat."""
    root = tmp_path / name
    (root / "tests").mkdir(parents=True)
    (root / "scripts").mkdir()
    write_text(root / "tests" / "test_giie_ok.py", GOOD_TEST)
    write_text(root / "scripts" / "giie_ok.py", GOOD_SCRIPT)
    # Bats are written as raw bytes so we can control CRLF and BOM in later tests.
    (root / "run_ok.bat").write_bytes(GOOD_BAT.encode("ascii"))
    return root


def _copy_passing_tree(tmp_path: Path) -> Path:
    """Copy real giie scripts, tests, and root bats into a temp tree."""
    root = tmp_path / "copied"
    (root / "tests").mkdir(parents=True)
    (root / "scripts").mkdir()
    for src in (ROOT / "scripts").glob("giie_*.py"):
        (root / "scripts" / src.name).write_bytes(src.read_bytes())
    for src in (ROOT / "tests").glob("test_giie_*.py"):
        (root / "tests" / src.name).write_bytes(src.read_bytes())
    for src in ROOT.glob("*.bat"):
        (root / src.name).write_bytes(src.read_bytes())
    return root


def _walk_to_verified(engine: GIIEV2Engine, document_id: str) -> None:
    engine.transition_maturity(document_id, MaturityState.UNVERIFIED)
    engine.transition_maturity(document_id, MaturityState.PARTIALLY_VERIFIED)
    engine.transition_maturity(document_id, MaturityState.VERIFIED)


def _add_item(
    engine: GIIEV2Engine,
    *,
    document_id: str,
    title: str,
    url: str,
    score: int,
    confidence: str,
) -> None:
    engine.ingest(
        url=url,
        title=title,
        content="Body text",
        publisher="Example Labs",
        source_title=title + " source",
        document_id=document_id,
        canonical_url=url,
        features={"product_name": title, "source_ids": []},
    )
    engine.score_and_route(document_id, score, confidence)
    _walk_to_verified(engine, document_id)


def _seed_clean_ledger(tmp_path: Path) -> Path:
    """Build a tiny synthetic ledger with the sealed engine."""
    engine = GIIEV2Engine()
    _add_item(
        engine,
        document_id="DOC-CLEAN",
        title="Clean routed document",
        url="https://example.com/clean",
        score=80,
        confidence="A",
    )
    db_path = tmp_path / "ledger.sqlite"
    engine.export_to_sqlite(db_path)
    return db_path


def _existing_source_id(db_path: Path) -> str:
    connection = sqlite3.connect(db_path)
    try:
        row = connection.execute("SELECT source_id FROM sources LIMIT 1").fetchone()
    finally:
        connection.close()
    assert row is not None
    return row[0]


class TestGovernedPublicationBat:
    def test_governed_bat_is_ascii_crlf_and_wires_pipeline(self) -> None:
        assert GOVERNED_BAT_PATH.is_file()
        raw = GOVERNED_BAT_PATH.read_bytes()
        text = raw.decode("ascii")
        text.encode("ascii")
        assert b"\r\n" in raw
        assert raw.count(b"\n") == raw.count(b"\r\n")
        assert raw.count(b"\r") == raw.count(b"\r\n")
        # No lone LF: every LF is preceded by CR.
        for index, value in enumerate(raw):
            if value == 0x0A:
                assert index > 0 and raw[index - 1] == 0x0D
        with open(GOVERNED_BAT_PATH, "r", encoding="utf-8-sig") as handle:
            opened = handle.read()
        opened.encode("ascii")
        assert 'cd /d "%~dp0"' in text
        assert "if errorlevel 1" in text
        assert "exit /b" in text.lower()
        assert r"scripts\giie_batch_importer.py" in text
        assert r"data\GIIE-TASK-20261126-A.json" in text
        assert r"data\GIIE-TASK-20261126-A2.json" in text
        assert r"if exist" in text.lower()
        assert r"data\GIIE-TASK-20261126-A3.json" in text
        assert r"data\GIIE-TASK-20261126-A4.json" in text
        assert r"scripts\giie_to_aasds_exporter.py" in text
        assert r"--db data\giie_ledger.sqlite" in text
        assert r"reports\aasds_intel_publication.json" in text
        assert r"scripts\giie_publication_filter.py" in text
        assert r"--in-json reports\aasds_intel_publication.json" in text
        assert r"--out-json reports\aasds_governed_publication.json" in text
        assert "--only-approved" not in text
        assert r"scripts\aasds_skin_router.py" in text
        assert r"--input reports\aasds_governed_publication.json" in text
        assert r"--out-dir reports\governed_html" in text
        assert "--skin all" in text
        assert r"scripts\intelligence_dossier_skin.py" in text
        assert r"--output reports\giie_governed_dossier.html" in text
        assert r"scripts\giie_human_gate.py" in text
        assert r"--list" in text
        assert r"reports\obsidian_cards" in text
        assert "if not exist" in text.lower()
        assert "mkdir reports" in text
        assert "mkdir data" in text

    def test_command_order_import_export_filter_skin_list(self) -> None:
        text = GOVERNED_BAT_PATH.read_bytes().decode("ascii")
        import_a = text.find(r"scripts\giie_batch_importer.py")
        import_a2 = text.find(r"data\GIIE-TASK-20261126-A2.json")
        import_a3 = text.find(r"data\GIIE-TASK-20261126-A3.json")
        import_a4 = text.find(r"data\GIIE-TASK-20261126-A4.json")
        exporter_at = text.find(r"scripts\giie_to_aasds_exporter.py")
        filter_at = text.find(r"scripts\giie_publication_filter.py")
        router_if_at = text.lower().find(r'if exist "scripts\aasds_skin_router.py"')
        if router_if_at == -1:
            router_if_at = text.lower().find(r"if exist scripts\aasds_skin_router.py")
        router_at = text.find(r"scripts\aasds_skin_router.py")
        skin_at = text.find(r"scripts\intelligence_dossier_skin.py")
        gate_at = text.find(r"scripts\giie_human_gate.py")
        list_at = text.find("--list", gate_at)
        assert import_a != -1 and import_a2 != -1
        assert import_a3 != -1 and import_a4 != -1
        assert exporter_at != -1 and filter_at != -1
        assert router_if_at != -1 and router_at != -1 and skin_at != -1
        assert gate_at != -1 and list_at != -1
        assert (
            import_a
            < import_a2
            < import_a3
            < import_a4
            < exporter_at
            < filter_at
            < router_if_at
            < skin_at
            < gate_at
            <= list_at
        )
        # Skin renderer must consume the filtered JSON, not the raw export.
        assert r"--input reports\aasds_governed_publication.json" in text[filter_at:]
        assert r"--input reports\aasds_intel_publication.json" not in text[filter_at:]

    def test_older_bats_were_not_modified_with_governed_paths(self) -> None:
        assert FULL_BAT_PATH.is_file()
        assert OLD_BAT_PATH.is_file()
        full_text = FULL_BAT_PATH.read_bytes().decode("ascii")
        old_text = OLD_BAT_PATH.read_bytes().decode("ascii")
        for needle in GOVERNED_PATHS:
            assert needle not in full_text
            assert needle not in old_text
        # The older full launcher still renders the unfiltered JSON.
        assert r"--input reports\aasds_intel_publication.json" in full_text
        assert r"scripts\intelligence_dossier_skin.py" in full_text
        assert r"scripts\giie_human_gate.py" not in old_text
        assert r"intelligence_dossier_skin.py" not in old_text
        assert r"giie_publication_filter.py" not in full_text
        assert r"giie_publication_filter.py" not in old_text


class TestHealthcheckFileScans:
    def test_stub_tree_and_copied_tree_pass(self, tmp_path: Path) -> None:
        stub = _stub_tree(tmp_path)
        stub_result = run_healthcheck(stub)
        assert stub_result.ok
        assert stub_result.issues == []
        assert stub_result.test_files == 1
        assert stub_result.bat_files == 1
        assert stub_result.script_files == 1
        assert stub_result.ledger_scanned is False
        copied = _copy_passing_tree(tmp_path)
        copied_result = run_healthcheck(copied)
        assert copied_result.ok, copied_result.issues
        assert copied_result.test_files >= 1
        assert copied_result.bat_files >= 1
        assert copied_result.script_files >= 1
        assert main(["--root", str(stub)]) == EXIT_OK

    def test_non_ascii_test_file_fails_with_locator(self, tmp_path: Path) -> None:
        root = _stub_tree(tmp_path)
        bad = root / "tests" / "test_giie_bad.py"
        payload = b'def test_bad():\n    value = "\xe4\xb8\x80"\n'
        bad.write_bytes(payload)
        # First non-ASCII is the UTF-8 start of U+4E00 after: def test_bad():\n    value = "
        prefix = b'def test_bad():\n    value = "'
        expected_offset = len(prefix)
        result = run_healthcheck(root)
        assert result.ok is False
        blob = "\n".join(result.issues)
        assert "test_giie_bad.py" in blob
        assert "byte_offset={0}".format(expected_offset) in blob
        assert "non-ASCII" in blob
        _, line, column = byte_locator(payload, expected_offset)
        assert "line={0}".format(line) in blob
        assert "column={0}".format(column) in blob
        assert main(["--root", str(root)]) == EXIT_CHECK_FAILED

    def test_non_ascii_root_bat_fails_with_locator(self, tmp_path: Path) -> None:
        root = _stub_tree(tmp_path)
        bad = root / "run_bad.bat"
        payload = b"@echo off\r\necho caf\xe9\r\n"
        bad.write_bytes(payload)
        expected_offset = payload.index(b"\xe9")
        result = run_healthcheck(root)
        assert result.ok is False
        blob = "\n".join(result.issues)
        assert "run_bad.bat" in blob
        assert "byte_offset={0}".format(expected_offset) in blob
        assert "non-ASCII" in blob

    def test_bom_on_test_or_bat_fails(self, tmp_path: Path) -> None:
        root = _stub_tree(tmp_path)
        bom_test = root / "tests" / "test_giie_bom.py"
        bom_test.write_bytes(b"\xef\xbb\xbf" + GOOD_TEST.encode("ascii"))
        result = run_healthcheck(root)
        assert result.ok is False
        blob = "\n".join(result.issues)
        assert "test_giie_bom.py" in blob
        assert "BOM" in blob
        assert "byte_offset=0" in blob
        # Reset and try a root bat with a BOM.
        bom_test.write_text(GOOD_TEST, encoding="ascii")
        (root / "run_bom.bat").write_bytes(b"\xef\xbb\xbf" + GOOD_BAT.encode("ascii"))
        result = run_healthcheck(root)
        assert result.ok is False
        blob = "\n".join(result.issues)
        assert "run_bom.bat" in blob
        assert "BOM" in blob
        assert "byte_offset=0" in blob

    def test_script_missing_encoding_literals_fails(self, tmp_path: Path) -> None:
        root = _stub_tree(tmp_path)
        missing_sig = root / "scripts" / "giie_missing_sig.py"
        write_text(
            missing_sig,
            'with open("x", "w", encoding="utf-8") as handle:\n    handle.write("x")\n',
        )
        result = run_healthcheck(root)
        assert result.ok is False
        blob = "\n".join(result.issues)
        assert "giie_missing_sig.py" in blob
        assert "utf-8-sig" in blob
        missing_sig.unlink()
        missing_utf8 = root / "scripts" / "giie_missing_utf8.py"
        write_text(
            missing_utf8,
            'with open("x", "r", encoding="utf-8-sig") as handle:\n    handle.read()\n',
        )
        result = run_healthcheck(root)
        assert result.ok is False
        blob = "\n".join(result.issues)
        assert "giie_missing_utf8.py" in blob
        assert any(
            'encoding="utf-8"' in issue and "utf-8-sig" not in issue
            for issue in result.issues
        )

    def test_nested_vendor_bat_and_non_giie_files_are_ignored(
        self, tmp_path: Path
    ) -> None:
        root = _stub_tree(tmp_path)
        vendor = root / "vendor" / "tools"
        vendor.mkdir(parents=True)
        (vendor / "nested.bat").write_bytes(b"echo caf\xe9\r\n")
        write_text(root / "tests" / "test_other.py", 'VALUE = "\u4e00"\n')
        write_text(root / "scripts" / "not_giie.py", "print('no encodings')\n")
        result = run_healthcheck(root)
        assert result.ok, result.issues
        assert collect_bat_files(root) == [root / "run_ok.bat"]
        names = {path.name for path in collect_test_files(root)}
        assert names == {"test_giie_ok.py"}
        script_names = {path.name for path in collect_script_files(root)}
        assert script_names == {"giie_ok.py"}

    def test_omitting_db_skips_ledger_and_exits_zero(self, tmp_path: Path) -> None:
        root = _stub_tree(tmp_path)
        result = run_healthcheck(root)
        assert result.ok
        assert result.ledger_scanned is False
        assert result.tables_checked == 0
        code = main(["--root", str(root)])
        assert code == EXIT_OK


class TestHealthcheckLedger:
    def test_clean_ledger_passes(self, tmp_path: Path) -> None:
        root = _stub_tree(tmp_path)
        db_path = _seed_clean_ledger(tmp_path)
        result = run_healthcheck(root, db_path)
        assert result.ok, result.issues
        assert result.ledger_scanned is True
        assert result.tables_checked == len(REQUIRED_TABLES)
        assert result.dirty_routes == 0
        assert main(["--root", str(root), "--db", str(db_path)]) == EXIT_OK

    def test_missing_tables_fail(self, tmp_path: Path) -> None:
        root = _stub_tree(tmp_path)
        db_path = tmp_path / "partial.sqlite"
        connection = sqlite3.connect(db_path)
        try:
            connection.execute(
                "CREATE TABLE sources (source_id TEXT PRIMARY KEY, url TEXT NOT NULL)"
            )
            connection.execute(
                "CREATE TABLE documents ("
                "document_id TEXT PRIMARY KEY, "
                "source_id TEXT NOT NULL, "
                "maturity_state TEXT NOT NULL, "
                "route TEXT)"
            )
            connection.commit()
        finally:
            connection.close()
        result = run_healthcheck(root, db_path)
        assert result.ok is False
        blob = "\n".join(result.issues)
        assert "missing table: snapshots" in blob
        assert result.tables_checked == 2
        assert main(["--root", str(root), "--db", str(db_path)]) == EXIT_CHECK_FAILED

    def test_empty_route_is_dirty(self, tmp_path: Path) -> None:
        root = _stub_tree(tmp_path)
        db_path = _seed_clean_ledger(tmp_path)
        source_id = _existing_source_id(db_path)
        connection = sqlite3.connect(db_path)
        try:
            connection.execute(
                "INSERT INTO documents ("
                "document_id, source_id, title, maturity_state, route"
                ") VALUES (?, ?, ?, ?, ?)",
                ("DOC-NULL", source_id, "Null route", "SIGNAL", None),
            )
            connection.execute(
                "INSERT INTO documents ("
                "document_id, source_id, title, maturity_state, route"
                ") VALUES (?, ?, ?, ?, ?)",
                ("DOC-BLANK", source_id, "Blank route", "SIGNAL", ""),
            )
            connection.execute(
                "INSERT INTO documents ("
                "document_id, source_id, title, maturity_state, route"
                ") VALUES (?, ?, ?, ?, ?)",
                ("DOC-SPACE", source_id, "Space route", "SIGNAL", "   "),
            )
            connection.commit()
        finally:
            connection.close()
        result = run_healthcheck(root, db_path)
        assert result.ok is False
        blob = "\n".join(result.issues)
        assert "document_id=DOC-NULL" in blob
        assert "document_id=DOC-BLANK" in blob
        assert "document_id=DOC-SPACE" in blob
        assert "document_id=DOC-CLEAN" not in blob
        assert result.dirty_routes == 3
        assert is_empty_route(None) is True
        assert is_empty_route("") is True
        assert is_empty_route("   ") is True
        assert is_empty_route("R1_WEAPON_UPGRADE") is False
        tables, issues, dirty = check_ledger(db_path)
        assert tables == 3
        assert dirty == 3
        assert len(issues) == 3


class TestHealthcheckCli:
    def test_missing_root_and_db_paths_return_usage_code(self, tmp_path: Path) -> None:
        missing_root = tmp_path / "no-such-root"
        code = main(["--root", str(missing_root)])
        assert code == EXIT_USAGE
        root = _stub_tree(tmp_path)
        missing_db = tmp_path / "no-such.sqlite"
        code = main(["--root", str(root), "--db", str(missing_db)])
        assert code == EXIT_USAGE
        completed = subprocess.run(
            [sys.executable, str(HEALTHCHECK_PATH), "--root", str(missing_root)],
            cwd=str(tmp_path),
            check=False,
            capture_output=True,
            text=True,
        )
        assert completed.returncode == EXIT_USAGE
        assert "not found" in completed.stderr.lower()
        assert str(missing_root) in completed.stderr
        completed_db = subprocess.run(
            [
                sys.executable,
                str(HEALTHCHECK_PATH),
                "--root",
                str(root),
                "--db",
                str(missing_db),
            ],
            cwd=str(tmp_path),
            check=False,
            capture_output=True,
            text=True,
        )
        assert completed_db.returncode == EXIT_USAGE
        assert "not found" in completed_db.stderr.lower()
        assert "ledger" in completed_db.stderr.lower()

    def test_cli_success_and_failure_subprocess(self, tmp_path: Path) -> None:
        root = _stub_tree(tmp_path)
        ok_run = subprocess.run(
            [sys.executable, str(HEALTHCHECK_PATH), "--root", str(root)],
            cwd=str(tmp_path),
            check=False,
            capture_output=True,
            text=True,
        )
        assert ok_run.returncode == EXIT_OK
        assert "HEALTHCHECK OK" in ok_run.stdout
        assert "tests: 1" in ok_run.stdout
        assert "bats: 1" in ok_run.stdout
        assert "scripts: 1" in ok_run.stdout
        assert "skipped" in ok_run.stdout
        (root / "tests" / "test_giie_bad.py").write_bytes(b"x = \xff\n")
        bad_run = subprocess.run(
            [sys.executable, str(HEALTHCHECK_PATH), "--root", str(root)],
            cwd=str(tmp_path),
            check=False,
            capture_output=True,
            text=True,
        )
        assert bad_run.returncode == EXIT_CHECK_FAILED
        assert "test_giie_bad.py" in bad_run.stderr
        assert "byte_offset=" in bad_run.stderr

    def test_default_root_is_current_working_directory(
        self, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        root = _stub_tree(tmp_path)
        monkeypatch.chdir(root)
        assert main([]) == EXIT_OK
        (root / "run_bad.bat").write_bytes(b"echo \xff\r\n")
        assert main([]) == EXIT_CHECK_FAILED


class TestEncodingAndAscii:
    def test_read_accepts_utf8_sig_and_write_uses_utf8(self, tmp_path: Path) -> None:
        assert READ_ENCODING == "utf-8-sig"
        assert WRITE_ENCODING == "utf-8"
        target = tmp_path / "note.txt"
        write_text(target, "hello health")
        raw_bytes = target.read_bytes()
        assert not raw_bytes.startswith(b"\xef\xbb\xbf")
        assert raw_bytes.decode("utf-8") == "hello health"
        bom_path = tmp_path / "bom.txt"
        with open(bom_path, "w", encoding="utf-8-sig") as handle:
            handle.write("bom payload")
        assert bom_path.read_bytes().startswith(b"\xef\xbb\xbf")
        assert read_text(bom_path) == "bom payload"

    def test_healthcheck_source_declares_required_encodings(self) -> None:
        with open(HEALTHCHECK_PATH, "r", encoding="utf-8-sig") as handle:
            source = handle.read()
        assert 'encoding="utf-8-sig"' in source
        assert 'encoding="utf-8"' in source
        assert check_script_encodings(HEALTHCHECK_PATH) == []
        assert check_ascii_no_bom(TEST_PATH) == []
        assert check_ascii_no_bom(GOVERNED_BAT_PATH) == []

    def test_real_delivery_tree_passes_file_scans(self) -> None:
        result = run_healthcheck(ROOT)
        assert result.ok, result.issues
        assert result.ledger_scanned is False
        assert result.test_files >= 6
        assert result.bat_files >= 3
        assert result.script_files >= 6


def test_this_file_is_pure_ascii() -> None:
    with open(TEST_PATH, "r", encoding="utf-8-sig") as handle:
        text = handle.read()
    text.encode("ascii")
    raw = TEST_PATH.read_bytes()
    assert not raw.startswith(b"\xef\xbb\xbf")
    raw.decode("ascii")
