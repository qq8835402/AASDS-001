"""Tests for the GIIE V2.0 zero-memory batch importer.

All characters in this file are ASCII. Tests use the tmp_path fixture and
cover full pack import, status mapping, intercepted drafts, the CLI, and
utf-8-sig / utf-8 encoding.
"""

from __future__ import annotations

import json
import sqlite3
import subprocess
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts"))

from giie_batch_importer import (  # noqa: E402
    format_summary,
    import_intelligence_pack,
    main,
    map_verification_status,
)
from giie_v2_engine import (  # noqa: E402
    APPROVAL_NOT_REQUIRED,
    APPROVAL_PENDING_HUMAN,
    BudgetGuard,
    GIIEV2Engine,
    READ_ENCODING,
    WRITE_ENCODING,
    read_text,
)


IMPORTER_PATH = ROOT / "scripts" / "giie_batch_importer.py"
TEST_PATH = Path(__file__).resolve()


def _write_json(path: Path, payload: object, *, bom: bool = False) -> Path:
    text = json.dumps(payload, indent=2, sort_keys=True, ensure_ascii=True)
    encoding = "utf-8-sig" if bom else "utf-8"
    with open(path, "w", encoding=encoding) as handle:
        handle.write(text)
    return path


def _window1_fixture() -> dict:
    """ASCII window-1 pack with planted misleading routes and mixed statuses."""
    sources = [
        {
            "source_id": "SRC-VERIFIED-1",
            "url": "https://example.com/alpha",
            "title": "Alpha official page",
            "source_type": "official_website",
            "publisher": "Alpha Labs",
            "verification_status": "VERIFIED",
            "http_status": 200,
            "accessed_at": "2026-11-26T00:00:00+08:00",
            "http_status_note": "ok",
        },
        {
            "source_id": "SRC-INSUFF-1",
            "url": "https://example.com/alpha-home",
            "title": "Alpha homepage",
            "source_type": "homepage",
            "publisher": "Alpha Labs",
            "verification_status": "INSUFFICIENT",
            "http_status": 403,
            "accessed_at": "2026-11-26T00:00:00+08:00",
            "http_status_note": "blocked",
        },
        {
            "source_id": "SRC-CORR-1",
            "url": "https://example.com/bravo",
            "title": "Bravo review",
            "source_type": "review",
            "publisher": "Bravo Press",
            "verification_status": "CORROBORATED",
            "http_status": 200,
            "accessed_at": "2026-11-26T00:00:00+08:00",
            "http_status_note": "ok",
        },
        {
            "source_id": "SRC-VERIFIED-2",
            "url": "https://example.com/charlie",
            "title": "Charlie official page",
            "source_type": "official_website",
            "publisher": "Charlie Inc",
            "verification_status": "VERIFIED",
            "http_status": 200,
            "accessed_at": "2026-11-26T00:00:00+08:00",
            "http_status_note": "ok",
        },
        {
            "source_id": "SRC-INSUFF-ONLY",
            "url": "https://example.com/draft-only",
            "title": "Draft only page",
            "source_type": "homepage",
            "publisher": "Draft Co",
            "verification_status": "INSUFFICIENT",
            "http_status": 403,
            "accessed_at": "2026-11-26T00:00:00+08:00",
            "http_status_note": "blocked",
        },
    ]

    def _case(case_id: str, name: str, source_ids: list, pain: str) -> dict:
        return {
            "case_id": case_id,
            "product_name": name,
            "operator_org": name + " operator",
            "source_ids": source_ids,
            "user_pain_and_scenario": pain,
            "monetization_and_payer": "Guests pay",
            "product_and_ui_gene": "Mobile first",
            "tech_stack_and_dependencies": "iOS Android",
            "moat_and_growth": "Brand moat",
            "local_arbitrage_edge": "Local queue",
        }

    cases = [
        _case("CASE-R1", "Alpha App", ["SRC-VERIFIED-1", "SRC-INSUFF-1"], "Need tickets"),
        _case("CASE-R2-65", "Beta App", ["SRC-VERIFIED-1"], "Need maps"),
        _case("CASE-R2-71", "Gamma App", ["SRC-VERIFIED-2"], "Need plans"),
        _case("CASE-R2-61B", "Delta App", ["SRC-VERIFIED-2"], "Need help"),
        _case("CASE-R2-74", "Epsilon App", ["SRC-VERIFIED-2"], "Need tools"),
        _case("CASE-R4", "Zeta App", ["SRC-VERIFIED-1"], "Need archive"),
        _case("CASE-CORR", "Bravo App", ["SRC-CORR-1"], "Need reviews"),
        _case(
            "CASE-LINK-FIRST",
            "Link First App",
            ["SRC-INSUFF-1", "SRC-VERIFIED-1"],
            "Need home then official",
        ),
        _case("CASE-INSUFF", "Draft App", ["SRC-INSUFF-ONLY"], "Need more evidence"),
        _case("CASE-NOSCORE", "No Score App", ["SRC-VERIFIED-2"], "Need scores"),
        _case("CASE-NOLINK", "Orphan App", ["SRC-MISSING"], "Need a source"),
    ]
    opportunities = [
        {
            "opportunity_id": "OPP-R1",
            "case_id": "CASE-R1",
            "commercial_score": 79,
            "evidence_confidence": "A",
            "route": "R4_ARCHIVE_WATCH",
        },
        {
            "opportunity_id": "OPP-R2-65",
            "case_id": "CASE-R2-65",
            "commercial_score": 65,
            "evidence_confidence": "A",
            "route": "R4_ARCHIVE_WATCH",
        },
        {
            "opportunity_id": "OPP-R2-71",
            "case_id": "CASE-R2-71",
            "commercial_score": 71,
            "evidence_confidence": "A",
            "route": "R1_WEAPON_UPGRADE",
        },
        {
            "opportunity_id": "OPP-R2-61B",
            "case_id": "CASE-R2-61B",
            "commercial_score": 61,
            "evidence_confidence": "B",
            "route": "R3_INTEL_PRODUCT",
        },
        {
            "opportunity_id": "OPP-R2-74",
            "case_id": "CASE-R2-74",
            "commercial_score": 74,
            "evidence_confidence": "A",
            "route": "R3_INTEL_PRODUCT",
        },
        {
            "opportunity_id": "OPP-R4",
            "case_id": "CASE-R4",
            "commercial_score": 20,
            "evidence_confidence": "D",
            "route": "R1_WEAPON_UPGRADE",
        },
        {
            "opportunity_id": "OPP-CORR",
            "case_id": "CASE-CORR",
            "commercial_score": 80,
            "evidence_confidence": "A",
            "route": "R2_OPP_VALIDATION",
        },
        {
            "opportunity_id": "OPP-LINK",
            "case_id": "CASE-LINK-FIRST",
            "commercial_score": 76,
            "evidence_confidence": "A",
            "route": "R4_ARCHIVE_WATCH",
        },
        {
            "opportunity_id": "OPP-INSUFF",
            "case_id": "CASE-INSUFF",
            "commercial_score": 80,
            "evidence_confidence": "A",
            "route": "R1_WEAPON_UPGRADE",
        },
    ]
    return {
        "meta": {"task_id": "GIIE-TASK-TEST-ASCII"},
        "sources": sources,
        "cases": cases,
        "opportunities": opportunities,
    }


