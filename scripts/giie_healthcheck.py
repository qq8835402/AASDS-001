"""Full-tree GIIE architecture and encoding healthcheck.

CLI:
    python scripts/giie_healthcheck.py --root <repo_root> [--db <sqlite_path>]

--root defaults to the current working directory, not the script directory.

Scans (without descending into .venv, __pycache__, .git, or other tool caches):
  * <root>/tests/test_giie_*.py -- must be 100% ASCII with no UTF-8 BOM
  * <root>/*.bat at the repo root only -- same ASCII / no-BOM rule
  * <root>/scripts/giie_*.py -- must declare encoding="utf-8-sig" (reads)
    and encoding="utf-8" (writes) in the source text

Optional --db <sqlite_path> verifies that tables sources, documents, and
snapshots exist, and flags illegal empty-route dirty data: a documents
row whose route is NULL or blank after strip.

Text file reads always use encoding="utf-8-sig".
Text file writes always use encoding="utf-8".
ASCII and BOM inspection reads files as raw bytes.
"""

from __future__ import annotations

import argparse
import re
import sqlite3
import sys
from dataclasses import dataclass, field
from pathlib import Path
from typing import Optional, Sequence, Union


READ_ENCODING = "utf-8-sig"
WRITE_ENCODING = "utf-8"

EXIT_OK = 0
EXIT_CHECK_FAILED = 1
EXIT_USAGE = 2

UTF8_BOM = b"\xef\xbb\xbf"
REQUIRED_TABLES = ("sources", "documents", "snapshots")
SKIP_DIR_NAMES = frozenset(
    {
        ".venv",
        "__pycache__",
        ".git",
        ".hg",
        ".svn",
        ".pytest_cache",
        ".mypy_cache",
        ".ruff_cache",
        ".tox",
        ".nox",
        ".cache",
        ".next",
        "node_modules",
        "dist",
        "build",
        "coverage",
        "target",
    }
)

UTF8_SIG_LITERAL_RE = re.compile(r"""encoding\s*=\s*(['"])utf-8-sig\1""")
UTF8_WRITE_LITERAL_RE = re.compile(r"""encoding\s*=\s*(['"])utf-8\1""")

PathLike = Union[str, Path]


@dataclass
class HealthcheckResult:
    """Outcome of a healthcheck scan."""

    ok: bool
    issues: list[str] = field(default_factory=list)
    test_files: int = 0
    bat_files: int = 0
    script_files: int = 0
    tables_checked: int = 0
    dirty_routes: int = 0
    ledger_scanned: bool = False


def read_text(path: PathLike) -> str:
    """Read a text file with encoding="utf-8-sig" (BOM-tolerant)."""
    with open(path, "r", encoding="utf-8-sig") as handle:
        return handle.read()


def write_text(path: PathLike, content: str) -> None:
    """Write a text file with encoding="utf-8"."""
    destination = Path(path)
    destination.parent.mkdir(parents=True, exist_ok=True)
    with open(destination, "w", encoding="utf-8") as handle:
        handle.write(content)


def byte_locator(data: bytes, offset: int) -> tuple[int, int, int]:
    """Return (byte_offset, line, column) for offset. Line and column are 1-based."""
    if offset < 0:
        offset = 0
    if offset > len(data):
        offset = len(data)
    line_start = 0
    line = 1
    for index, value in enumerate(data[:offset]):
        if value == 0x0A:
            line += 1
            line_start = index + 1
    column = offset - line_start + 1
    return offset, line, column


def format_locator(path: PathLike, offset: int, line: int, column: int) -> str:
    return "{0} (byte_offset={1} line={2} column={3})".format(
        path, offset, line, column
    )


