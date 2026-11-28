"""Tests for the GIIE V2.0 standalone engine.

All characters in this file are ASCII. Tests use the tmp_path fixture and
cover the five required capabilities plus encoding and ASCII guards.
"""

from __future__ import annotations

import sqlite3
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts"))

from giie_v2_engine import (  # noqa: E402
    APPROVAL_NOT_REQUIRED,
    APPROVAL_PENDING_HUMAN,
    BudgetExceededError,
    BudgetGuard,
    CHANGE_FEATURES,
    CHANGE_PRICE,
    CHANGE_PRICE_AND_FEATURES,
    ContentSnapshot,
    DocumentRecord,
    EvidenceConfidence,
    GIIEV2Engine,
    InvalidTransitionError,
    MaturityState,
    READ_ENCODING,
    Route,
    SourceRecord,
    WRITE_ENCODING,
    compute_route,
    content_sha256,
    normalize_text,
    read_text,
    text_fingerprint,
    write_text,
)


ENGINE_PATH = ROOT / "scripts" / "giie_v2_engine.py"
TEST_PATH = Path(__file__).resolve()


def _seed_item(
    engine: GIIEV2Engine,
    *,
    url: str = "https://example.com/guide",
    title: str = "Harbor Guide",
    content: str = "Dock A opens at dawn.",
    document_id: str = "DOC-harbor",
    price: object = "10.00",
    features: object = None,
) -> None:
    if features is None:
        features = {"map": True, "audio": False}
    engine.ingest(
        url=url,
        title=title,
        content=content,
        publisher="Example Labs",
        document_id=document_id,
        price=price,
        features=features,
    )


class TestThreeLayerModelAndDedup:
    def test_source_document_and_snapshot_layers_are_separated(self) -> None:
        engine = GIIEV2Engine()
        result = engine.ingest(
            url="https://example.com/src",
            title="Alpha Case",
            content="Payload one",
            publisher="Pub",
            document_id="DOC-alpha",
            price="1.25",
            features={"rooms": 2},
        )
        assert isinstance(result.source, SourceRecord)
        assert result.source.KIND == "SRC"
        assert result.source.source_id.startswith("SRC-")
        assert isinstance(result.document, DocumentRecord)
        assert result.document.KIND == "DOC"
        assert result.document.document_id == "DOC-alpha"
        assert result.document.source_id == result.source.source_id
        assert isinstance(result.snapshot, ContentSnapshot)
        assert result.snapshot.KIND == "SNAPSHOT"
        assert result.snapshot.sha256 == content_sha256("Payload one")
        assert result.snapshot.text_fingerprint == text_fingerprint("Payload one")
        assert result.created_new_snapshot is True

    def test_exact_sha256_and_fingerprint_duplicates_are_suppressed(self) -> None:
        engine = GIIEV2Engine()
        first = engine.ingest(
            url="https://example.com/dup",
            title="Dup Case",
            content="Same body",
            document_id="DOC-dup",
            price="3.00",
            features={"wifi": True},
        )
        second = engine.ingest(
            url="https://example.com/dup",
            title="Dup Case",
            content="Same body",
            document_id="DOC-dup",
            price="3.00",
            features={"wifi": True},
        )
        assert second.created_new_snapshot is False
        assert second.snapshot.is_duplicate is True
        assert second.snapshot.snapshot_id == first.snapshot.snapshot_id
        assert len(engine.list_snapshots("DOC-dup")) == 1

    def test_normalized_text_fingerprint_dedups_whitespace_and_case(self) -> None:
        left = "Hello,   World!"
        right = "hello world"
        assert normalize_text(left) == normalize_text(right)
        assert text_fingerprint(left) == text_fingerprint(right)
        assert content_sha256(left) != content_sha256(right)

        engine = GIIEV2Engine()
        first = engine.ingest(
            url="https://example.com/fp",
            title="Fingerprint Case",
            content=left,
            document_id="DOC-fp",
            price="5.00",
            features={"k": 1},
        )
        second = engine.ingest(
            url="https://example.com/fp",
            title="Fingerprint Case",
            content=right,
            document_id="DOC-fp",
            price="5.00",
            features={"k": 1},
        )
        assert first.snapshot.text_fingerprint == second.snapshot.text_fingerprint
        assert second.created_new_snapshot is False
        assert len(engine.list_snapshots("DOC-fp")) == 1

    def test_price_and_feature_history_snapshots_are_retained(self) -> None:
        engine = GIIEV2Engine()
        engine.ingest(
            url="https://example.com/hist",
            title="History Case",
            content="Stable body",
            document_id="DOC-hist",
            price="10.00",
            features={"audio": False, "map": True},
        )
        price_change = engine.capture_snapshot(
            "DOC-hist",
            "Stable body",
            price="12.50",
            features={"audio": False, "map": True},
        )
        feature_change = engine.capture_snapshot(
            "DOC-hist",
            "Stable body",
            price="12.50",
            features={"audio": True, "map": True},
        )
        both = engine.capture_snapshot(
            "DOC-hist",
            "Stable body",
            price="9.00",
            features={"audio": True, "map": False},
        )
        history = engine.list_snapshots("DOC-hist")
        assert len(history) == 4
        assert price_change.change_kind == CHANGE_PRICE
        assert feature_change.change_kind == CHANGE_FEATURES
        assert both.change_kind == CHANGE_PRICE_AND_FEATURES
        assert [item.price for item in history] == [
            "10.00",
            "12.50",
            "12.50",
            "9.00",
        ]
        assert history[0].sha256 == history[-1].sha256


