"""Tests for the GIIE Obsidian Map-of-Content (MOC) generator.

All characters in this file are ASCII. Tests use the tmp_path fixture
and cover wikilink format, YAML frontmatter counts, side-table status
override, missing-card reminders, empty-ledger safety, card immutability,
default and custom output paths, utf-8-sig / utf-8 encoding, and CLI
exit codes. Chinese MOC headings are asserted only via \\uXXXX escapes.
"""

from __future__ import annotations

import os
import re
import sqlite3
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts"))

from giie_human_gate import approve, card_filename, reject  # noqa: E402
from giie_obsidian_moc import (  # noqa: E402
    DEFAULT_MOC_FILENAME,
    READ_ENCODING,
    ROUTE_R1,
    ROUTE_R2,
    ROUTE_R3,
    ROUTE_R4,
    SECTION_BY_ROUTE,
    SECTION_BY_STATUS,
    SECTION_MISSING_CARDS,
    STATUS_APPROVED,
    STATUS_NOT_REQUIRED,
    STATUS_PENDING_HUMAN,
    STATUS_REJECTED,
    WRITE_ENCODING,
    build_moc,
    card_stem,
    collect_index,
    default_moc_path,
    format_wikilink,
    main,
    read_text,
    resolve_title,
    write_moc,
    write_text,
)
from giie_v2_engine import GIIEV2Engine, MaturityState, VALIDATED_STATES  # noqa: E402

MOC_PATH = ROOT / "scripts" / "giie_obsidian_moc.py"
TEST_PATH = Path(__file__).resolve()

HEADING_BY_STATUS = "\u6309\u5ba1\u6279\u72b6\u6001\u5206\u7ec4"
HEADING_BY_ROUTE = "\u6309\u5546\u4e1a\u8def\u7531\u5206\u7ec4"
HEADING_MISSING = "\u7f3a\u5361\u63d0\u9192"
LABEL_PENDING = "PENDING_HUMAN\uff08\u5f85\u62cd\u677f\uff09"
LABEL_APPROVED = "APPROVED\uff08\u5df2\u7b7e\u53d1\uff09"
LABEL_NOT_REQUIRED = "NOT_REQUIRED\uff08\u514d\u5ba1\u5b58\u6863\uff09"
LABEL_REJECTED = "REJECTED\uff08\u5df2\u9a73\u56de\uff09"

YAML_RE = re.compile(
    r"^---\n"
    r"type: giie-moc\n"
    r"total_cards: (\d+)\n"
    r"approved_count: (\d+)\n"
    r"pending_count: (\d+)\n"
    r"rejected_count: (\d+)\n"
    r"---\n",
    re.MULTILINE,
)


def _walk_to(engine: GIIEV2Engine, document_id: str, target: MaturityState) -> None:
    engine.transition_maturity(document_id, MaturityState.UNVERIFIED)
    if target == MaturityState.UNVERIFIED:
        return
    engine.transition_maturity(document_id, MaturityState.PARTIALLY_VERIFIED)
    if target == MaturityState.PARTIALLY_VERIFIED:
        return
    engine.transition_maturity(document_id, MaturityState.VERIFIED)


def _add_item(
    engine: GIIEV2Engine,
    *,
    document_id: str,
    title: str,
    url: str,
    score: int,
    confidence: str,
    content: str = "Body text",
    features: object = None,
    maturity: MaturityState = MaturityState.VERIFIED,
) -> None:
    if features is None:
        features = {"product_name": title, "source_ids": []}
    engine.ingest(
        url=url,
        title=title,
        content=content,
        publisher="Example Labs",
        source_title=(title or document_id) + " source",
        document_id=document_id,
        canonical_url=url,
        features=features,
    )
    engine.score_and_route(document_id, score, confidence)
    _walk_to(engine, document_id, maturity)


