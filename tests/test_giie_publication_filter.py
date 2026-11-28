"""Tests for the GIIE publication post-filter.

All characters in this file are ASCII. Tests use the tmp_path fixture and
cover default vs --only-approved filtering, orphan source cleanup, side
table precedence, utf-8-sig / utf-8 encoding, and CLI exit codes.
"""

from __future__ import annotations

import json
import sqlite3
import subprocess
import sys
from pathlib import Path
from typing import Any, Mapping, Optional, Sequence

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts"))

from giie_human_gate import approve, reject  # noqa: E402
from giie_publication_filter import (  # noqa: E402
    READ_ENCODING,
    ROUTE_R4,
    STATUS_APPROVED,
    STATUS_NOT_REQUIRED,
    STATUS_PENDING_HUMAN,
    STATUS_REJECTED,
    WRITE_ENCODING,
    filter_publication,
    load_approval_index,
    load_publication_json,
    main,
    read_text,
    write_filtered_json,
    write_text,
)
from giie_v2_engine import GIIEV2Engine, MaturityState  # noqa: E402

FILTER_PATH = ROOT / "scripts" / "giie_publication_filter.py"
TEST_PATH = Path(__file__).resolve()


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
    source_id: Optional[str] = None,
    content: str = "Body text",
    features: object = None,
) -> None:
    if features is None:
        features = {"product_name": title, "source_ids": []}
    engine.ingest(
        url=url,
        title=title,
        content=content,
        publisher="Example Labs",
        source_title=title + " source",
        source_id=source_id,
        document_id=document_id,
        canonical_url=url,
        features=features,
    )
    engine.score_and_route(document_id, score, confidence)
    _walk_to_verified(engine, document_id)


def _seed_ledger(tmp_path: Path) -> Path:
    """Build a tiny synthetic ledger with approved, pending, R4, and rejected rows."""
    engine = GIIEV2Engine()
    _add_item(
        engine,
        document_id="DOC-APPROVED",
        title="Approved weapon upgrade",
        url="https://example.com/approved",
        score=95,
        confidence="A",
        source_id="SRC-APPROVED",
    )
    _add_item(
        engine,
        document_id="DOC-PENDING",
        title="Pending validation case",
        url="https://example.com/pending",
        score=70,
        confidence="B",
        source_id="SRC-PENDING",
    )
    _add_item(
        engine,
        document_id="DOC-R4",
        title="Archive watch case",
        url="https://example.com/r4",
        score=10,
        confidence="D",
        source_id="SRC-R4",
    )
    _add_item(
        engine,
        document_id="DOC-REJECTED",
        title="Rejected intel product",
        url="https://example.com/rejected",
        score=40,
        confidence="D",
        source_id="SRC-REJECTED",
    )
    _add_item(
        engine,
        document_id="DOC-SHARED",
        title="Shared source approved case",
        url="https://example.com/shared",
        score=80,
        confidence="B",
        source_id="SRC-SHARED",
    )
    db_path = tmp_path / "ledger.sqlite"
    engine.export_to_sqlite(db_path)
    approve(db_path, "DOC-APPROVED")
    approve(db_path, "DOC-SHARED")
    reject(db_path, "DOC-REJECTED")
    return db_path


def _event(event_id: str, source_ref: str, title: str) -> dict[str, Any]:
    return {
        "event_id": event_id,
        "title": title,
        "title_en": "",
        "date_range": "",
        "district": "",
        "highlight": "",
        "category": "",
        "admission": "",
        "season": "",
        "source_ref": source_ref,
        "domain_priority": "P1_CULTURE_TOURISM",
        "image": "",
        "media_status": "",
        "ai_visual_label": "",
        "ai_visual": False,
    }


def _source(source_id: str, name: Optional[str] = None) -> dict[str, Any]:
    return {
        "source_id": source_id,
        "name": name or source_id,
        "url": "https://example.com/{0}".format(source_id.lower()),
        "quote": "quote for {0}".format(source_id),
        "kind": "web",
        "locator": "",
    }


def _meta() -> dict[str, Any]:
    return {
        "publication_id": "AASDS-001-GIIE-INTEL",
        "title": "Synthetic publication",
        "brand_code": "AASDS-001",
        "edition": "GIIE V2.0",
        "cover_image": "",
        "subtitle": "keep this subtitle",
    }


def _publication(
    events: Sequence[Mapping[str, Any]],
    sources: Sequence[Mapping[str, Any]],
) -> dict[str, Any]:
    return {
        "publication_meta": _meta(),
        "sources": [dict(item) for item in sources],
        "events": [dict(item) for item in events],
    }