class TestMaturityStateMachine:
    def test_five_level_states_are_supported_without_binary_air_flag(self) -> None:
        names = {item.value for item in MaturityState}
        assert names == {
            "SIGNAL",
            "UNVERIFIED",
            "PARTIALLY_VERIFIED",
            "VERIFIED",
            "DISPUTED_STALE",
        }
        engine = GIIEV2Engine()
        _seed_item(engine)
        document = engine.get_document("DOC-harbor")
        assert document.maturity_state == MaturityState.SIGNAL.value
        assert not hasattr(document, "is_air_project")
        assert not hasattr(document, "is_vaporware")
        assert "air_project" not in document.to_dict()
        assert "vaporware" not in document.to_dict()

    def test_allowed_and_rejected_transitions(self) -> None:
        engine = GIIEV2Engine()
        _seed_item(engine)
        engine.transition_maturity("DOC-harbor", MaturityState.UNVERIFIED)
        engine.transition_maturity("DOC-harbor", MaturityState.PARTIALLY_VERIFIED)
        engine.transition_maturity("DOC-harbor", MaturityState.VERIFIED)
        engine.transition_maturity("DOC-harbor", MaturityState.DISPUTED_STALE)
        engine.transition_maturity("DOC-harbor", MaturityState.UNVERIFIED)
        assert engine.get_document("DOC-harbor").maturity_state == "UNVERIFIED"

        with pytest.raises(InvalidTransitionError) as caught:
            engine.transition_maturity("DOC-harbor", MaturityState.VERIFIED)
        assert caught.value.current == "UNVERIFIED"
        assert caught.value.target == "VERIFIED"

        with pytest.raises(InvalidTransitionError):
            engine.transition_maturity("DOC-harbor", MaturityState.SIGNAL)