def _seed_workspace(tmp_path: Path) -> tuple[Path, Path]:
    """Build a tiny synthetic ledger plus a partial cards directory.

    Cards are written for every validated document except DOC-MISSING.
    """
    engine = GIIEV2Engine()
    _add_item(
        engine,
        document_id="DOC-R1-HIGH",
        title="High weapon upgrade",
        url="https://example.com/r1-high",
        score=95,
        confidence="A",
    )
    _add_item(
        engine,
        document_id="DOC-R1-LOW",
        title="Lower weapon upgrade",
        url="https://example.com/r1-low",
        score=80,
        confidence="B",
    )
    _add_item(
        engine,
        document_id="DOC-R1-TIE-B",
        title="Tied score bravo",
        url="https://example.com/r1-tie-b",
        score=80,
        confidence="A",
    )
    _add_item(
        engine,
        document_id="DOC-R2",
        title="Partner validation case",
        url="https://example.com/r2",
        score=70,
        confidence="B",
    )
    _add_item(
        engine,
        document_id="DOC-R3",
        title="Intel product case",
        url="https://example.com/r3",
        score=40,
        confidence="D",
    )
    _add_item(
        engine,
        document_id="DOC-R4",
        title="Archive watch case",
        url="https://example.com/r4",
        score=10,
        confidence="D",
    )
    _add_item(
        engine,
        document_id="DOC-EMPTY-TITLE",
        title="",
        url="https://example.com/empty-title",
        score=55,
        confidence="C",
        features={"product_name": "Snapshot product name", "source_ids": []},
    )
    _add_item(
        engine,
        document_id="DOC-BLANK",
        title="",
        url="https://example.com/blank",
        score=36,
        confidence="D",
        features={"source_ids": []},
    )
    db_path = tmp_path / "ledger.sqlite"
    cards_dir = tmp_path / "cards"
    engine.export_to_sqlite(db_path)
    engine.export_markdown_cards(cards_dir)

    missing_engine = GIIEV2Engine()
    _add_item(
        missing_engine,
        document_id="DOC-MISSING",
        title="Missing card case",
        url="https://example.com/missing",
        score=65,
        confidence="B",
    )
    missing_engine.export_to_sqlite(db_path)

    approve(db_path, "DOC-R1-HIGH")
    reject(db_path, "DOC-R3")
    return db_path, cards_dir


def _reset_documents_status(
    db_path: Path, document_ids: list[str], status: str
) -> None:
    connection = sqlite3.connect(db_path)
    try:
        for document_id in document_ids:
            connection.execute(
                "UPDATE documents SET approval_status = ? WHERE document_id = ?",
                (status, document_id),
            )
        connection.commit()
    finally:
        connection.close()


def _parse_yaml_counts(text: str) -> tuple[int, int, int, int]:
    match = YAML_RE.search(text)
    assert match is not None, "YAML frontmatter not found"
    return tuple(int(value) for value in match.groups())  # type: ignore[return-value]


def _section_items(text: str, heading: str) -> list[str]:
    """Return bullet lines under a ### heading until the next heading."""
    pattern = re.compile(
        r"^### " + re.escape(heading) + r"\n+(.*?)(?=^### |^## |\Z)",
        re.MULTILINE | re.DOTALL,
    )
    match = pattern.search(text)
    if match is None:
        return []
    body = match.group(1).strip()
    if not body:
        return []
    return [line[2:] for line in body.splitlines() if line.startswith("- ")]


def test_wikilink_format_uses_card_filename_stem(tmp_path: Path) -> None:
    db_path, cards_dir = _seed_workspace(tmp_path)
    path = write_moc(db_path, cards_dir)
    text = read_text(path)
    stem = card_stem("DOC-R1-HIGH")
    assert stem == Path(card_filename("DOC-R1-HIGH")).stem
    expected = "[[{0}|High weapon upgrade]]".format(stem)
    assert expected in text
    assert format_wikilink(stem, "High weapon upgrade") == expected
    # Title fallback and empty-title rule.
    empty_stem = card_stem("DOC-EMPTY-TITLE")
    assert "[[{0}|Snapshot product name]]".format(empty_stem) in text
    blank_stem = card_stem("DOC-BLANK")
    assert "[[{0}]]".format(blank_stem) in text
    assert "[[{0}|{0}]]".format(blank_stem) not in text
    assert resolve_title("", "Snapshot product name") == "Snapshot product name"
    assert resolve_title("  ", "") == ""