def test_this_file_is_pure_ascii() -> None:
    with open(TEST_PATH, "r", encoding="utf-8-sig") as handle:
        text = handle.read()
    text.encode("ascii")


class TestStatusMapping:
    def test_required_aliases_and_passthrough(self) -> None:
        assert map_verification_status("CORROBORATED") == "PARTIALLY_VERIFIED"
        assert map_verification_status("corroborated") == "PARTIALLY_VERIFIED"
        assert map_verification_status("INSUFFICIENT") == "UNVERIFIED"
        assert map_verification_status("insufficient") == "UNVERIFIED"
        assert map_verification_status("VERIFIED") == "VERIFIED"
        assert map_verification_status("partially_verified") == "PARTIALLY_VERIFIED"
        assert map_verification_status("SIGNAL") == "SIGNAL"
        assert map_verification_status("DISPUTED_STALE") == "DISPUTED_STALE"
        assert map_verification_status("NOT_A_REAL_STATE") is None
        assert map_verification_status("") is None
        assert map_verification_status(None) is None


class TestWindow1FullImport:
    def test_full_import_maps_routes_and_writes_ledger(
        self, tmp_path: Path
    ) -> None:
        pack_path = _write_json(tmp_path / "pack.json", _window1_fixture(), bom=True)
        assert pack_path.read_bytes().startswith(b"\xef\xbb\xbf")

        db_path = tmp_path / "ledger.sqlite"
        cards_dir = tmp_path / "cards"
        engine = GIIEV2Engine(budget=BudgetGuard(max_sources=120))
        result = import_intelligence_pack(
            pack_path, db_path, cards_dir, engine=engine
        )

        assert result["imported"] == 8
        assert result["intercepted_drafts"] == 3
        assert result["R1_WEAPON_UPGRADE"] == 3
        assert result["R2_OPP_VALIDATION"] == 4
        assert result["R3_INTEL_PRODUCT"] == 0
        assert result["R4_ARCHIVE_WATCH"] == 1
        assert set(result["document_ids"]) == {
            "CASE-R1",
            "CASE-R2-65",
            "CASE-R2-71",
            "CASE-R2-61B",
            "CASE-R2-74",
            "CASE-R4",
            "CASE-CORR",
            "CASE-LINK-FIRST",
        }
        assert set(result["intercepted_document_ids"]) == {
            "CASE-INSUFF",
            "CASE-NOSCORE",
            "CASE-NOLINK",
        }

        r1 = engine.get_document("CASE-R1")
        assert r1.commercial_score == 79
        assert r1.evidence_confidence == "A"
        assert r1.route == "R1_WEAPON_UPGRADE"
        assert r1.approval_status == APPROVAL_PENDING_HUMAN
        assert r1.maturity_state == "VERIFIED"
        assert r1.source_id == "SRC-VERIFIED-1"
        assert "product_name: Alpha App" in engine.list_snapshots("CASE-R1")[0].content

        # Pack planted R4 / R1 / R3; the engine must recompute R2.
        assert engine.get_document("CASE-R2-65").route == "R2_OPP_VALIDATION"
        assert engine.get_document("CASE-R2-65").commercial_score == 65
        assert engine.get_document("CASE-R2-71").route == "R2_OPP_VALIDATION"
        assert engine.get_document("CASE-R2-61B").route == "R2_OPP_VALIDATION"
        assert engine.get_document("CASE-R2-74").route == "R2_OPP_VALIDATION"
        for case_id in ("CASE-R2-65", "CASE-R2-71", "CASE-R2-61B", "CASE-R2-74"):
            assert engine.get_document(case_id).approval_status == APPROVAL_PENDING_HUMAN

        r4 = engine.get_document("CASE-R4")
        assert r4.route == "R4_ARCHIVE_WATCH"
        assert r4.approval_status == APPROVAL_NOT_REQUIRED
        assert r4.commercial_score == 20
        assert r4.evidence_confidence == "D"

        corr = engine.get_document("CASE-CORR")
        assert corr.maturity_state == "PARTIALLY_VERIFIED"
        assert corr.route == "R1_WEAPON_UPGRADE"
        assert corr.is_validated() is True

        linked = engine.get_document("CASE-LINK-FIRST")
        assert linked.source_id == "SRC-INSUFF-1"
        assert linked.canonical_url == "https://example.com/alpha-home"
        assert linked.maturity_state == "VERIFIED"
        assert linked.route == "R1_WEAPON_UPGRADE"

        insuff = engine.get_document("CASE-INSUFF")
        assert insuff.maturity_state == "UNVERIFIED"
        assert insuff.commercial_score == 80
        assert insuff.is_validated() is False

        noscore = engine.get_document("CASE-NOSCORE")
        assert noscore.commercial_score is None
        assert noscore.route is None
        assert noscore.is_validated() is False
        assert "CASE-NOLINK" not in engine.documents

        assert db_path.is_file()
        connection = sqlite3.connect(db_path)
        try:
            tables = {
                row[0]
                for row in connection.execute(
                    "SELECT name FROM sqlite_master WHERE type='table'"
                )
            }
            assert {"sources", "documents", "snapshots"} <= tables
            document_ids = {
                row[0]
                for row in connection.execute("SELECT document_id FROM documents")
            }
            rows = {
                row[0]: row[1:]
                for row in connection.execute(
                    "SELECT document_id, route, approval_status, "
                    "commercial_score, evidence_confidence, maturity_state "
                    "FROM documents"
                )
            }
        finally:
            connection.close()

        assert document_ids == set(result["document_ids"])
        assert "CASE-INSUFF" not in document_ids
        assert "CASE-NOSCORE" not in document_ids
        assert rows["CASE-R2-65"] == (
            "R2_OPP_VALIDATION",
            APPROVAL_PENDING_HUMAN,
            65,
            "A",
            "VERIFIED",
        )
        assert rows["CASE-R4"] == (
            "R4_ARCHIVE_WATCH",
            APPROVAL_NOT_REQUIRED,
            20,
            "D",
            "VERIFIED",
        )
        assert rows["CASE-CORR"][4] == "PARTIALLY_VERIFIED"

        card_paths = sorted(cards_dir.glob("*.md"))
        assert len(card_paths) == 8
        for card in card_paths:
            raw = card.read_bytes()
            assert not raw.startswith(b"\xef\xbb\xbf")
            raw.decode("utf-8")
            text = read_text(card)
            assert text.startswith("---\nreadonly: true\n")
            assert "This card is a read-only export for Obsidian." in text
        r2_card = read_text(cards_dir / "CASE-R2-65.md")
        assert "route: R2_OPP_VALIDATION" in r2_card
        assert "commercial_score: 65" in r2_card
        assert "CASE-INSUFF.md" not in {path.name for path in card_paths}