def _standard_publication() -> dict[str, Any]:
    return _publication(
        [
            _event("DOC-APPROVED", "SRC-APPROVED", "Approved weapon upgrade"),
            _event("DOC-PENDING", "SRC-PENDING", "Pending validation case"),
            _event("DOC-R4", "SRC-R4", "Archive watch case"),
            _event("DOC-REJECTED", "SRC-REJECTED", "Rejected intel product"),
            _event("DOC-SHARED", "SRC-SHARED", "Shared source approved case"),
        ],
        [
            _source("SRC-APPROVED"),
            _source("SRC-PENDING"),
            _source("SRC-R4"),
            _source("SRC-REJECTED"),
            _source("SRC-SHARED"),
            _source("SRC-ORPHAN"),
        ],
    )


def _event_ids(payload: Mapping[str, Any]) -> list[str]:
    return [item["event_id"] for item in payload["events"]]


def _source_ids(payload: Mapping[str, Any]) -> list[str]:
    return [item["source_id"] for item in payload["sources"]]


def _document_status(db_path: Path, document_id: str) -> str:
    connection = sqlite3.connect(db_path)
    try:
        row = connection.execute(
            "SELECT approval_status FROM documents WHERE document_id = ?",
            (document_id,),
        ).fetchone()
    finally:
        connection.close()
    assert row is not None
    return row[0]