def test_yaml_frontmatter_counts_and_side_table_override(tmp_path: Path) -> None:
    db_path, cards_dir = _seed_workspace(tmp_path)
    _reset_documents_status(
        db_path,
        ["DOC-R1-HIGH", "DOC-R3"],
        STATUS_PENDING_HUMAN,
    )
    index = collect_index(db_path, cards_dir)
    # Nine ledger documents; eight have cards (DOC-MISSING has none).
    assert index.total_cards == 8
    assert index.approved_count == 1
    assert index.rejected_count == 1
    # Pending: R1-LOW, R1-TIE-B, R2, EMPTY-TITLE, BLANK, MISSING (6).
    # R4 is NOT_REQUIRED and is not included in the three YAML fields.
    assert index.pending_count == 6
    high = next(item for item in index.entries if item.document_id == "DOC-R1-HIGH")
    rejected = next(item for item in index.entries if item.document_id == "DOC-R3")
    assert high.approval_status == STATUS_APPROVED
    assert high.decision_source == "side_table"
    assert rejected.approval_status == STATUS_REJECTED
    assert rejected.decision_source == "side_table"
    text = build_moc(index)
    total, approved, pending, rejected_count = _parse_yaml_counts(text)
    assert (total, approved, pending, rejected_count) == (8, 1, 6, 1)
    assert "approved_count" in text
    assert STATUS_NOT_REQUIRED not in text.split("---")[1]


def test_status_and_route_groups_sort_and_omit_unknown(tmp_path: Path) -> None:
    db_path, cards_dir = _seed_workspace(tmp_path)
    _reset_documents_status(
        db_path,
        ["DOC-R1-HIGH", "DOC-R3"],
        STATUS_PENDING_HUMAN,
    )
    text = read_text(write_moc(db_path, cards_dir))
    assert "## " + HEADING_BY_STATUS in text
    assert SECTION_BY_STATUS == HEADING_BY_STATUS
    assert "## " + HEADING_BY_ROUTE in text
    assert SECTION_BY_ROUTE == HEADING_BY_ROUTE
    assert LABEL_PENDING in text
    assert LABEL_APPROVED in text
    assert LABEL_NOT_REQUIRED in text
    assert LABEL_REJECTED in text

    pending_items = _section_items(text, LABEL_PENDING)
    # Score desc, then document_id asc. 80-score ties: DOC-R1-LOW, DOC-R1-TIE-B.
    pending_stems = [item[2:].split("|", 1)[0].rstrip("]") for item in pending_items]
    # All pending-with-card: R1-LOW(80), R1-TIE-B(80), R2(70), EMPTY(55), BLANK(36)
    assert pending_stems == [
        card_stem("DOC-R1-LOW"),
        card_stem("DOC-R1-TIE-B"),
        card_stem("DOC-R2"),
        card_stem("DOC-EMPTY-TITLE"),
        card_stem("DOC-BLANK"),
    ]
    approved_items = _section_items(text, LABEL_APPROVED)
    assert approved_items == [
        "[[{0}|High weapon upgrade]]".format(card_stem("DOC-R1-HIGH"))
    ]
    rejected_items = _section_items(text, LABEL_REJECTED)
    assert rejected_items == [
        "[[{0}|Intel product case]]".format(card_stem("DOC-R3"))
    ]
    r4_items = _section_items(text, LABEL_NOT_REQUIRED)
    assert r4_items == [
        "[[{0}|Archive watch case]]".format(card_stem("DOC-R4"))
    ]

    r1_items = _section_items(text, ROUTE_R1)
    assert [item[2:].split("|", 1)[0] for item in r1_items] == [
        card_stem("DOC-R1-HIGH"),
        card_stem("DOC-R1-LOW"),
        card_stem("DOC-R1-TIE-B"),
    ]
    # Unknown / blank routes are omitted from the four named groups.
    connection = sqlite3.connect(db_path)
    try:
        connection.execute(
            "UPDATE documents SET route = ? WHERE document_id = ?",
            ("R9_UNKNOWN", "DOC-BLANK"),
        )
        connection.commit()
    finally:
        connection.close()
    refreshed = read_text(write_moc(db_path, cards_dir))
    assert "R9_UNKNOWN" not in refreshed
    for route in (ROUTE_R1, ROUTE_R2, ROUTE_R3, ROUTE_R4):
        assert "[[{0}]]".format(card_stem("DOC-BLANK")) not in "\n".join(
            _section_items(refreshed, route)
        )