class TestEnumMappingAndDrafts:
    def test_corroborated_exports_and_insufficient_is_draft(
        self, tmp_path: Path
    ) -> None:
        payload = [
            {
                "source_id": "SRC-CORR",
                "url": "https://example.com/corr",
                "title": "Corroborated Item",
                "publisher": "Pub",
                "verification_status": "CORROBORATED",
                "commercial_score": 80,
                "evidence_confidence": "A",
                "content": "Corroborated body",
                "document_id": "DOC-CORR",
            },
            {
                "source_id": "SRC-INS",
                "url": "https://example.com/ins",
                "title": "Insufficient Item",
                "publisher": "Pub",
                "verification_status": "INSUFFICIENT",
                "commercial_score": 80,
                "evidence_confidence": "A",
                "content": "Insufficient body",
                "document_id": "DOC-INS",
            },
        ]
        pack_path = _write_json(tmp_path / "flat.json", payload)
        db_path = tmp_path / "ledger.sqlite"
        cards_dir = tmp_path / "cards"
        engine = GIIEV2Engine()
        result = import_intelligence_pack(
            pack_path, db_path, cards_dir, engine=engine
        )

        assert result["imported"] == 1
        assert result["intercepted_drafts"] == 1
        assert result["R1_WEAPON_UPGRADE"] == 1
        assert result["document_ids"] == ["DOC-CORR"]
        assert result["intercepted_document_ids"] == ["DOC-INS"]

        corr = engine.get_document("DOC-CORR")
        assert corr.maturity_state == "PARTIALLY_VERIFIED"
        assert corr.commercial_score == 80
        assert corr.route == "R1_WEAPON_UPGRADE"
        assert corr.is_validated() is True

        insuff = engine.get_document("DOC-INS")
        assert insuff.maturity_state == "UNVERIFIED"
        assert insuff.commercial_score == 80
        assert insuff.route == "R1_WEAPON_UPGRADE"
        assert insuff.is_validated() is False

        connection = sqlite3.connect(db_path)
        try:
            document_ids = {
                row[0]
                for row in connection.execute("SELECT document_id FROM documents")
            }
        finally:
            connection.close()
        assert document_ids == {"DOC-CORR"}
        assert (cards_dir / "DOC-CORR.md").is_file()
        assert not (cards_dir / "DOC-INS.md").exists()

    def test_missing_scores_and_incomplete_items_are_drafts(
        self, tmp_path: Path
    ) -> None:
        payload = {
            "records": [
                {
                    "source_id": "SRC-OK",
                    "url": "https://example.com/ok",
                    "title": "Ready Item",
                    "publisher": "Pub",
                    "verification_status": "VERIFIED",
                    "commercial_score": 50,
                    "evidence_confidence": "C",
                    "content": "Ready body",
                    "document_id": "DOC-OK",
                },
                {
                    "source_id": "SRC-NOSCORE",
                    "url": "https://example.com/noscore",
                    "title": "No Score Item",
                    "publisher": "Pub",
                    "verification_status": "VERIFIED",
                    "content": "Missing scores",
                    "document_id": "DOC-NOSCORE",
                },
                {
                    "title": "No Identity Item",
                    "verification_status": "VERIFIED",
                    "commercial_score": 80,
                    "evidence_confidence": "A",
                    "content": "No url and no source_id",
                    "document_id": "DOC-NO-ID",
                },
                {
                    "source_id": "SRC-UNKNOWN",
                    "url": "https://example.com/unknown",
                    "title": "Unknown Status Item",
                    "publisher": "Pub",
                    "verification_status": "NOT_A_REAL_STATE",
                    "commercial_score": 80,
                    "evidence_confidence": "A",
                    "content": "Unknown status",
                    "document_id": "DOC-UNKNOWN",
                },
            ]
        }
        pack_path = _write_json(tmp_path / "records.json", payload)
        db_path = tmp_path / "ledger.sqlite"
        cards_dir = tmp_path / "cards"
        engine = GIIEV2Engine()
        result = import_intelligence_pack(
            pack_path, db_path, cards_dir, engine=engine
        )

        assert result["imported"] == 1
        assert result["intercepted_drafts"] == 3
        assert result["R2_OPP_VALIDATION"] == 1
        assert result["document_ids"] == ["DOC-OK"]
        assert set(result["intercepted_document_ids"]) == {
            "DOC-NOSCORE",
            "DOC-NO-ID",
            "DOC-UNKNOWN",
        }
        assert engine.get_document("DOC-NOSCORE").is_validated() is False
        assert "DOC-NO-ID" not in engine.documents
        assert "DOC-UNKNOWN" not in engine.documents

        connection = sqlite3.connect(db_path)
        try:
            document_ids = {
                row[0]
                for row in connection.execute("SELECT document_id FROM documents")
            }
        finally:
            connection.close()
        assert document_ids == {"DOC-OK"}
        assert list(cards_dir.glob("*.md")) == [cards_dir / "DOC-OK.md"]