class TestDualTrackScoringAndRouting:
    def test_commercial_score_and_evidence_confidence_are_independent(self) -> None:
        engine = GIIEV2Engine()
        _seed_item(engine)
        engine.set_commercial_score("DOC-harbor", 90)
        document = engine.get_document("DOC-harbor")
        assert document.commercial_score == 90
        assert document.evidence_confidence is None
        assert document.route is None
        assert document.approval_status is None

        engine.set_evidence_confidence("DOC-harbor", EvidenceConfidence.D)
        document = engine.get_document("DOC-harbor")
        assert document.commercial_score == 90
        assert document.evidence_confidence == "D"
        assert document.route == Route.R3_INTEL_PRODUCT.value
        assert document.approval_status == APPROVAL_PENDING_HUMAN

        with pytest.raises(ValueError):
            engine.set_commercial_score("DOC-harbor", 101)
        with pytest.raises(ValueError):
            engine.set_evidence_confidence("DOC-harbor", "E")

    def test_four_way_routing_and_human_gate(self) -> None:
        assert compute_route(80, "A") == (
            Route.R1_WEAPON_UPGRADE.value,
            APPROVAL_PENDING_HUMAN,
        )
        assert compute_route(75, "B") == (
            Route.R1_WEAPON_UPGRADE.value,
            APPROVAL_PENDING_HUMAN,
        )
        assert compute_route(75, "C") == (
            Route.R2_OPP_VALIDATION.value,
            APPROVAL_PENDING_HUMAN,
        )
        assert compute_route(60, "C") == (
            Route.R2_OPP_VALIDATION.value,
            APPROVAL_PENDING_HUMAN,
        )
        assert compute_route(40, "D") == (
            Route.R3_INTEL_PRODUCT.value,
            APPROVAL_PENDING_HUMAN,
        )
        assert compute_route(20, "A") == (
            Route.R3_INTEL_PRODUCT.value,
            APPROVAL_PENDING_HUMAN,
        )
        assert compute_route(20, "D") == (
            Route.R4_ARCHIVE_WATCH.value,
            APPROVAL_NOT_REQUIRED,
        )
        assert compute_route(34, "C") == (
            Route.R4_ARCHIVE_WATCH.value,
            APPROVAL_NOT_REQUIRED,
        )

        engine = GIIEV2Engine()
        cases = [
            ("DOC-r1", 88, "A", Route.R1_WEAPON_UPGRADE.value, APPROVAL_PENDING_HUMAN),
            ("DOC-r2", 55, "C", Route.R2_OPP_VALIDATION.value, APPROVAL_PENDING_HUMAN),
            ("DOC-r3", 36, "D", Route.R3_INTEL_PRODUCT.value, APPROVAL_PENDING_HUMAN),
            ("DOC-r4", 10, "D", Route.R4_ARCHIVE_WATCH.value, APPROVAL_NOT_REQUIRED),
        ]
        for document_id, score, confidence, route, approval in cases:
            engine.ingest(
                url="https://example.com/{0}".format(document_id),
                title=document_id,
                content="body {0}".format(document_id),
                document_id=document_id,
            )
            engine.score_and_route(document_id, score, confidence)
            document = engine.get_document(document_id)
            assert document.route == route
            assert document.approval_status == approval

        r1_r2_r3 = {
            Route.R1_WEAPON_UPGRADE.value,
            Route.R2_OPP_VALIDATION.value,
            Route.R3_INTEL_PRODUCT.value,
        }
        for document in engine.documents.values():
            if document.route in r1_r2_r3:
                assert document.approval_status == APPROVAL_PENDING_HUMAN


class TestBudgetGuard:
    def test_max_sources_trips_and_fuses(self) -> None:
        engine = GIIEV2Engine(budget=BudgetGuard(max_sources=1))
        engine.upsert_source(url="https://example.com/one")
        with pytest.raises(BudgetExceededError) as caught:
            engine.upsert_source(url="https://example.com/two")
        assert caught.value.resource == "max_sources"
        assert engine.budget.fused is True
        with pytest.raises(BudgetExceededError):
            engine.upsert_source(url="https://example.com/one")

    def test_max_llm_calls_max_tokens_and_max_api_cost_usd(self) -> None:
        calls_guard = BudgetGuard(max_llm_calls=2, max_tokens=1000, max_api_cost_usd=10)
        calls_guard.record_llm_usage(calls=2, tokens=10, cost_usd="0.01")
        with pytest.raises(BudgetExceededError) as caught:
            calls_guard.record_llm_usage(calls=1)
        assert caught.value.resource == "max_llm_calls"
        assert calls_guard.fused is True

        token_guard = BudgetGuard(max_tokens=100, max_llm_calls=50, max_api_cost_usd=10)
        token_guard.charge_tokens(100)
        with pytest.raises(BudgetExceededError) as caught:
            token_guard.charge_tokens(1)
        assert caught.value.resource == "max_tokens"
        assert token_guard.fused is True

        cost_guard = BudgetGuard(max_api_cost_usd="0.50", max_tokens=1000)
        cost_guard.charge_api_cost_usd("0.50")
        with pytest.raises(BudgetExceededError) as caught:
            cost_guard.charge_api_cost_usd("0.01")
        assert caught.value.resource == "max_api_cost_usd"
        assert cost_guard.fused is True

        engine = GIIEV2Engine(
            budget=BudgetGuard(max_sources=10, max_llm_calls=1, max_tokens=10, max_api_cost_usd="0.10")
        )
        _seed_item(engine)
        engine.record_llm_usage(calls=1, tokens=5, cost_usd="0.05")
        with pytest.raises(BudgetExceededError):
            engine.record_llm_usage(calls=1, tokens=1, cost_usd="0.01")
        assert engine.budget.fused is True
        with pytest.raises(BudgetExceededError):
            engine.capture_snapshot("DOC-harbor", "another body")


