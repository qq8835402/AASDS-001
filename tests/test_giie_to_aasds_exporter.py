"""Tests for the GIIE to AASDS-001 publication exporter.

All characters in this file are ASCII. Tests use the tmp_path fixture and
cover conversion completeness, P1 > P2 > P3 sort, empty-field handling,
utf-8-sig / utf-8 encoding, and the CLI.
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

from giie_batch_importer import import_intelligence_pack  # noqa: E402
from giie_to_aasds_exporter import (  # noqa: E402
    DEFAULT_BRAND_CODE,
    DEFAULT_EDITION,
    DEFAULT_PUBLICATION_ID,
    PRIORITY_P1,
    PRIORITY_P2,
    PRIORITY_P3,
    export_to_aasds,
    format_admission,
    main,
    map_domain_priority,
    write_aasds_json,
)
from giie_v2_engine import (  # noqa: E402
    BudgetGuard,
    GIIEV2Engine,
    READ_ENCODING,
    WRITE_ENCODING,
    read_text,
)


EXPORTER_PATH = ROOT / "scripts" / "giie_to_aasds_exporter.py"
BAT_PATH = ROOT / "run_giie_pipeline.bat"
TEST_PATH = Path(__file__).resolve()


def _write_json(path: Path, payload: object, *, bom: bool = False) -> Path:
    text = json.dumps(payload, indent=2, sort_keys=True, ensure_ascii=True)
    encoding = "utf-8-sig" if bom else "utf-8"
    with open(path, "w", encoding=encoding) as handle:
        handle.write(text)
    return path


def _case(
    case_id: str,
    name: str,
    source_ids: list,
    edge: str,
    domain_priority: str = "",
    title_en: str = "",
    date_range: str = "",
    district: str = "",
    season: str = "",
) -> dict:
    row = {
        "case_id": case_id,
        "product_name": name,
        "operator_org": name + " operator",
        "source_ids": source_ids,
        "user_pain_and_scenario": "Guests need a map",
        "monetization_and_payer": "Guests pay",
        "product_and_ui_gene": "Mobile first",
        "tech_stack_and_dependencies": "iOS Android",
        "moat_and_growth": "Brand moat",
        "local_arbitrage_edge": edge,
    }
    if domain_priority:
        row["domain_priority"] = domain_priority
    if title_en:
        row["title_en"] = title_en
    if date_range:
        row["date_range"] = date_range
    if district:
        row["district"] = district
    if season:
        row["season"] = season
    return row


def _source(
    source_id: str,
    url: str,
    title: str,
    publisher: str,
    status: str,
    note: str,
) -> dict:
    return {
        "source_id": source_id,
        "url": url,
        "title": title,
        "publisher": publisher,
        "verification_status": status,
        "http_status": 200,
        "accessed_at": "2026-11-26T00:00:00+08:00",
        "http_status_note": note,
        "source_type": "official_website",
    }


def _opportunity(
    case_id: str, score: int, confidence: str, planted_route: str
) -> dict:
    return {
        "opportunity_id": "OPP-" + case_id,
        "case_id": case_id,
        "statement": "Planted route must be ignored",
        "commercial_score": score,
        "evidence_confidence": confidence,
        "route": planted_route,
    }


def _window1_fixture() -> dict:
    """ASCII window-1 pack with a planted misleading route and mixed fields."""
    sources = [
        _source(
            "SRC-ALPHA",
            "https://example.com/alpha",
            "Alpha official page",
            "Alpha Labs",
            "VERIFIED",
            "curl HTTP 200 alpha",
        ),
        _source(
            "SRC-ALPHA-HOME",
            "https://example.com/alpha-home",
            "Alpha homepage",
            "Alpha Labs",
            "CORROBORATED",
            "curl HTTP 200 alpha home",
        ),
        _source(
            "SRC-BRAVO",
            "https://example.com/bravo",
            "Bravo official page",
            "Bravo Press",
            "VERIFIED",
            "curl HTTP 200 bravo",
        ),
        _source(
            "SRC-CHARLIE",
            "https://example.com/charlie",
            "",
            "Charlie Inc",
            "VERIFIED",
            "curl HTTP 200 charlie",
        ),
    ]
    cases = [
        _case(
            "CASE-ALPHA",
            "Alpha Product",
            ["SRC-ALPHA", "SRC-ALPHA-HOME", "SRC-MISSING"],
            "Alpha local edge",
            domain_priority=PRIORITY_P2,
            title_en="Alpha Product EN",
            date_range="2027-01-06 to 2027-01-09",
            district="Las Vegas",
            season="winter",
        ),
        _case(
            "CASE-BRAVO",
            "Bravo Product",
            ["SRC-BRAVO"],
            "Bravo local edge",
            domain_priority=PRIORITY_P1,
        ),
        _case(
            "CASE-CHARLIE",
            "Charlie Product",
            ["SRC-CHARLIE"],
            "Charlie local edge",
            domain_priority=PRIORITY_P3,
        ),
    ]
    opportunities = [
        # 86 + A is R1; the planted pack route is deliberately wrong.
        _opportunity("CASE-ALPHA", 86, "A", "R4_ARCHIVE_WATCH"),
        _opportunity("CASE-BRAVO", 70, "B", "R3_INTEL_PRODUCT"),
        _opportunity("CASE-CHARLIE", 90, "A", "R2_OPP_VALIDATION"),
    ]
    return {
        "meta": {"task_id": "GIIE-TASK-TEST", "generated_at": "2026-11-26"},
        "sources": sources,
        "cases": cases,
        "opportunities": opportunities,
    }


def _sparse_fixture() -> dict:
    """Validated case with many optional fields omitted."""
    return {
        "meta": {"task_id": "GIIE-TASK-SPARSE"},
        "sources": [
            {
                "source_id": "SRC-SPARSE",
                "url": "https://example.com/sparse",
                "title": "Sparse official page",
                "publisher": "Sparse Co",
                "verification_status": "PARTIALLY_VERIFIED",
            }
        ],
        "cases": [
            {
                "case_id": "CASE-SPARSE",
                "product_name": "Sparse Product",
                "source_ids": ["SRC-SPARSE"],
            }
        ],
        "opportunities": [
            {
                "opportunity_id": "OPP-SPARSE",
                "case_id": "CASE-SPARSE",
                "commercial_score": 60,
                "evidence_confidence": "C",
                "route": "R1_WEAPON_UPGRADE",
            }
        ],
    }


def test_this_file_is_pure_ascii() -> None:
    with open(TEST_PATH, "r", encoding="utf-8-sig") as handle:
        text = handle.read()
    text.encode("ascii")


class TestHelpers:
    def test_format_admission_matches_contract(self) -> None:
        fen = chr(0x5206)
        mid = chr(0x00B7)
        grade = chr(0x7EA7) + chr(0x4FE1) + chr(0x6E90)
        assert format_admission(86, "A") == "86{0} {1} A{2}".format(fen, mid, grade)
        assert format_admission(86, None) == "86{0}".format(fen)
        assert format_admission(None, "A") == "A{0}".format(grade)
        assert format_admission(None, None) == ""
        assert format_admission("", "") == ""
        assert format_admission(0, "B") == "0{0} {1} B{2}".format(fen, mid, grade)

    def test_map_domain_priority_honors_tokens_and_defaults(self) -> None:
        assert map_domain_priority(None) == PRIORITY_P1
        assert map_domain_priority("") == PRIORITY_P1
        assert map_domain_priority("unknown") == PRIORITY_P1
        assert map_domain_priority(PRIORITY_P1) == PRIORITY_P1
        assert map_domain_priority(PRIORITY_P2) == PRIORITY_P2
        assert map_domain_priority(PRIORITY_P3) == PRIORITY_P3
        assert map_domain_priority("p2_tech_ai") == PRIORITY_P2
        assert map_domain_priority({"domain_priority": PRIORITY_P3}) == PRIORITY_P3
        assert map_domain_priority({"domain": PRIORITY_P2}) == PRIORITY_P2
        assert map_domain_priority({"priority": PRIORITY_P1}) == PRIORITY_P1
        assert map_domain_priority([None, "", PRIORITY_P2]) == PRIORITY_P2


class TestConversionCompleteness:
    def test_window1_pack_mappings_and_engine_route(self, tmp_path: Path) -> None:
        pack_path = _write_json(tmp_path / "pack.json", _window1_fixture(), bom=True)
        assert pack_path.read_bytes().startswith(b"\xef\xbb\xbf")

        payload = export_to_aasds(input_paths=[pack_path])
        assert list(payload.keys()) == ["publication_meta", "sources", "events"]

        meta = payload["publication_meta"]
        assert meta["publication_id"] == DEFAULT_PUBLICATION_ID
        assert meta["brand_code"] == DEFAULT_BRAND_CODE
        assert meta["edition"] == DEFAULT_EDITION
        assert meta["cover_image"] == ""
        assert meta["subtitle"] == ""
        assert "Macao" not in meta["title"]
        assert "lookbook" not in meta["title"].lower()

        events = {item["event_id"]: item for item in payload["events"]}
        assert set(events) == {"CASE-ALPHA", "CASE-BRAVO", "CASE-CHARLIE"}

        alpha = events["CASE-ALPHA"]
        assert alpha["title"] == "Alpha Product"
        assert alpha["highlight"] == "Alpha local edge"
        assert alpha["title_en"] == "Alpha Product EN"
        assert alpha["date_range"] == "2027-01-06 to 2027-01-09"
        assert alpha["district"] == "Las Vegas"
        assert alpha["season"] == "winter"
        assert alpha["category"] == "R1_WEAPON_UPGRADE"
        assert alpha["admission"] == format_admission(86, "A")
        assert alpha["source_ref"] == "SRC-ALPHA"
        assert alpha["domain_priority"] == PRIORITY_P2
        assert alpha["image"] == ""
        assert alpha["media_status"] == ""
        assert alpha["ai_visual_label"] == ""
        assert alpha["ai_visual"] is False

        bravo = events["CASE-BRAVO"]
        assert bravo["category"] == "R2_OPP_VALIDATION"
        assert bravo["admission"] == format_admission(70, "B")
        assert bravo["domain_priority"] == PRIORITY_P1

        charlie = events["CASE-CHARLIE"]
        assert charlie["category"] == "R1_WEAPON_UPGRADE"
        assert charlie["admission"] == format_admission(90, "A")
        assert charlie["domain_priority"] == PRIORITY_P3

        sources = {item["source_id"]: item for item in payload["sources"]}
        assert "SRC-ALPHA" in sources
        assert "SRC-ALPHA-HOME" in sources
        assert "SRC-MISSING" in sources
        assert "SRC-BRAVO" in sources
        assert "SRC-CHARLIE" in sources

        alpha_src = sources["SRC-ALPHA"]
        assert alpha_src["name"] == "Alpha official page"
        assert alpha_src["url"] == "https://example.com/alpha"
        assert alpha_src["quote"] == "curl HTTP 200 alpha"

        home_src = sources["SRC-ALPHA-HOME"]
        assert home_src["name"] == "Alpha homepage"
        assert home_src["url"] == "https://example.com/alpha-home"
        assert home_src["quote"] == "curl HTTP 200 alpha home"

        for event in payload["events"]:
            assert event["source_ref"] in sources

        missing = sources["SRC-MISSING"]
        assert missing["name"] == ""
        assert missing["url"] == ""
        assert missing["quote"] == ""

        charlie_src = sources["SRC-CHARLIE"]
        assert charlie_src["name"] == "Charlie Inc"
        assert charlie_src["url"] == "https://example.com/charlie"

    def test_sqlite_ledger_path_uses_features_and_skips_pack_route(
        self, tmp_path: Path
    ) -> None:
        pack_path = _write_json(tmp_path / "pack.json", _window1_fixture())
        db_path = tmp_path / "ledger.sqlite"
        cards_dir = tmp_path / "cards"
        result = import_intelligence_pack(pack_path, db_path, cards_dir)
        assert result["imported"] == 3

        payload = export_to_aasds(db_path=db_path)
        events = {item["event_id"]: item for item in payload["events"]}
        assert events["CASE-ALPHA"]["title"] == "Alpha Product"
        assert events["CASE-ALPHA"]["highlight"] == "Alpha local edge"
        assert events["CASE-ALPHA"]["category"] == "R1_WEAPON_UPGRADE"
        assert events["CASE-ALPHA"]["admission"] == format_admission(86, "A")
        # Without --input, optional pack-only fields are not invented.
        assert events["CASE-ALPHA"]["title_en"] == ""
        assert events["CASE-ALPHA"]["date_range"] == ""
        # domain_priority lives on the case, not in persisted features, so
        # a ledger-only export falls back to the required default.
        assert events["CASE-ALPHA"]["domain_priority"] == PRIORITY_P1

        sources = {item["source_id"]: item for item in payload["sources"]}
        assert events["CASE-ALPHA"]["source_ref"] in sources
        assert sources[events["CASE-ALPHA"]["source_ref"]]["quote"] == (
            "curl HTTP 200 alpha"
        )
        # Secondary sources are not in the sealed SQLite sources table.
        assert sources["SRC-ALPHA-HOME"]["url"] == ""
        assert sources["SRC-MISSING"]["url"] == ""

        filled = export_to_aasds(db_path=db_path, input_paths=[pack_path])
        filled_sources = {item["source_id"]: item for item in filled["sources"]}
        assert filled_sources["SRC-ALPHA-HOME"]["name"] == "Alpha homepage"
        assert filled_sources["SRC-ALPHA-HOME"]["url"] == (
            "https://example.com/alpha-home"
        )
        assert filled_sources["SRC-ALPHA-HOME"]["quote"] == "curl HTTP 200 alpha home"
        assert filled_sources["SRC-MISSING"]["url"] == ""
        assert filled_sources["SRC-MISSING"]["name"] == ""


class TestPrioritySort:
    def test_p1_before_p2_before_p3_with_mixed_scores(self, tmp_path: Path) -> None:
        pack = _window1_fixture()
        # Mixed scores: P1 at 70 must still precede P2 at 86 and P3 at 90.
        payload_path = _write_json(tmp_path / "sort.json", pack)
        payload = export_to_aasds(input_paths=[payload_path])
        order = [item["event_id"] for item in payload["events"]]
        assert order == ["CASE-BRAVO", "CASE-ALPHA", "CASE-CHARLIE"]
        assert [item["domain_priority"] for item in payload["events"]] == [
            PRIORITY_P1,
            PRIORITY_P2,
            PRIORITY_P3,
        ]

    def test_same_priority_sorts_by_score_then_event_id(self, tmp_path: Path) -> None:
        sources = [
            _source(
                "SRC-S",
                "https://example.com/s",
                "Shared page",
                "Shared",
                "VERIFIED",
                "ok",
            )
        ]
        cases = [
            _case("CASE-M", "M", ["SRC-S"], "edge m", domain_priority=PRIORITY_P1),
            _case("CASE-L", "L", ["SRC-S"], "edge l", domain_priority=PRIORITY_P1),
            _case("CASE-H", "H", ["SRC-S"], "edge h", domain_priority=PRIORITY_P1),
            _case("CASE-Z", "Z", ["SRC-S"], "edge z", domain_priority=PRIORITY_P2),
        ]
        opportunities = [
            _opportunity("CASE-M", 80, "A", "R4_ARCHIVE_WATCH"),
            _opportunity("CASE-L", 80, "A", "R4_ARCHIVE_WATCH"),
            _opportunity("CASE-H", 95, "A", "R4_ARCHIVE_WATCH"),
            _opportunity("CASE-Z", 99, "A", "R4_ARCHIVE_WATCH"),
        ]
        pack = {
            "sources": sources,
            "cases": cases,
            "opportunities": opportunities,
        }
        path = _write_json(tmp_path / "tie.json", pack)
        payload = export_to_aasds(input_paths=[path])
        order = [item["event_id"] for item in payload["events"]]
        # P1: score 95 (H) then score 80 ties broken by event_id (L then M).
        # P2 comes after all P1 even with score 99.
        assert order == ["CASE-H", "CASE-L", "CASE-M", "CASE-Z"]

    def test_sqlite_features_priority_is_honored(self, tmp_path: Path) -> None:
        engine = GIIEV2Engine(budget=BudgetGuard(max_sources=20))
        engine.upsert_source(
            url="https://example.com/feat",
            title="Feature source",
            publisher="Feat Co",
            source_id="SRC-FEAT",
        )
        specs = [
            ("DOC-P3", PRIORITY_P3, 99),
            ("DOC-P1", PRIORITY_P1, 40),
            ("DOC-P2", PRIORITY_P2, 80),
        ]
        for document_id, priority, score in specs:
            engine.upsert_document(
                source_id="SRC-FEAT",
                title=document_id + " title",
                document_id=document_id,
                canonical_url="https://example.com/feat",
                maturity_state="VERIFIED",
            )
            engine.capture_snapshot(
                document_id,
                content=document_id,
                features={
                    "product_name": document_id + " product",
                    "local_arbitrage_edge": document_id + " edge",
                    "domain_priority": priority,
                    "source_ids": ["SRC-FEAT"],
                },
            )
            engine.score_and_route(document_id, score, "B")

        db_path = tmp_path / "features.sqlite"
        engine.export_to_sqlite(db_path)
        payload = export_to_aasds(db_path=db_path)
        order = [item["event_id"] for item in payload["events"]]
        assert order == ["DOC-P1", "DOC-P2", "DOC-P3"]
        assert [item["domain_priority"] for item in payload["events"]] == [
            PRIORITY_P1,
            PRIORITY_P2,
            PRIORITY_P3,
        ]
        assert payload["events"][0]["title"] == "DOC-P1 product"
        assert payload["events"][0]["highlight"] == "DOC-P1 edge"


class TestEmptyFieldsAndValidation:
    def test_missing_optional_fields_are_empty_strings(self, tmp_path: Path) -> None:
        pack_path = _write_json(tmp_path / "sparse.json", _sparse_fixture())
        payload = export_to_aasds(input_paths=[pack_path])
        assert len(payload["events"]) == 1
        event = payload["events"][0]
        assert event["event_id"] == "CASE-SPARSE"
        assert event["title"] == "Sparse Product"
        assert event["title_en"] == ""
        assert event["date_range"] == ""
        assert event["district"] == ""
        assert event["highlight"] == ""
        assert event["season"] == ""
        assert event["image"] == ""
        assert event["media_status"] == ""
        assert event["ai_visual_label"] == ""
        assert event["ai_visual"] is False
        assert event["domain_priority"] == PRIORITY_P1
        assert event["category"] == "R2_OPP_VALIDATION"
        assert event["admission"] == format_admission(60, "C")
        source = payload["sources"][0]
        assert source["source_id"] == "SRC-SPARSE"
        assert source["quote"] == ""
        assert "http_status_note" not in source["quote"]

    def test_non_validated_rows_are_skipped(self, tmp_path: Path) -> None:
        engine = GIIEV2Engine(budget=BudgetGuard(max_sources=10))
        engine.upsert_source(
            url="https://example.com/ok",
            title="OK",
            source_id="SRC-OK",
        )
        engine.upsert_document(
            source_id="SRC-OK",
            title="Validated doc",
            document_id="DOC-OK",
            maturity_state="VERIFIED",
        )
        engine.capture_snapshot("DOC-OK", "ok")
        engine.score_and_route("DOC-OK", 80, "A")
        engine.upsert_document(
            source_id="SRC-OK",
            title="Draft doc",
            document_id="DOC-DRAFT",
            maturity_state="UNVERIFIED",
        )
        engine.capture_snapshot("DOC-DRAFT", "draft")
        engine.score_and_route("DOC-DRAFT", 80, "A")

        db_path = tmp_path / "mixed.sqlite"
        engine.export_to_sqlite(db_path)

        # Defensively insert a non-validated row the engine would not export.
        connection = sqlite3.connect(db_path)
        try:
            connection.execute(
                """
                INSERT INTO documents (
                    document_id, source_id, title, canonical_url,
                    maturity_state, commercial_score, evidence_confidence,
                    route, approval_status, created_at, updated_at
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    "DOC-STRAY",
                    "SRC-OK",
                    "Stray",
                    "",
                    "SIGNAL",
                    None,
                    None,
                    None,
                    None,
                    "2026-11-26T00:00:00+00:00",
                    "2026-11-26T00:00:00+00:00",
                ),
            )
            connection.commit()
        finally:
            connection.close()

        payload = export_to_aasds(db_path=db_path)
        ids = [item["event_id"] for item in payload["events"]]
        assert ids == ["DOC-OK"]
        assert "DOC-DRAFT" not in ids
        assert "DOC-STRAY" not in ids