def test_missing_card_reminder_and_moc_not_treated_as_card(
    tmp_path: Path,
) -> None:
    db_path, cards_dir = _seed_workspace(tmp_path)
    leftover = cards_dir / DEFAULT_MOC_FILENAME
    write_text(leftover, "stale moc that must not be indexed as a card\n")
    notes = cards_dir / "notes.md"
    write_text(notes, "unrelated markdown file\n")
    # SIGNAL / UNVERIFIED rows must not appear in the reminder.
    connection = sqlite3.connect(db_path)
    try:
        connection.execute(
            """
            INSERT INTO documents (
                document_id, source_id, title, canonical_url, maturity_state,
                commercial_score, evidence_confidence, route, approval_status,
                created_at, updated_at
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            """,
            (
                "DOC-SIGNAL",
                "SRC-IGNORE",
                "Loose signal row",
                "https://example.com/signal",
                MaturityState.SIGNAL.value,
                None,
                None,
                None,
                None,
                "2026-01-01T00:00:00Z",
                "2026-01-01T00:00:00Z",
            ),
        )
        connection.execute(
            """
            INSERT INTO documents (
                document_id, source_id, title, canonical_url, maturity_state,
                commercial_score, evidence_confidence, route, approval_status,
                created_at, updated_at
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            """,
            (
                "DOC-UNVERIFIED",
                "SRC-IGNORE",
                "Unverified row",
                "https://example.com/unverified",
                MaturityState.UNVERIFIED.value,
                90,
                "A",
                ROUTE_R1,
                STATUS_PENDING_HUMAN,
                "2026-01-01T00:00:00Z",
                "2026-01-01T00:00:00Z",
            ),
        )
        connection.commit()
    finally:
        connection.close()

    path = write_moc(db_path, cards_dir)
    text = read_text(path)
    assert "## " + HEADING_MISSING in text
    assert SECTION_MISSING_CARDS == HEADING_MISSING
    reminder = _missing_section(text)
    assert "DOC-MISSING - Missing card case" in reminder
    assert "[[" not in reminder
    assert "DOC-R1-HIGH" not in reminder
    assert "DOC-SIGNAL" not in reminder
    assert "DOC-UNVERIFIED" not in reminder
    assert MaturityState.SIGNAL.value not in VALIDATED_STATES
    assert MaturityState.UNVERIFIED.value not in VALIDATED_STATES
    assert MaturityState.PARTIALLY_VERIFIED.value in VALIDATED_STATES
    # total_cards ignores the leftover MOC and the unrelated notes.md.
    total, _approved, _pending, _rejected = _parse_yaml_counts(text)
    assert total == 8
    assert "[[_GIIE_INDEX_MOC" not in text
    assert "[[notes" not in text


def _missing_section(text: str) -> str:
    parts = text.split("## " + HEADING_MISSING, 1)
    assert len(parts) == 2
    return parts[1]


