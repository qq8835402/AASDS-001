"""Tests for the GIIE master runner and one-click launcher.

All characters in this file are ASCII. Chinese expectations, if any,
are asserted only through \\uXXXX escapes. Tests use the tmp_path
fixture and build tiny synthetic GIIE-TASK-*.json packs; they do not
embed the real Window-1 intelligence packs. The Windows .bat file is
inspected as text and is not executed on Linux.
"""

from __future__ import annotations

import json
import subprocess
import sys
from pathlib import Path
from typing import Optional

import pytest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts"))

from giie_healthcheck import HealthcheckResult  # noqa: E402
from giie_master_runner import (  # noqa: E402
    EXIT_FAIL,
    EXIT_OK,
    HTML_MODE_FALLBACK,
    HTML_MODE_ROUTER,
    READ_ENCODING,
    WRITE_ENCODING,
    default_paths,
    main,
    read_text,
    run_master,
    write_text,
)


RUNNER_PATH = ROOT / "scripts" / "giie_master_runner.py"
MASTER_BAT_PATH = ROOT / "run_giie_master.bat"
DYNAMIC_BAT_PATH = ROOT / "run_dynamic_governance.bat"
GOVERNED_BAT_PATH = ROOT / "run_governed_publication.bat"
FULL_BAT_PATH = ROOT / "run_full_publication.bat"
OLD_BAT_PATH = ROOT / "run_giie_pipeline.bat"
TEST_PATH = Path(__file__).resolve()

MASTER_MARKERS = (
    r"scripts\giie_master_runner.py",
    "run_giie_master.bat",
    "giie_master_runner.py",
)

DOMAIN_P1 = "P1_CULTURE_TOURISM"
DOMAIN_P2 = "P2_TECH_AI"

GOOD_TEST = "def test_ok():\n    assert True\n"
GOOD_BAT = "@echo off\r\necho ok\r\n"
STUB_ROUTER = (
    "from pathlib import Path\n"
    "\n"
    "def render_and_export(input_path, out_dir, skin=\"all\", html_transform=None):\n"
    "    dest = Path(out_dir)\n"
    "    dest.mkdir(parents=True, exist_ok=True)\n"
    "    html = \"<html><body>governed stub skin</body></html>\\n\"\n"
    "    written = dest / \"index.html\"\n"
    "    written.write_text(html, encoding=\"utf-8\")\n"
    "    return {\"skins\": [skin], \"written\": [written], \"out_dir\": dest}\n"
)
BROKEN_ROUTER = "def not_the_export():\n    return None\n"


def _write_json(path: Path, payload: object) -> Path:
    text = json.dumps(payload, ensure_ascii=False, indent=2) + "\n"
    path.parent.mkdir(parents=True, exist_ok=True)
    with open(path, "w", encoding="utf-8") as handle:
        handle.write(text)
    return path


def _window1_pack(entries: list[dict]) -> dict:
    """Build a tiny window-1 pack from ASCII entry dicts."""
    sources = []
    cases = []
    opportunities = []
    for entry in entries:
        source_id = entry["source_id"]
        document_id = entry["document_id"]
        sources.append(
            {
                "source_id": source_id,
                "url": entry["url"],
                "title": entry.get("source_title") or entry["title"],
                "publisher": entry.get("publisher") or "Example",
                "retrieved_at": "2026-11-26T00:00:00Z",
                "verification_status": "VERIFIED",
            }
        )
        cases.append(
            {
                "case_id": document_id,
                "product_name": entry["title"],
                "source_ids": [source_id],
                "domain_priority": entry["domain_priority"],
            }
        )
        opportunities.append(
            {
                "case_id": document_id,
                "commercial_score": entry["commercial_score"],
                "evidence_confidence": entry["evidence_confidence"],
            }
        )
    return {"sources": sources, "cases": cases, "opportunities": opportunities}


def _default_entries() -> list[dict]:
    return [
        {
            "document_id": "DOC-E2E",
            "source_id": "SRC-E2E",
            "url": "https://example.com/e2e",
            "title": "Master Runner Item",
            "domain_priority": DOMAIN_P1,
            "commercial_score": 90,
            "evidence_confidence": "A",
        },
        {
            "document_id": "DOC-E2E-B",
            "source_id": "SRC-E2E-B",
            "url": "https://example.com/e2e-b",
            "title": "Second Pack Item",
            "domain_priority": DOMAIN_P2,
            "commercial_score": 60,
            "evidence_confidence": "B",
        },
    ]