class TestEncodingAndCli:
    def test_write_is_utf8_without_bom_and_input_accepts_bom(
        self, tmp_path: Path
    ) -> None:
        assert READ_ENCODING == "utf-8-sig"
        assert WRITE_ENCODING == "utf-8"

        pack_path = _write_json(tmp_path / "bom.json", _sparse_fixture(), bom=True)
        assert pack_path.read_bytes().startswith(b"\xef\xbb\xbf")

        payload = export_to_aasds(input_paths=[pack_path])
        output_path = tmp_path / "out" / "aasds.json"
        write_aasds_json(payload, output_path)
        raw = output_path.read_bytes()
        assert not raw.startswith(b"\xef\xbb\xbf")
        decoded = raw.decode("utf-8")
        assert decoded == read_text(output_path)
        loaded = json.loads(decoded)
        assert loaded["events"][0]["admission"] == format_admission(60, "C")

        with open(EXPORTER_PATH, "r", encoding="utf-8-sig") as handle:
            source = handle.read()
        assert 'encoding="utf-8-sig"' in source
        assert 'encoding="utf-8"' in source

    def test_cli_input_and_db_and_output(self, tmp_path: Path) -> None:
        pack_path = _write_json(tmp_path / "cli.json", _sparse_fixture(), bom=True)
        db_path = tmp_path / "cli.sqlite"
        out_from_input = tmp_path / "from_input.json"
        code = main(
            [
                "--input",
                str(pack_path),
                "--output",
                str(out_from_input),
                "--title",
                "Custom factual title",
            ]
        )
        assert code == 0
        loaded = json.loads(read_text(out_from_input))
        assert loaded["publication_meta"]["title"] == "Custom factual title"
        assert loaded["events"][0]["event_id"] == "CASE-SPARSE"

        cards_dir = tmp_path / "cards"
        import_intelligence_pack(pack_path, db_path, cards_dir)
        out_from_db = tmp_path / "from_db.json"
        code = main(["--db", str(db_path), "--output", str(out_from_db)])
        assert code == 0
        loaded_db = json.loads(read_text(out_from_db))
        assert loaded_db["events"][0]["event_id"] == "CASE-SPARSE"
        assert loaded_db["publication_meta"]["brand_code"] == DEFAULT_BRAND_CODE

        both_out = tmp_path / "from_both.json"
        completed = subprocess.run(
            [
                sys.executable,
                str(EXPORTER_PATH),
                "--db",
                str(db_path),
                "--input",
                str(pack_path),
                "--output",
                str(both_out),
            ],
            cwd=str(tmp_path),
            check=False,
            capture_output=True,
            text=True,
        )
        assert completed.returncode == 0
        assert "events: 1" in completed.stdout
        assert both_out.is_file()
        assert json.loads(read_text(both_out))["events"][0]["category"] == (
            "R2_OPP_VALIDATION"
        )

    def test_main_requires_db_or_input(self, tmp_path: Path) -> None:
        with pytest.raises(SystemExit) as caught:
            main(["--output", str(tmp_path / "x.json")])
        assert caught.value.code != 0


class TestBatchLauncher:
    def test_bat_exists_is_ascii_and_wires_commands(self) -> None:
        assert BAT_PATH.is_file()
        with open(BAT_PATH, "r", encoding="utf-8-sig") as handle:
            text = handle.read()
        text.encode("ascii")
        assert "cd /d \"%~dp0\"" in text or "cd /d \"%~dp0\"" in text.replace("'", '"')
        normalized = text.lower()
        assert "scripts\\giie_batch_importer.py" in normalized
        assert "scripts\\giie_to_aasds_exporter.py" in normalized
        assert "data\\GIIE-TASK-20261126-A.json" in text
        assert "data\\GIIE-TASK-20261126-A2.json" in text
        assert "data\\giie_ledger.sqlite" in text
        assert "reports\\obsidian_cards" in text
        assert "reports\\aasds_intel_publication.json" in text
        assert text.count("python ") >= 3
        assert "exit /b" in normalized