def test_empty_ledger_and_empty_cards_dir_writes_valid_moc(tmp_path: Path) -> None:
    engine = GIIEV2Engine()
    db_path = tmp_path / "empty.sqlite"
    engine.export_to_sqlite(db_path)
    cards_dir = tmp_path / "empty-cards"
    cards_dir.mkdir()
    path = write_moc(db_path, cards_dir)
    assert path == default_moc_path(cards_dir)
    text = read_text(path)
    total, approved, pending, rejected = _parse_yaml_counts(text)
    assert (total, approved, pending, rejected) == (0, 0, 0, 0)
    assert "## " + HEADING_BY_STATUS in text
    assert "## " + HEADING_BY_ROUTE in text
    assert "## " + HEADING_MISSING in text
    assert _section_items(text, LABEL_PENDING) == []
    assert "[[" not in text
    code = main(["--db", str(db_path), "--cards-dir", str(cards_dir)])
    assert code == 0


def test_existing_cards_are_not_modified(tmp_path: Path) -> None:
    db_path, cards_dir = _seed_workspace(tmp_path)
    tracked: list[tuple[Path, bytes, int]] = []
    for path in sorted(cards_dir.glob("*.md")):
        raw = path.read_bytes()
        os.utime(path, (1_700_000_000, 1_700_000_000))
        tracked.append((path, raw, int(path.stat().st_mtime)))
    write_moc(db_path, cards_dir)
    for path, raw, mtime in tracked:
        assert path.read_bytes() == raw
        assert int(path.stat().st_mtime) == mtime


def test_cli_default_and_custom_output_paths(tmp_path: Path) -> None:
    db_path, cards_dir = _seed_workspace(tmp_path)
    completed = subprocess.run(
        [
            sys.executable,
            str(MOC_PATH),
            "--db",
            str(db_path),
            "--cards-dir",
            str(cards_dir),
        ],
        cwd=str(tmp_path),
        check=False,
        capture_output=True,
        text=True,
    )
    assert completed.returncode == 0
    default_path = cards_dir / DEFAULT_MOC_FILENAME
    assert default_path.is_file()
    assert "moc:" in completed.stdout
    assert default_path.name in completed.stdout or str(default_path) in completed.stdout
    assert not default_path.read_bytes().startswith(b"\xef\xbb\xbf")

    custom = tmp_path / "out" / "custom_index.md"
    custom_run = subprocess.run(
        [
            sys.executable,
            str(MOC_PATH),
            "--db",
            str(db_path),
            "--cards-dir",
            str(cards_dir),
            "--output",
            str(custom),
        ],
        cwd=str(tmp_path),
        check=False,
        capture_output=True,
        text=True,
    )
    assert custom_run.returncode == 0
    assert custom.is_file()
    assert "type: giie-moc" in read_text(custom)
    # Creating a custom output must not require rewriting individual cards.


def test_encoding_utf8_no_bom_and_this_file_is_ascii(tmp_path: Path) -> None:
    assert READ_ENCODING == "utf-8-sig"
    assert WRITE_ENCODING == "utf-8"
    db_path, cards_dir = _seed_workspace(tmp_path)
    path = write_moc(db_path, cards_dir)
    raw = path.read_bytes()
    assert not raw.startswith(b"\xef\xbb\xbf")
    decoded = raw.decode("utf-8")
    assert decoded == read_text(path)
    assert HEADING_BY_STATUS in decoded
    with open(TEST_PATH, "r", encoding="utf-8-sig") as handle:
        source = handle.read()
    source.encode("ascii")
    assert not TEST_PATH.read_bytes().startswith(b"\xef\xbb\xbf")