class TestCliAndEncoding:
    def test_main_and_subprocess_cli_print_summary(self, tmp_path: Path) -> None:
        payload = {
            "items": [
                {
                    "source_id": "SRC-CLI",
                    "url": "https://example.com/cli",
                    "title": "CLI Item",
                    "publisher": "Pub",
                    "verification_status": "VERIFIED",
                    "commercial_score": 40,
                    "evidence_confidence": "A",
                    "content": "CLI body",
                    "document_id": "DOC-CLI",
                },
                {
                    "source_id": "SRC-CLI-DRAFT",
                    "url": "https://example.com/cli-draft",
                    "title": "CLI Draft",
                    "publisher": "Pub",
                    "verification_status": "SIGNAL",
                    "commercial_score": 40,
                    "evidence_confidence": "A",
                    "content": "Draft body",
                    "document_id": "DOC-CLI-DRAFT",
                },
            ]
        }
        pack_path = _write_json(tmp_path / "cli.json", payload)
        db_path = tmp_path / "cli.sqlite"
        cards_dir = tmp_path / "cli-cards"

        exit_code = main(
            [
                "--input",
                str(pack_path),
                "--db",
                str(db_path),
                "--cards-dir",
                str(cards_dir),
            ]
        )
        assert exit_code == 0

        completed = subprocess.run(
            [
                sys.executable,
                str(IMPORTER_PATH),
                "--input",
                str(pack_path),
                "--db",
                str(db_path),
                "--cards-dir",
                str(cards_dir),
            ],
            cwd=str(tmp_path),
            check=True,
            capture_output=True,
            text=True,
        )
        expected = format_summary(
            {
                "imported": 1,
                "intercepted_drafts": 1,
                "R1_WEAPON_UPGRADE": 0,
                "R2_OPP_VALIDATION": 0,
                "R3_INTEL_PRODUCT": 1,
                "R4_ARCHIVE_WATCH": 0,
            }
        )
        assert completed.stdout == expected
        assert "imported: 1" in completed.stdout
        assert "intercepted_drafts: 1" in completed.stdout
        assert "R3_INTEL_PRODUCT: 1" in completed.stdout
        assert "R1_WEAPON_UPGRADE: 0" in completed.stdout
        assert "R2_OPP_VALIDATION: 0" in completed.stdout
        assert "R4_ARCHIVE_WATCH: 0" in completed.stdout
        assert completed.stderr == ""

    def test_bom_json_read_and_utf8_outputs(self, tmp_path: Path) -> None:
        assert READ_ENCODING == "utf-8-sig"
        assert WRITE_ENCODING == "utf-8"
        payload = [
            {
                "source_id": "SRC-BOM",
                "url": "https://example.com/bom",
                "title": "BOM Item",
                "publisher": "Pub",
                "verification_status": "VERIFIED",
                "commercial_score": 90,
                "evidence_confidence": "B",
                "content": "BOM body",
                "document_id": "DOC-BOM",
            }
        ]
        pack_path = _write_json(tmp_path / "bom.json", payload, bom=True)
        assert pack_path.read_bytes().startswith(b"\xef\xbb\xbf")
        assert read_text(pack_path).lstrip().startswith("{") or read_text(
            pack_path
        ).lstrip().startswith("[")

        db_path = tmp_path / "out" / "ledger.sqlite"
        cards_dir = tmp_path / "out" / "cards"
        result = import_intelligence_pack(pack_path, db_path, cards_dir)
        assert result["imported"] == 1
        assert result["intercepted_drafts"] == 0
        assert result["R1_WEAPON_UPGRADE"] == 1
        assert db_path.is_file()
        card = cards_dir / "DOC-BOM.md"
        assert card.is_file()
        raw = card.read_bytes()
        assert not raw.startswith(b"\xef\xbb\xbf")
        decoded = raw.decode("utf-8")
        assert "document_id: DOC-BOM" in decoded
        assert "route: R1_WEAPON_UPGRADE" in decoded
        with open(IMPORTER_PATH, "r", encoding="utf-8-sig") as handle:
            source = handle.read()
        assert "utf-8-sig" in source
        assert "utf-8" in source
        assert "read_text" in source


def test_importer_and_engine_source_stay_ascii_safe() -> None:
    with open(IMPORTER_PATH, "r", encoding="utf-8-sig") as handle:
        importer_text = handle.read()
    importer_text.encode("ascii")