def _seed_root(
    tmp_path: Path,
    name: str = "repo",
    *,
    packs: Optional[list[tuple[str, list[dict]]]] = None,
    empty_data: bool = False,
    missing_data: bool = False,
    with_health_stubs: bool = True,
    stub_router: bool = False,
    broken_router: bool = False,
    bad_test: bool = False,
) -> Path:
    """Build a self-contained tmp root. Sealed scripts stay in the delivery tree."""
    root = tmp_path / name
    root.mkdir()
    if not missing_data:
        (root / "data").mkdir()
        if not empty_data:
            if packs is None:
                packs = [("GIIE-TASK-E2E.json", _default_entries())]
            for filename, entries in packs:
                _write_json(root / "data" / filename, _window1_pack(entries))
    if with_health_stubs:
        (root / "tests").mkdir()
        write_text(root / "tests" / "test_giie_ok.py", GOOD_TEST)
        (root / "run_ok.bat").write_bytes(GOOD_BAT.encode("ascii"))
    if stub_router or broken_router:
        scripts = root / "scripts"
        scripts.mkdir(exist_ok=True)
        body = BROKEN_ROUTER if broken_router else STUB_ROUTER
        write_text(scripts / "aasds_skin_router.py", body)
    if bad_test:
        (root / "tests").mkdir(exist_ok=True)
        # A single non-ASCII byte fails the sealed healthcheck ASCII scan.
        (root / "tests" / "test_giie_bad.py").write_bytes(b"def test_bad():\n    x = '\xc2\xa9'\n")
    return root


def _artifact_paths(root: Path) -> dict[str, Path]:
    return default_paths(root)


# ---------------------------------------------------------------------------
# End-to-end
# ---------------------------------------------------------------------------


class TestEndToEnd:
    def test_fallback_html_brief_and_moc_land(self, tmp_path: Path) -> None:
        root = _seed_root(tmp_path, "e2e")
        paths = _artifact_paths(root)
        result = run_master(root=root)
        assert result["html_mode"] == HTML_MODE_FALLBACK
        assert Path(result["brief_md"]).is_file()
        assert Path(result["moc_path"]).is_file()
        assert Path(result["html_path"]).is_file()
        assert paths["brief_md"].is_file()
        assert paths["brief_md"].stat().st_size > 0
        assert paths["moc_path"].is_file()
        assert paths["moc_path"].stat().st_size > 0
        assert paths["html_fallback"].is_file()
        assert paths["html_fallback"].stat().st_size > 0
        assert not paths["html_out_dir"].exists()
        assert paths["governed_json"].is_file()
        assert paths["raw_json"].is_file()
        assert not paths["brief_md"].read_bytes().startswith(b"\xef\xbb\xbf")
        assert not paths["moc_path"].read_bytes().startswith(b"\xef\xbb\xbf")
        assert not paths["html_fallback"].read_bytes().startswith(b"\xef\xbb\xbf")
        brief = read_text(paths["brief_md"])
        moc = read_text(paths["moc_path"])
        html = read_text(paths["html_fallback"])
        assert "GIIE" in brief
        assert "type: giie-moc" in moc
        assert "DOC-E2E" in moc
        assert "<html" in html.lower() or "<!doctype" in html.lower()
        assert result["healthcheck"].ok is True

    def test_cli_subprocess_and_default_root_is_cwd(self, tmp_path: Path) -> None:
        root = _seed_root(tmp_path, "cli")
        paths = _artifact_paths(root)
        completed = subprocess.run(
            [sys.executable, str(RUNNER_PATH), "--root", str(root)],
            cwd=str(tmp_path),
            capture_output=True,
            text=True,
        )
        assert completed.returncode == EXIT_OK
        assert "MASTER OK" in completed.stdout
        assert "healthcheck: OK" in completed.stdout
        assert str(paths["brief_md"]) in completed.stdout
        assert str(paths["moc_path"]) in completed.stdout
        assert paths["brief_md"].is_file()
        assert paths["moc_path"].is_file()
        assert paths["html_fallback"].is_file()

        other = _seed_root(tmp_path, "cwd-default")
        other_paths = _artifact_paths(other)
        defaulted = subprocess.run(
            [sys.executable, str(RUNNER_PATH)],
            cwd=str(other),
            capture_output=True,
            text=True,
        )
        assert defaulted.returncode == EXIT_OK
        assert "MASTER OK" in defaulted.stdout
        assert other_paths["brief_md"].is_file()
        assert other_paths["html_fallback"].is_file()

    def test_router_branch_writes_governed_html(self, tmp_path: Path) -> None:
        root = _seed_root(tmp_path, "router", stub_router=True)
        paths = _artifact_paths(root)
        result = run_master(root=root)
        assert result["html_mode"] == HTML_MODE_ROUTER
        assert paths["html_out_dir"].is_dir()
        index = paths["html_out_dir"] / "index.html"
        assert index.is_file()
        assert index.stat().st_size > 0
        assert "governed stub skin" in read_text(index)
        assert not paths["html_fallback"].exists()
        assert paths["brief_md"].is_file()
        assert paths["moc_path"].is_file()

    def test_main_success_exit_code(self, tmp_path: Path) -> None:
        root = _seed_root(tmp_path, "main-ok")
        assert main(["--root", str(root)]) == EXIT_OK


