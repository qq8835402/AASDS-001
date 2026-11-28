"""Tests for the GIIE human approval gate and full publication launcher.

All characters in this file are ASCII. Tests use the tmp_path fixture and
cover pending-list sort, single and batch approve, reject intercept,
missing document_id errors, utf-8-sig / utf-8 encoding, and .bat syntax.
"""

from __future__ import annotations

import re
import sqlite3
import subprocess
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts"))

from giie_human_gate import (  # noqa: E402
    READ_ENCODING,
    STATUS_APPROVED,
    STATUS_PENDING_HUMAN,
    STATUS_REJECTED,
    WRITE_ENCODING,
    DocumentNotFoundError,
    approve,
    approve_all_r1,
    card_filename,
    format_pending_list,
    get_decision,
    list_pending,
    main,
    read_text,
    reject,
    write_text,
)
from giie_v2_engine import (  # noqa: E402
    GIIEV2Engine,
    MaturityState,
)


GATE_PATH = ROOT / "scripts" / "giie_human_gate.py"
BAT_PATH = ROOT / "run_full_publication.bat"
OLD_BAT_PATH = ROOT / "run_giie_pipeline.bat"
TEST_PATH = Path(__file__).resolve()
ISO_Z_RE = re.compile(r"^\d{4}-\d{2}-\d{2}T\d{2}:\d{2}:\d{2}Z$")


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
        document_id=document_id,
        canonical_url=url,
        features=features,
    )
    engine.score_and_route(document_id, score, confidence)
    _walk_to_verified(engine, document_id)