def check_ascii_no_bom(path: PathLike) -> list[str]:
    """Return issues if the file has a UTF-8 BOM or any non-ASCII byte."""
    destination = Path(path)
    data = destination.read_bytes()
    issues: list[str] = []
    if data.startswith(UTF8_BOM):
        offset, line, column = byte_locator(data, 0)
        issues.append(
            "ERROR: illegal UTF-8 BOM in {0}".format(
                format_locator(destination, offset, line, column)
            )
        )
        return issues
    for index, value in enumerate(data):
        if value > 127:
            offset, line, column = byte_locator(data, index)
            issues.append(
                "ERROR: non-ASCII byte in {0}".format(
                    format_locator(destination, offset, line, column)
                )
            )
            break
    return issues


def check_script_encodings(path: PathLike) -> list[str]:
    """Return issues if a giie_*.py file lacks required encoding literals."""
    destination = Path(path)
    issues: list[str] = []
    try:
        text = read_text(destination)
    except UnicodeDecodeError as exc:
        issues.append(
            "ERROR: unreadable Python source (not UTF-8) in {0}: {1}".format(
                destination, exc
            )
        )
        return issues
    if UTF8_SIG_LITERAL_RE.search(text) is None:
        issues.append(
            'ERROR: missing encoding="utf-8-sig" in {0}'.format(destination)
        )
    if UTF8_WRITE_LITERAL_RE.search(text) is None:
        issues.append(
            'ERROR: missing encoding="utf-8" in {0}'.format(destination)
        )
    return issues


def _is_skipped_dir(path: Path) -> bool:
    return path.name in SKIP_DIR_NAMES


def collect_test_files(root: PathLike) -> list[Path]:
    """Return <root>/tests/test_giie_*.py (non-recursive, skips tool caches)."""
    tests_dir = Path(root) / "tests"
    if not tests_dir.is_dir() or _is_skipped_dir(tests_dir):
        return []
    found = sorted(
        path
        for path in tests_dir.glob("test_giie_*.py")
        if path.is_file()
    )
    return found


def collect_bat_files(root: PathLike) -> list[Path]:
    """Return *.bat at the repo root only (not nested vendor bats)."""
    base = Path(root)
    if not base.is_dir():
        return []
    found = sorted(
        path
        for path in base.glob("*.bat")
        if path.is_file() and path.parent == base
    )
    return found


def collect_script_files(root: PathLike) -> list[Path]:
    """Return <root>/scripts/giie_*.py (non-recursive, skips tool caches)."""
    scripts_dir = Path(root) / "scripts"
    if not scripts_dir.is_dir() or _is_skipped_dir(scripts_dir):
        return []
    found = sorted(
        path
        for path in scripts_dir.glob("giie_*.py")
        if path.is_file()
    )
    return found


def check_file_scans(root: PathLike) -> tuple[HealthcheckResult, list[str]]:
    """Scan test, bat, and script files. Returns a partial result and issues."""
    result = HealthcheckResult(ok=True)
    issues: list[str] = []
    test_files = collect_test_files(root)
    bat_files = collect_bat_files(root)
    script_files = collect_script_files(root)
    result.test_files = len(test_files)
    result.bat_files = len(bat_files)
    result.script_files = len(script_files)
    for path in test_files + bat_files:
        issues.extend(check_ascii_no_bom(path))
    for path in script_files:
        issues.extend(check_script_encodings(path))
    return result, issues


def _table_exists(connection: sqlite3.Connection, name: str) -> bool:
    row = connection.execute(
        "SELECT 1 FROM sqlite_master WHERE type = 'table' AND name = ?",
        (name,),
    ).fetchone()
    return row is not None


def is_empty_route(value: object) -> bool:
    """True when route is NULL or blank after strip (illegal dirty data)."""
    if value is None:
        return True
    return str(value).strip() == ""


def check_ledger(db_path: PathLike) -> tuple[int, list[str], int]:
    """Verify required tables and flag illegal empty routes.

    Returns (tables_checked, issues, dirty_route_count).
    """
    destination = Path(db_path)
    issues: list[str] = []
    connection = sqlite3.connect(destination)
    try:
        tables_checked = 0
        for name in REQUIRED_TABLES:
            if not _table_exists(connection, name):
                issues.append("ERROR: missing table: {0}".format(name))
            else:
                tables_checked += 1
        dirty = 0
        if _table_exists(connection, "documents"):
            rows = connection.execute(
                "SELECT document_id, route FROM documents"
            ).fetchall()
            for document_id, route in rows:
                if is_empty_route(route):
                    dirty += 1
                    issues.append(
                        "ERROR: illegal empty route: document_id={0}".format(
                            document_id
                        )
                    )
        return tables_checked, issues, dirty
    finally:
        connection.close()