# ---------------------------------------------------------------------------
# Fail closed
# ---------------------------------------------------------------------------


class TestFailClosed:
    def test_empty_data_dir_fuses_and_skips_later_artifacts(
        self, tmp_path: Path
    ) -> None:
        root = _seed_root(tmp_path, "empty", empty_data=True)
        paths = _artifact_paths(root)
        completed = subprocess.run(
            [sys.executable, str(RUNNER_PATH), "--root", str(root)],
            cwd=str(tmp_path),
            capture_output=True,
            text=True,
        )
        assert completed.returncode == EXIT_FAIL
        assert completed.returncode != 0
        assert "ERROR:" in completed.stderr
        assert "GIIE-TASK-" in completed.stderr
        assert not paths["brief_md"].exists()
        assert not paths["moc_path"].exists()
        assert not paths["html_fallback"].exists()
        assert not paths["html_out_dir"].exists()
        assert not paths["governed_json"].exists()
        assert main(["--root", str(root)]) == EXIT_FAIL

    def test_missing_data_dir_fuses(self, tmp_path: Path) -> None:
        root = _seed_root(tmp_path, "no-data", missing_data=True)
        paths = _artifact_paths(root)
        code = main(["--root", str(root)])
        assert code == EXIT_FAIL
        assert not paths["brief_md"].exists()
        assert not paths["moc_path"].exists()
        assert not paths["html_fallback"].exists()

    def test_missing_root_exits_2(self, tmp_path: Path) -> None:
        missing = tmp_path / "does-not-exist"
        completed = subprocess.run(
            [sys.executable, str(RUNNER_PATH), "--root", str(missing)],
            cwd=str(tmp_path),
            capture_output=True,
            text=True,
        )
        assert completed.returncode == EXIT_FAIL
        assert "ERROR:" in completed.stderr
        assert "root path not found" in completed.stderr
        assert main(["--root", str(missing)]) == EXIT_FAIL

    def test_root_that_is_a_file_exits_2(self, tmp_path: Path) -> None:
        target = tmp_path / "not-a-dir.txt"
        target.write_text("nope\n", encoding="utf-8")
        assert main(["--root", str(target)]) == EXIT_FAIL

    def test_healthcheck_failure_fuses_after_artifacts(
        self, tmp_path: Path
    ) -> None:
        root = _seed_root(tmp_path, "bad-health", bad_test=True)
        paths = _artifact_paths(root)
        completed = subprocess.run(
            [sys.executable, str(RUNNER_PATH), "--root", str(root)],
            cwd=str(tmp_path),
            capture_output=True,
            text=True,
        )
        assert completed.returncode == EXIT_FAIL
        assert "ERROR:" in completed.stderr
        assert "non-ASCII" in completed.stderr or "test_giie_bad.py" in completed.stderr
        assert "healthcheck failed" in completed.stderr
        # Earlier stages may have landed artifacts; the run still fails closed.
        assert paths["brief_md"].is_file()
        assert paths["moc_path"].is_file()
        assert paths["html_fallback"].is_file()
        assert main(["--root", str(root)]) == EXIT_FAIL

    def test_stubbed_healthcheck_failure_exits_2(
        self, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        root = _seed_root(tmp_path, "stub-health")
        import giie_master_runner as runner

        def fake_healthcheck(scan_root, db_path=None):
            return HealthcheckResult(
                ok=False,
                issues=["ERROR: planted healthcheck failure"],
            )

        monkeypatch.setattr(runner, "run_healthcheck", fake_healthcheck)
        completed_code = main(["--root", str(root)])
        assert completed_code == EXIT_FAIL

    def test_broken_router_import_fuses(self, tmp_path: Path) -> None:
        root = _seed_root(tmp_path, "broken-router", broken_router=True)
        paths = _artifact_paths(root)
        completed = subprocess.run(
            [sys.executable, str(RUNNER_PATH), "--root", str(root)],
            cwd=str(tmp_path),
            capture_output=True,
            text=True,
        )
        assert completed.returncode == EXIT_FAIL
        assert "ERROR:" in completed.stderr
        assert not paths["html_fallback"].exists()
        assert not paths["html_out_dir"].exists() or not any(
            paths["html_out_dir"].glob("*.html")
        )
        # Stages 1-2 may have written brief and MOC before the HTML stage failed.
        assert paths["brief_md"].is_file()
        assert paths["moc_path"].is_file()


# ---------------------------------------------------------------------------
# Flags
# ---------------------------------------------------------------------------


class TestOnlyApprovedFlag:
    def test_flag_is_forwarded_and_default_is_false(
        self, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        root = _seed_root(tmp_path, "flag")
        import giie_master_runner as runner

        seen: list[bool] = []

        def fake_orchestrate(**kwargs):
            seen.append(bool(kwargs["only_approved"]))
            paths = default_paths(root)
            paths["governed_json"].parent.mkdir(parents=True, exist_ok=True)
            write_text(paths["brief_md"], "brief\n")
            write_text(
                paths["governed_json"],
                json.dumps(
                    {
                        "publication_meta": {"title": "stub"},
                        "sources": [],
                        "events": [],
                    }
                )
                + "\n",
            )
            return {"pack_names": [], "only_approved": kwargs["only_approved"]}

        def fake_write_moc(db_path, cards_dir, output=None):
            target = Path(output) if output is not None else default_paths(root)["moc_path"]
            write_text(target, "---\ntype: giie-moc\n---\n")
            return target

        def fake_render_file(input_path, output_path):
            write_text(output_path, "<html><body>stub</body></html>\n")
            return "<html><body>stub</body></html>\n"

        def fake_healthcheck(scan_root, db_path=None):
            return HealthcheckResult(ok=True, issues=[])

        monkeypatch.setattr(runner, "orchestrate", fake_orchestrate)
        monkeypatch.setattr(runner, "write_moc", fake_write_moc)
        monkeypatch.setattr(runner, "render_file", fake_render_file)
        monkeypatch.setattr(runner, "run_healthcheck", fake_healthcheck)

        assert main(["--root", str(root)]) == EXIT_OK
        assert main(["--root", str(root), "--only-approved"]) == EXIT_OK
        assert seen == [False, True]


# ---------------------------------------------------------------------------
# Encoding, ASCII, launcher syntax
# ---------------------------------------------------------------------------


class TestEncodingAndAscii:
    def test_runner_declares_required_encodings(self) -> None:
        source = RUNNER_PATH.read_text(encoding="utf-8")
        assert 'encoding="utf-8-sig"' in source
        assert 'encoding="utf-8"' in source
        assert READ_ENCODING == "utf-8-sig"
        assert WRITE_ENCODING == "utf-8"

    def test_read_text_is_bom_tolerant_write_text_has_no_bom(
        self, tmp_path: Path
    ) -> None:
        bom_path = tmp_path / "bom.txt"
        bom_path.write_bytes(b"\xef\xbb\xbfhello")
        assert read_text(bom_path) == "hello"
        out = tmp_path / "out.txt"
        write_text(out, "hello master")
        assert out.read_bytes() == b"hello master"


class TestMasterBat:
    def test_bat_is_ascii_crlf_and_wires_runner(self) -> None:
        assert MASTER_BAT_PATH.is_file()
        raw = MASTER_BAT_PATH.read_bytes()
        text = raw.decode("ascii")
        text.encode("ascii")
        assert b"\r\n" in raw
        assert raw.count(b"\n") == raw.count(b"\r\n")
        assert raw.count(b"\r") == raw.count(b"\r\n")
        for index, value in enumerate(raw):
            if value == 0x0A:
                assert index > 0 and raw[index - 1] == 0x0D
        assert not raw.startswith(b"\xef\xbb\xbf")
        with open(MASTER_BAT_PATH, "r", encoding="utf-8-sig") as handle:
            opened = handle.read()
        opened.encode("ascii")
        assert 'cd /d "%~dp0"' in text
        assert r"scripts\giie_master_runner.py" in text
        assert r"--root ." in text
        assert "--only-approved" not in text
        assert "if errorlevel 1" in text
        assert "exit /b" in text.lower()
        assert "python scripts\\giie_master_runner.py --root ." in text
        # The bat is the thin entry; it must not re-implement the pipeline.
        assert r"scripts\giie_batch_orchestrator.py" not in text
        assert r"scripts\giie_healthcheck.py" not in text

    def test_older_bats_were_not_modified(self) -> None:
        assert DYNAMIC_BAT_PATH.is_file()
        assert GOVERNED_BAT_PATH.is_file()
        assert FULL_BAT_PATH.is_file()
        assert OLD_BAT_PATH.is_file()
        for path in (
            DYNAMIC_BAT_PATH,
            GOVERNED_BAT_PATH,
            FULL_BAT_PATH,
            OLD_BAT_PATH,
        ):
            text = path.read_bytes().decode("ascii")
            for needle in MASTER_MARKERS:
                assert needle not in text


def test_this_file_is_pure_ascii() -> None:
    raw = TEST_PATH.read_bytes()
    assert not raw.startswith(b"\xef\xbb\xbf")
    text = raw.decode("ascii")
    text.encode("ascii")