def _reset_documents_status(
    db_path: Path,
    document_ids: Sequence[str],
    status: str = STATUS_PENDING_HUMAN,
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


def _write_json(path: Path, payload: Mapping[str, Any], *, bom: bool = False) -> Path:
    text = json.dumps(payload, ensure_ascii=False, indent=2) + "\n"
    encoding = "utf-8-sig" if bom else "utf-8"
    with open(path, "w", encoding=encoding) as handle:
        handle.write(text)
    return path


class TestDefaultMode:
    def test_default_drops_rejected_and_orphan_sources(self, tmp_path: Path) -> None:
        db_path = _seed_ledger(tmp_path)
        payload = _standard_publication()
        filtered = filter_publication(payload, db_path)
        assert _event_ids(filtered) == [
            "DOC-APPROVED",
            "DOC-PENDING",
            "DOC-R4",
            "DOC-SHARED",
        ]
        assert _source_ids(filtered) == [
            "SRC-APPROVED",
            "SRC-PENDING",
            "SRC-R4",
            "SRC-SHARED",
        ]
        assert "SRC-REJECTED" not in _source_ids(filtered)
        assert "SRC-ORPHAN" not in _source_ids(filtered)
        kept_shared = [
            item for item in filtered["sources"] if item["source_id"] == "SRC-SHARED"
        ][0]
        assert kept_shared == payload["sources"][4]
        assert filtered["publication_meta"] == payload["publication_meta"]
        index = load_approval_index(db_path)
        assert index["DOC-R4"]["route"] == ROUTE_R4
        assert index["DOC-R4"]["approval_status"] == STATUS_NOT_REQUIRED

    def test_missing_ledger_event_kept_in_default_mode(self, tmp_path: Path) -> None:
        db_path = _seed_ledger(tmp_path)
        payload = _publication(
            [_event("DOC-UNKNOWN", "SRC-UNKNOWN", "Unknown event")],
            [_source("SRC-UNKNOWN")],
        )
        filtered = filter_publication(payload, db_path, only_approved=False)
        assert _event_ids(filtered) == ["DOC-UNKNOWN"]
        assert _source_ids(filtered) == ["SRC-UNKNOWN"]


class TestStrictMode:
    def test_only_approved_keeps_approved_and_r4(self, tmp_path: Path) -> None:
        db_path = _seed_ledger(tmp_path)
        payload = _standard_publication()
        filtered = filter_publication(payload, db_path, only_approved=True)
        assert _event_ids(filtered) == ["DOC-APPROVED", "DOC-R4", "DOC-SHARED"]
        assert _source_ids(filtered) == ["SRC-APPROVED", "SRC-R4", "SRC-SHARED"]
        assert "DOC-PENDING" not in _event_ids(filtered)
        assert "DOC-REJECTED" not in _event_ids(filtered)
        assert "SRC-PENDING" not in _source_ids(filtered)
        assert "SRC-REJECTED" not in _source_ids(filtered)
        assert filtered["publication_meta"] == payload["publication_meta"]

    def test_missing_ledger_event_dropped_in_strict_mode(self, tmp_path: Path) -> None:
        db_path = _seed_ledger(tmp_path)
        payload = _publication(
            [
                _event("DOC-APPROVED", "SRC-APPROVED", "Approved weapon upgrade"),
                _event("DOC-UNKNOWN", "SRC-UNKNOWN", "Unknown event"),
            ],
            [_source("SRC-APPROVED"), _source("SRC-UNKNOWN")],
        )
        filtered = filter_publication(payload, db_path, only_approved=True)
        assert _event_ids(filtered) == ["DOC-APPROVED"]
        assert _source_ids(filtered) == ["SRC-APPROVED"]


class TestSideTablePrecedence:
    def test_side_table_wins_when_documents_reset_to_pending(
        self, tmp_path: Path
    ) -> None:
        db_path = _seed_ledger(tmp_path)
        _reset_documents_status(
            db_path,
            ["DOC-APPROVED", "DOC-REJECTED", "DOC-SHARED"],
            STATUS_PENDING_HUMAN,
        )
        assert _document_status(db_path, "DOC-APPROVED") == STATUS_PENDING_HUMAN
        assert _document_status(db_path, "DOC-REJECTED") == STATUS_PENDING_HUMAN
        payload = _standard_publication()
        defaulted = filter_publication(payload, db_path)
        assert _event_ids(defaulted) == [
            "DOC-APPROVED",
            "DOC-PENDING",
            "DOC-R4",
            "DOC-SHARED",
        ]
        assert "DOC-REJECTED" not in _event_ids(defaulted)
        strict = filter_publication(payload, db_path, only_approved=True)
        assert _event_ids(strict) == ["DOC-APPROVED", "DOC-R4", "DOC-SHARED"]
        assert "DOC-PENDING" not in _event_ids(strict)
        index = load_approval_index(db_path)
        assert index["DOC-APPROVED"]["approval_status"] == STATUS_APPROVED
        assert index["DOC-APPROVED"]["decision_source"] == "side_table"
        assert index["DOC-REJECTED"]["approval_status"] == STATUS_REJECTED
        assert index["DOC-REJECTED"]["decision_source"] == "side_table"

    def test_rejected_former_r4_is_dropped_in_both_modes(self, tmp_path: Path) -> None:
        db_path = _seed_ledger(tmp_path)
        reject(db_path, "DOC-R4")
        payload = _publication(
            [_event("DOC-R4", "SRC-R4", "Archive watch case")],
            [_source("SRC-R4")],
        )
        defaulted = filter_publication(payload, db_path)
        strict = filter_publication(payload, db_path, only_approved=True)
        assert _event_ids(defaulted) == []
        assert _source_ids(defaulted) == []
        assert _event_ids(strict) == []
        assert _source_ids(strict) == []

    def test_missing_side_table_falls_back_to_documents(self, tmp_path: Path) -> None:
        engine = GIIEV2Engine()
        _add_item(
            engine,
            document_id="DOC-APPROVED",
            title="Manual approved",
            url="https://example.com/manual-approved",
            score=90,
            confidence="A",
            source_id="SRC-APPROVED",
        )
        _add_item(
            engine,
            document_id="DOC-REJECTED",
            title="Manual rejected",
            url="https://example.com/manual-rejected",
            score=40,
            confidence="D",
            source_id="SRC-REJECTED",
        )
        _add_item(
            engine,
            document_id="DOC-R4",
            title="Manual r4",
            url="https://example.com/manual-r4",
            score=10,
            confidence="D",
            source_id="SRC-R4",
        )
        db_path = tmp_path / "no-side-table.sqlite"
        engine.export_to_sqlite(db_path)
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
            connection.execute(
                "UPDATE documents SET approval_status = ? WHERE document_id = ?",
                (STATUS_REJECTED, "DOC-REJECTED"),
            )
            connection.commit()
        finally:
            connection.close()
        payload = _publication(
            [
                _event("DOC-APPROVED", "SRC-APPROVED", "Manual approved"),
                _event("DOC-REJECTED", "SRC-REJECTED", "Manual rejected"),
                _event("DOC-R4", "SRC-R4", "Manual r4"),
            ],
            [
                _source("SRC-APPROVED"),
                _source("SRC-REJECTED"),
                _source("SRC-R4"),
            ],
        )
        filtered = filter_publication(payload, db_path)
        assert _event_ids(filtered) == ["DOC-APPROVED", "DOC-R4"]
        assert _source_ids(filtered) == ["SRC-APPROVED", "SRC-R4"]


class TestEncodingAndWriteStyle:
    def test_read_utf8_sig_and_write_utf8_without_bom(self, tmp_path: Path) -> None:
        assert READ_ENCODING == "utf-8-sig"
        assert WRITE_ENCODING == "utf-8"
        db_path = _seed_ledger(tmp_path)
        payload = _publication(
            [_event("DOC-APPROVED", "SRC-APPROVED", "Approved weapon upgrade")],
            [_source("SRC-APPROVED")],
        )
        in_path = _write_json(tmp_path / "in.json", payload, bom=True)
        assert in_path.read_bytes().startswith(b"\xef\xbb\xbf")
        loaded = load_publication_json(in_path)
        assert loaded["publication_meta"]["title"] == "Synthetic publication"
        out_path = tmp_path / "out.json"
        filtered = filter_publication(loaded, db_path)
        write_filtered_json(filtered, out_path)
        raw = out_path.read_bytes()
        assert not raw.startswith(b"\xef\xbb\xbf")
        assert raw.endswith(b"\n")
        assert raw.decode("utf-8") == (
            json.dumps(filtered, ensure_ascii=False, indent=2) + "\n"
        )
        note = tmp_path / "note.txt"
        write_text(note, "hello filter")
        assert not note.read_bytes().startswith(b"\xef\xbb\xbf")
        bom_path = tmp_path / "bom.txt"
        with open(bom_path, "w", encoding="utf-8-sig") as handle:
            handle.write("bom payload")
        assert read_text(bom_path) == "bom payload"

    def test_filter_source_declares_required_encodings(self) -> None:
        with open(FILTER_PATH, "r", encoding="utf-8-sig") as handle:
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


class TestCli:
    def test_cli_only_approved_and_missing_file_errors(self, tmp_path: Path) -> None:
        db_path = _seed_ledger(tmp_path)
        payload = _standard_publication()
        in_path = _write_json(tmp_path / "in.json", payload)
        out_path = tmp_path / "filtered.json"
        completed = subprocess.run(
            [
                sys.executable,
                str(FILTER_PATH),
                "--db",
                str(db_path),
                "--in-json",
                str(in_path),
                "--out-json",
                str(out_path),
                "--only-approved",
            ],
            cwd=str(tmp_path),
            check=False,
            capture_output=True,
            text=True,
        )
        assert completed.returncode == 0
        assert "events: 3" in completed.stdout
        assert "sources: 3" in completed.stdout
        written = json.loads(out_path.read_text(encoding="utf-8-sig"))
        assert _event_ids(written) == ["DOC-APPROVED", "DOC-R4", "DOC-SHARED"]

        missing_db = subprocess.run(
            [
                sys.executable,
                str(FILTER_PATH),
                "--db",
                str(tmp_path / "no-such.sqlite"),
                "--in-json",
                str(in_path),
                "--out-json",
                str(tmp_path / "x.json"),
            ],
            cwd=str(tmp_path),
            check=False,
            capture_output=True,
            text=True,
        )
        assert missing_db.returncode == 2
        assert "not found" in missing_db.stderr.lower()

        missing_json = subprocess.run(
            [
                sys.executable,
                str(FILTER_PATH),
                "--db",
                str(db_path),
                "--in-json",
                str(tmp_path / "missing.json"),
                "--out-json",
                str(tmp_path / "y.json"),
            ],
            cwd=str(tmp_path),
            check=False,
            capture_output=True,
            text=True,
        )
        assert missing_json.returncode == 2
        assert "not found" in missing_json.stderr.lower()

        bad_path = tmp_path / "bad.json"
        bad_path.write_bytes(b"{not-json")
        bad_json = subprocess.run(
            [
                sys.executable,
                str(FILTER_PATH),
                "--db",
                str(db_path),
                "--in-json",
                str(bad_path),
                "--out-json",
                str(tmp_path / "z.json"),
            ],
            cwd=str(tmp_path),
            check=False,
            capture_output=True,
            text=True,
        )
        assert bad_json.returncode == 2
        assert "unreadable json" in bad_json.stderr.lower()

        code = main(
            [
                "--db",
                str(db_path),
                "--in-json",
                str(in_path),
                "--out-json",
                str(tmp_path / "via-main.json"),
            ]
        )
        assert code == 0
        via_main = load_publication_json(tmp_path / "via-main.json")
        assert "DOC-PENDING" in _event_ids(via_main)
        assert "DOC-REJECTED" not in _event_ids(via_main)


def test_this_file_is_pure_ascii() -> None:
    with open(TEST_PATH, "r", encoding="utf-8-sig") as handle:
        text = handle.read()
    text.encode("ascii")