class TestSqliteExportAndMarkdownCards:
    def test_only_validated_assets_are_written(self, tmp_path: Path) -> None:
        engine = GIIEV2Engine()
        engine.ingest(
            url="https://example.com/ready",
            title="Ready Case",
            content="Ready body",
            document_id="DOC-ready",
            price="20.00",
            features={"tier": "pro"},
        )
        engine.score_and_route("DOC-ready", 82, "A")
        engine.transition_maturity("DOC-ready", MaturityState.UNVERIFIED)
        engine.transition_maturity("DOC-ready", MaturityState.PARTIALLY_VERIFIED)
        engine.transition_maturity("DOC-ready", MaturityState.VERIFIED)
        engine.capture_snapshot(
            "DOC-ready",
            "Ready body",
            price="21.00",
            features={"tier": "pro"},
        )

        engine.ingest(
            url="https://example.com/draft",
            title="Draft Case",
            content="Draft body",
            document_id="DOC-draft",
        )
        engine.score_and_route("DOC-draft", 15, "D")
        assert engine.get_document("DOC-draft").maturity_state == "SIGNAL"
        assert engine.get_document("DOC-draft").is_validated() is False
        assert engine.get_document("DOC-ready").is_validated() is True

        db_path = tmp_path / "ledger.sqlite"
        cards_dir = tmp_path / "cards"
        result = engine.export_validated_assets(db_path, cards_dir)
        assert result["documents"] == 1

        connection = sqlite3.connect(db_path)
        try:
            document_ids = {
                row[0]
                for row in connection.execute("SELECT document_id FROM documents")
            }
            source_count = connection.execute(
                "SELECT COUNT(*) FROM sources"
            ).fetchone()[0]
            snapshot_count = connection.execute(
                "SELECT COUNT(*) FROM snapshots"
            ).fetchone()[0]
            routes = list(
                connection.execute(
                    "SELECT route, approval_status, commercial_score, evidence_confidence FROM documents"
                )
            )
        finally:
            connection.close()

        assert document_ids == {"DOC-ready"}
        assert source_count == 1
        assert snapshot_count == 2
        assert routes == [("R1_WEAPON_UPGRADE", APPROVAL_PENDING_HUMAN, 82, "A")]

        card_paths = list(cards_dir.glob("*.md"))
        assert len(card_paths) == 1
        card_text = read_text(card_paths[0])
        assert card_text.startswith("---\nreadonly: true\n")
        assert "document_id: DOC-ready" in card_text
        assert "R1_WEAPON_UPGRADE" in card_text
        assert "PENDING_HUMAN" in card_text
        assert "21.00" in card_text
        assert "This card is a read-only export for Obsidian." in card_text

        with open(card_paths[0], "r", encoding="utf-8-sig") as handle:
            raw = handle.read()
        assert raw == card_text

    def test_read_accepts_utf8_sig_bom_and_write_uses_utf8(self, tmp_path: Path) -> None:
        assert READ_ENCODING == "utf-8-sig"
        assert WRITE_ENCODING == "utf-8"
        target = tmp_path / "note.md"
        write_text(target, "hello ledger")
        raw_bytes = target.read_bytes()
        assert not raw_bytes.startswith(b"\xef\xbb\xbf")
        assert raw_bytes.decode("utf-8") == "hello ledger"

        bom_path = tmp_path / "bom.txt"
        with open(bom_path, "w", encoding="utf-8-sig") as handle:
            handle.write("bom payload")
        assert bom_path.read_bytes().startswith(b"\xef\xbb\xbf")
        assert read_text(bom_path) == "bom payload"

    def test_engine_source_declares_required_encodings(self) -> None:
        with open(ENGINE_PATH, "r", encoding="utf-8-sig") as handle:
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


def test_this_file_is_pure_ascii() -> None:
    with open(TEST_PATH, "r", encoding="utf-8-sig") as handle:
        text = handle.read()
    text.encode("ascii")