def _seed_ledger(tmp_path: Path, *, export_cards: bool = False) -> tuple[Path, Path]:
    """Build a tiny synthetic ledger with R1/R2/R3 pending rows plus one R4."""
    engine = GIIEV2Engine()
    _add_item(
        engine,
        document_id="DOC-R2",
        title="Partner validation case",
        url="https://example.com/r2",
        score=70,
        confidence="B",
        features={
            "product_name": "Partner validation case",
            "source_ids": ["SRC-extra"],
        },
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
        document_id="DOC-R1-HIGH",
        title="High weapon upgrade",
        url="https://example.com/r1-high",
        score=95,
        confidence="A",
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
    db_path = tmp_path / "ledger.sqlite"
    cards_dir = tmp_path / "cards"
    if export_cards:
        engine.export_validated_assets(db_path, cards_dir)
    else:
        engine.export_to_sqlite(db_path)
    return db_path, cards_dir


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


class TestPendingListSort:
    def test_pending_list_sorts_by_route_then_commercial_score(
        self, tmp_path: Path
    ) -> None:
        db_path, _cards = _seed_ledger(tmp_path)
        records = list_pending(db_path)
        ids = [item.document_id for item in records]
        assert ids == ["DOC-R1-HIGH", "DOC-R1-LOW", "DOC-R2", "DOC-R3"]
        assert all(item.route for item in records)
        assert records[0].route == "R1_WEAPON_UPGRADE"
        assert records[0].commercial_score == 95
        assert records[0].evidence_confidence == "A"
        assert records[1].commercial_score == 80
        assert records[2].route == "R2_OPP_VALIDATION"
        assert records[3].route == "R3_INTEL_PRODUCT"
        assert "https://example.com/r1-high" in records[0].source_links
        rendered = format_pending_list(records)
        assert "document_id: DOC-R1-HIGH" in rendered
        assert "commercial_score: 95" in rendered
        assert "evidence_confidence: A" in rendered
        assert "source_links: https://example.com/r1-high" in rendered
        assert rendered.find("DOC-R1-HIGH") < rendered.find("DOC-R1-LOW")
        assert rendered.find("DOC-R1-LOW") < rendered.find("DOC-R2")
        assert rendered.find("DOC-R2") < rendered.find("DOC-R3")
        assert "DOC-R4" not in rendered

    def test_empty_pending_list_exits_zero(self, tmp_path: Path) -> None:
        engine = GIIEV2Engine()
        _add_item(
            engine,
            document_id="DOC-R4-ONLY",
            title="Archive only",
            url="https://example.com/r4-only",
            score=10,
            confidence="D",
        )
        db_path = tmp_path / "empty.sqlite"
        engine.export_to_sqlite(db_path)
        records = list_pending(db_path)
        assert records == []
        assert format_pending_list(records) == "No PENDING_HUMAN records."
        code = main(["--db", str(db_path), "--list"])
        assert code == 0


class TestApproveAndReject:
    def test_approve_sets_approved_and_records_timestamp(self, tmp_path: Path) -> None:
        db_path, _cards = _seed_ledger(tmp_path)
        result = approve(db_path, "DOC-R2")
        assert result["document_id"] == "DOC-R2"
        assert result["approval_status"] == STATUS_APPROVED
        assert ISO_Z_RE.match(result["decided_at"])
        assert _document_status(db_path, "DOC-R2") == STATUS_APPROVED
        decision = get_decision(db_path, "DOC-R2")
        assert decision["approval_status"] == STATUS_APPROVED
        assert decision["decided_at"] == result["decided_at"]
        pending_ids = [item.document_id for item in list_pending(db_path)]
        assert "DOC-R2" not in pending_ids
        assert "DOC-R1-HIGH" in pending_ids

    def test_approve_existing_approved_updates_timestamp(
        self, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        db_path, _cards = _seed_ledger(tmp_path)
        import giie_human_gate as gate

        monkeypatch.setattr(gate, "decision_timestamp", lambda: "2026-11-26T01:00:00Z")
        first = approve(db_path, "DOC-R1-HIGH")
        assert first["decided_at"] == "2026-11-26T01:00:00Z"
        monkeypatch.setattr(gate, "decision_timestamp", lambda: "2026-11-26T02:00:00Z")
        second = approve(db_path, "DOC-R1-HIGH")
        assert second["approval_status"] == STATUS_APPROVED
        assert second["decided_at"] == "2026-11-26T02:00:00Z"
        assert get_decision(db_path, "DOC-R1-HIGH")["decided_at"] == (
            "2026-11-26T02:00:00Z"
        )

    def test_approve_all_r1_only_approves_pending_r1(self, tmp_path: Path) -> None:
        db_path, _cards = _seed_ledger(tmp_path)
        results = approve_all_r1(db_path)
        approved_ids = [item["document_id"] for item in results]
        assert approved_ids == ["DOC-R1-HIGH", "DOC-R1-LOW"]
        assert all(item["approval_status"] == STATUS_APPROVED for item in results)
        assert _document_status(db_path, "DOC-R1-HIGH") == STATUS_APPROVED
        assert _document_status(db_path, "DOC-R1-LOW") == STATUS_APPROVED
        assert _document_status(db_path, "DOC-R2") == STATUS_PENDING_HUMAN
        assert _document_status(db_path, "DOC-R3") == STATUS_PENDING_HUMAN
        pending_ids = [item.document_id for item in list_pending(db_path)]
        assert pending_ids == ["DOC-R2", "DOC-R3"]
        again = approve_all_r1(db_path)
        assert again == []

    def test_reject_removes_from_pending_and_sets_rejected(self, tmp_path: Path) -> None:
        db_path, _cards = _seed_ledger(tmp_path)
        result = reject(db_path, "DOC-R3")
        assert result["approval_status"] == STATUS_REJECTED
        assert ISO_Z_RE.match(result["decided_at"])
        assert _document_status(db_path, "DOC-R3") == STATUS_REJECTED
        pending_ids = [item.document_id for item in list_pending(db_path)]
        assert "DOC-R3" not in pending_ids
        assert pending_ids == ["DOC-R1-HIGH", "DOC-R1-LOW", "DOC-R2"]

    def test_reject_then_approve_all_r1_leaves_rejected_r1_untouched(
        self, tmp_path: Path
    ) -> None:
        db_path, _cards = _seed_ledger(tmp_path)
        reject(db_path, "DOC-R1-LOW")
        results = approve_all_r1(db_path)
        assert [item["document_id"] for item in results] == ["DOC-R1-HIGH"]
        assert _document_status(db_path, "DOC-R1-LOW") == STATUS_REJECTED

    def test_cards_dir_refreshes_approval_status(self, tmp_path: Path) -> None:
        db_path, cards_dir = _seed_ledger(tmp_path, export_cards=True)
        card_path = cards_dir / card_filename("DOC-R2")
        assert card_path.is_file()
        original = read_text(card_path)
        assert "approval_status: PENDING_HUMAN" in original
        approve(db_path, "DOC-R2", cards_dir=cards_dir)
        approved_text = read_text(card_path)
        assert "approval_status: APPROVED" in approved_text
        assert "PENDING_HUMAN" not in approved_text.split("approval_status:", 1)[1].split(
            "\n", 1
        )[0]
        reject(db_path, "DOC-R2", cards_dir=cards_dir)
        rejected_text = read_text(card_path)
        assert "approval_status: REJECTED" in rejected_text
        raw = card_path.read_bytes()
        assert not raw.startswith(b"\xef\xbb\xbf")


class TestMissingIdAndCli:
    def test_missing_document_id_returns_nonzero_and_error(self, tmp_path: Path) -> None:
        db_path, _cards = _seed_ledger(tmp_path)
        with pytest.raises(DocumentNotFoundError) as caught:
            approve(db_path, "DOC-MISSING")
        assert "DOC-MISSING" in str(caught.value)
        with pytest.raises(DocumentNotFoundError):
            reject(db_path, "DOC-MISSING")
        completed = subprocess.run(
            [
                sys.executable,
                str(GATE_PATH),
                "--db",
                str(db_path),
                "--approve",
                "DOC-MISSING",
            ],
            cwd=str(tmp_path),
            check=False,
            capture_output=True,
            text=True,
        )
        assert completed.returncode != 0
        assert "DOC-MISSING" in completed.stderr
        assert "not found" in completed.stderr.lower()
        assert _document_status(db_path, "DOC-R1-HIGH") == STATUS_PENDING_HUMAN

    def test_cli_list_and_approve_exit_codes(self, tmp_path: Path) -> None:
        db_path, _cards = _seed_ledger(tmp_path)
        listed = subprocess.run(
            [sys.executable, str(GATE_PATH), "--db", str(db_path), "--list"],
            cwd=str(tmp_path),
            check=False,
            capture_output=True,
            text=True,
        )
        assert listed.returncode == 0
        assert "DOC-R1-HIGH" in listed.stdout
        approved = subprocess.run(
            [
                sys.executable,
                str(GATE_PATH),
                "--db",
                str(db_path),
                "--approve",
                "DOC-R1-HIGH",
            ],
            cwd=str(tmp_path),
            check=False,
            capture_output=True,
            text=True,
        )
        assert approved.returncode == 0
        assert "APPROVED DOC-R1-HIGH" in approved.stdout
        missing_db = subprocess.run(
            [
                sys.executable,
                str(GATE_PATH),
                "--db",
                str(tmp_path / "no-such.sqlite"),
                "--list",
            ],
            cwd=str(tmp_path),
            check=False,
            capture_output=True,
            text=True,
        )
        assert missing_db.returncode != 0
        assert "not found" in missing_db.stderr.lower()

    def test_main_requires_an_action(self, tmp_path: Path) -> None:
        db_path, _cards = _seed_ledger(tmp_path)
        with pytest.raises(SystemExit) as caught:
            main(["--db", str(db_path)])
        assert caught.value.code != 0

    def test_main_rejects_conflicting_actions(self, tmp_path: Path) -> None:
        db_path, _cards = _seed_ledger(tmp_path)
        with pytest.raises(SystemExit) as caught:
            main(["--db", str(db_path), "--list", "--approve", "DOC-R2"])
        assert caught.value.code != 0


class TestEncodingAndBat:
    def test_read_accepts_utf8_sig_and_write_uses_utf8(self, tmp_path: Path) -> None:
        assert READ_ENCODING == "utf-8-sig"
        assert WRITE_ENCODING == "utf-8"
        target = tmp_path / "note.md"
        write_text(target, "hello gate")
        raw_bytes = target.read_bytes()
        assert not raw_bytes.startswith(b"\xef\xbb\xbf")
        assert raw_bytes.decode("utf-8") == "hello gate"
        bom_path = tmp_path / "bom.txt"
        with open(bom_path, "w", encoding="utf-8-sig") as handle:
            handle.write("bom payload")
        assert bom_path.read_bytes().startswith(b"\xef\xbb\xbf")
        assert read_text(bom_path) == "bom payload"

    def test_human_gate_source_declares_required_encodings(self) -> None:
        with open(GATE_PATH, "r", encoding="utf-8-sig") as handle:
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

    def test_full_publication_bat_is_ascii_crlf_and_wires_pipeline(self) -> None:
        assert BAT_PATH.is_file()
        raw = BAT_PATH.read_bytes()
        text = raw.decode("ascii")
        assert b"\r\n" in raw
        assert raw.count(b"\n") == raw.count(b"\r\n")
        with open(BAT_PATH, "r", encoding="utf-8-sig") as handle:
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
        assert r"scripts\giie_to_aasds_exporter.py" in text
        assert r"--db data\giie_ledger.sqlite" in text
        assert r"reports\aasds_intel_publication.json" in text
        assert r"scripts\intelligence_dossier_skin.py" in text
        assert r"--input reports\aasds_intel_publication.json" in text
        assert r"--output reports\giie_intel_dossier.html" in text
        assert r"scripts\giie_human_gate.py" in text
        assert r"--list" in text
        assert r"data\giie_ledger.sqlite" in text
        assert r"reports\obsidian_cards" in text
        importer_a = text.find(r"data\GIIE-TASK-20261126-A.json")
        importer_a2 = text.find(r"data\GIIE-TASK-20261126-A2.json")
        importer_a3 = text.find(r"data\GIIE-TASK-20261126-A3.json")
        exporter_at = text.find(r"scripts\giie_to_aasds_exporter.py")
        skin_at = text.find(r"scripts\intelligence_dossier_skin.py")
        gate_at = text.find(r"scripts\giie_human_gate.py")
        assert importer_a != -1 and importer_a2 != -1 and importer_a3 != -1
        assert importer_a < importer_a2 < importer_a3 < exporter_at < skin_at < gate_at
        list_at = text.find("--list", gate_at)
        assert list_at != -1
        assert OLD_BAT_PATH.is_file()
        old_raw = OLD_BAT_PATH.read_bytes()
        old_text = old_raw.decode("ascii")
        assert r"scripts\giie_human_gate.py" not in old_text
        assert r"intelligence_dossier_skin.py" not in old_text
        assert r"run_full_publication.bat" not in old_text


def test_this_file_is_pure_ascii() -> None:
    with open(TEST_PATH, "r", encoding="utf-8-sig") as handle:
        text = handle.read()
    text.encode("ascii")