def test_script_declares_required_encodings() -> None:
    with open(MOC_PATH, "r", encoding="utf-8-sig") as handle:
        source = handle.read()
    assert 'encoding="utf-8-sig"' in source
    assert 'encoding="utf-8"' in source
    for line in source.splitlines():
        stripped = line.strip()
        if stripped.startswith("#"):
            continue
        if "open(" not in stripped:
            continue
        if "sqlite3.connect" in stripped:
            continue
        assert "encoding=" in stripped, stripped


def test_missing_db_and_cards_dir_exit_2(tmp_path: Path) -> None:
    db_path, cards_dir = _seed_workspace(tmp_path)
    missing_db = subprocess.run(
        [
            sys.executable,
            str(MOC_PATH),
            "--db",
            str(tmp_path / "no-such.sqlite"),
            "--cards-dir",
            str(cards_dir),
        ],
        cwd=str(tmp_path),
        check=False,
        capture_output=True,
        text=True,
    )
    assert missing_db.returncode == 2
    assert "ERROR:" in missing_db.stderr
    assert "not found" in missing_db.stderr.lower()

    missing_dir = tmp_path / "no-cards-dir"
    missing_cards = subprocess.run(
        [
            sys.executable,
            str(MOC_PATH),
            "--db",
            str(db_path),
            "--cards-dir",
            str(missing_dir),
        ],
        cwd=str(tmp_path),
        check=False,
        capture_output=True,
        text=True,
    )
    assert missing_cards.returncode == 2
    assert "ERROR:" in missing_cards.stderr
    assert "not found" in missing_cards.stderr.lower()
    assert not missing_dir.exists()

    # A custom --output parent may be created, but a missing cards-dir still
    # fails first and must not invent a cards tree.
    custom = tmp_path / "elsewhere" / "index.md"
    missing_cards_custom = subprocess.run(
        [
            sys.executable,
            str(MOC_PATH),
            "--db",
            str(db_path),
            "--cards-dir",
            str(missing_dir),
            "--output",
            str(custom),
        ],
        cwd=str(tmp_path),
        check=False,
        capture_output=True,
        text=True,
    )
    assert missing_cards_custom.returncode == 2
    assert not missing_dir.exists()
    assert not custom.exists()

    code = main(
        [
            "--db",
            str(tmp_path / "still-missing.sqlite"),
            "--cards-dir",
            str(cards_dir),
        ]
    )
    assert code == 2


def test_missing_side_table_falls_back_to_documents(tmp_path: Path) -> None:
    engine = GIIEV2Engine()
    _add_item(
        engine,
        document_id="DOC-APPROVED",
        title="Manual approved",
        url="https://example.com/approved",
        score=95,
        confidence="A",
    )
    _add_item(
        engine,
        document_id="DOC-PENDING",
        title="Manual pending",
        url="https://example.com/pending",
        score=70,
        confidence="B",
    )
    db_path = tmp_path / "no-side-table.sqlite"
    cards_dir = tmp_path / "no-side-cards"
    engine.export_to_sqlite(db_path)
    engine.export_markdown_cards(cards_dir)
    connection = sqlite3.connect(db_path)
    try:
        names = {
            row[0]
            for row in connection.execute(
                "SELECT name FROM sqlite_master WHERE type = 'table'"
            )
        }
        assert "human_gate_decisions" not in names
        connection.execute(
            "UPDATE documents SET approval_status = ? WHERE document_id = ?",
            (STATUS_APPROVED, "DOC-APPROVED"),
        )
        connection.commit()
    finally:
        connection.close()
    index = collect_index(db_path, cards_dir)
    assert index.approved_count == 1
    assert index.pending_count == 1
    assert index.rejected_count == 0
    approved = next(item for item in index.entries if item.document_id == "DOC-APPROVED")
    assert approved.approval_status == STATUS_APPROVED
    assert approved.decision_source == "documents"


def test_this_file_is_pure_ascii() -> None:
    with open(TEST_PATH, "r", encoding="utf-8-sig") as handle:
        text = handle.read()
    text.encode("ascii")