def run_healthcheck(
    root: PathLike, db_path: Optional[PathLike] = None
) -> HealthcheckResult:
    """Run file scans and the optional ledger check. Library entry point."""
    base = Path(root)
    if not base.exists():
        raise FileNotFoundError("root path not found: {0}".format(base))
    if not base.is_dir():
        raise FileNotFoundError("root path is not a directory: {0}".format(base))
    result, issues = check_file_scans(base)
    if db_path is not None:
        ledger = Path(db_path)
        if not ledger.is_file():
            raise FileNotFoundError("SQLite ledger not found: {0}".format(ledger))
        result.ledger_scanned = True
        try:
            tables_checked, ledger_issues, dirty = check_ledger(ledger)
        except sqlite3.Error as exc:
            result.tables_checked = 0
            result.dirty_routes = 0
            issues.append("ERROR: ledger error: {0}".format(exc))
        else:
            result.tables_checked = tables_checked
            result.dirty_routes = dirty
            issues.extend(ledger_issues)
    result.issues = issues
    result.ok = not issues
    return result


def format_success(result: HealthcheckResult) -> str:
    """Short ASCII success summary."""
    if result.ledger_scanned:
        ledger_line = "ledger_tables: {0}\ndirty_routes: {1}\n".format(
            result.tables_checked, result.dirty_routes
        )
    else:
        ledger_line = "ledger_tables: skipped\n"
    return (
        "HEALTHCHECK OK\n"
        "tests: {0}\n"
        "bats: {1}\n"
        "scripts: {2}\n"
        "{3}".format(
            result.test_files,
            result.bat_files,
            result.script_files,
            ledger_line,
        )
    )


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        description=(
            "Scan a GIIE delivery tree for ASCII / encoding health "
            "and optionally validate a SQLite ledger."
        )
    )
    parser.add_argument(
        "--root",
        default=None,
        help="Repository root to scan (default: current working directory)",
    )
    parser.add_argument(
        "--db",
        default=None,
        help="Optional SQLite ledger to check for required tables and empty routes",
    )
    return parser


def main(argv: Optional[Sequence[str]] = None) -> int:
    parser = build_parser()
    args = parser.parse_args(list(argv) if argv is not None else None)
    root = Path(args.root) if args.root is not None else Path.cwd()
    try:
        result = run_healthcheck(root, args.db)
    except FileNotFoundError as exc:
        sys.stderr.write("ERROR: {0}\n".format(exc))
        sys.stderr.flush()
        return EXIT_USAGE
    except OSError as exc:
        sys.stderr.write("ERROR: {0}\n".format(exc))
        sys.stderr.flush()
        return EXIT_USAGE
    if result.issues:
        for issue in result.issues:
            text = issue if issue.startswith("ERROR:") else "ERROR: {0}".format(issue)
            sys.stderr.write(text + "\n")
        sys.stderr.flush()
        return EXIT_CHECK_FAILED
    sys.stdout.write(format_success(result))
    sys.stdout.flush()
    return EXIT_OK


__all__ = [
    "EXIT_CHECK_FAILED",
    "EXIT_OK",
    "EXIT_USAGE",
    "HealthcheckResult",
    "READ_ENCODING",
    "REQUIRED_TABLES",
    "SKIP_DIR_NAMES",
    "WRITE_ENCODING",
    "byte_locator",
    "check_ascii_no_bom",
    "check_ledger",
    "check_script_encodings",
    "collect_bat_files",
    "collect_script_files",
    "collect_test_files",
    "format_success",
    "is_empty_route",
    "main",
    "read_text",
    "run_healthcheck",
    "write_text",
]


if __name__ == "__main__":
    raise SystemExit(main())
