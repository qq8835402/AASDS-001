"""Tests for the dynamic GIIE batch orchestrator and launcher.

All characters in this file are ASCII. Chinese brief headings are
asserted only through \\uXXXX escapes. Tests use the tmp_path fixture
and build tiny synthetic GIIE-TASK-*.json packs; they do not embed the
real Window-1 intelligence packs. The Windows .bat file is inspected as
text and is not executed on Linux.
"""

from __future__ import annotations

import json
import os
import subprocess
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts"))

from giie_batch_orchestrator import (  # noqa: E402
    DOMAIN_P1,
    DOMAIN_P2,
    DOMAIN_P3,
    DOMAIN_UNKNOWN,
    EXIT_OK,
    EXIT_USAGE,
    READ_ENCODING,
    ROUTE_R1,
    ROUTE_R2,
    ROUTE_R3,
    ROUTE_R4,
    ROUTE_UNKNOWN,
    STATUS_APPROVED,
    STATUS_NOT_REQUIRED,
    STATUS_OTHER,
    STATUS_PENDING_HUMAN,
    STATUS_REJECTED,
    TOP_PENDING_LIMIT,
    WRITE_ENCODING,
    collect_brief_stats,
    count_approval_statuses,
    count_domain_distribution,
    count_route_distribution,
    discover_packs,
    main,
    orchestrate,
    read_text,
    render_brief,
    run_orchestration,
    select_top_pending_actions,
    write_text,
)
from giie_human_gate import approve, reject  # noqa: E402
from giie_publication_filter import load_publication_json  # noqa: E402


ORCHESTRATOR_PATH = ROOT / "scripts" / "giie_batch_orchestrator.py"
DYNAMIC_BAT_PATH = ROOT / "run_dynamic_governance.bat"
GOVERNED_BAT_PATH = ROOT / "run_governed_publication.bat"
FULL_BAT_PATH = ROOT / "run_full_publication.bat"
OLD_BAT_PATH = ROOT / "run_giie_pipeline.bat"
TEST_PATH = Path(__file__).resolve()

DYNAMIC_MARKERS = (
    r"scripts\giie_batch_orchestrator.py",
    r"reports\GIIE_EXECUTIVE_BRIEF.md",
    "run_dynamic_governance.bat",
)

# Brief headings written by the orchestrator (Chinese, escaped here).
BRIEF_TITLE = "GIIE \u9ad8\u7ba1\u51b3\u7b56\u7b80\u62a5"
SECTION_PACKS = "\u5df2\u63a5\u5165\u60c5\u62a5\u5305"
SECTION_SCALE = "\u51fa\u7248\u89c4\u6a21"
LABEL_SOURCES = "\u603b\u4fe1\u6e90\u6570"
LABEL_EVENTS = "\u6709\u6548\u4e8b\u4ef6\u6570"
SECTION_DOMAIN = "\u9886\u57df\u4f18\u5148\u7ea7\u5206\u5e03"
SECTION_ROUTE = "\u5546\u4e1a\u8def\u7531\u5206\u5e03"
SECTION_STATUS = "\u5ba1\u6279\u72b6\u6001\u7edf\u8ba1"
SECTION_ACTIONS = "\u5f85\u5ba1 R1/R2 \u884c\u52a8\u9879"
EMPTY_ACTIONS = "\u5f53\u524d\u6ca1\u6709\u5f85\u5ba1\u7684 R1/R2 \u884c\u52a8\u9879\u3002"
LABEL_TITLE = "\u6807\u9898"
LABEL_ROUTE = "\u8def\u7531"
LABEL_SOURCE = "\u4fe1\u6e90"


def _write_json(path: Path, payload: object, *, bom: bool = False) -> Path:
    text = json.dumps(payload, ensure_ascii=False, indent=2) + "\n"
    path.parent.mkdir(parents=True, exist_ok=True)
    if bom:
        path.write_bytes(b"\xef\xbb\xbf" + text.encode("utf-8"))
    else:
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


def _paths(tmp_path: Path) -> dict[str, Path]:
    return {
        "data_dir": tmp_path / "data",
        "db": tmp_path / "ledger.sqlite",
        "cards": tmp_path / "cards",
        "raw": tmp_path / "raw.json",
        "governed": tmp_path / "governed.json",
        "brief": tmp_path / "brief.md",
    }


def _run(paths: dict[str, Path], *, only_approved: bool = False) -> dict:
    return orchestrate(
        data_dir=paths["data_dir"],
        db_path=paths["db"],
        cards_dir=paths["cards"],
        raw_json=paths["raw"],
        governed_json=paths["governed"],
        brief_md=paths["brief"],
        only_approved=only_approved,
    )


def _count_line(brief: str, label: str, value: int) -> str:
    return "- {0}\uff1a{1}".format(label, value)


def _code_line(brief: str, token: str, value: int) -> str:
    return "- `{0}`\uff1a{1}".format(token, value)


def _brief(path: Path) -> str:
    return read_text(path)


def _event_ids(payload: dict) -> list[str]:
    return [item.get("event_id") for item in payload.get("events") or []]


# ---------------------------------------------------------------------------
# Discovery
# ---------------------------------------------------------------------------


class TestDiscoverPacks:
    def test_lexicographic_filename_sort_ignores_mtime_and_nested(
        self, tmp_path: Path
    ) -> None:
        data_dir = tmp_path / "data"
        data_dir.mkdir()
        nested = data_dir / "vendor"
        nested.mkdir()
        # Nested match must be ignored even if its name would sort first.
        _write_json(
            nested / "GIIE-TASK-00.json",
            _window1_pack(
                [
                    {
                        "document_id": "DOC-NESTED",
                        "source_id": "SRC-NESTED",
                        "url": "https://example.com/nested",
                        "title": "Nested Pack",
                        "domain_priority": DOMAIN_P1,
                        "commercial_score": 90,
                        "evidence_confidence": "A",
                    }
                ]
            ),
        )
        _write_json(data_dir / "notes.json", {"hello": "ignored"})
        path_c = _write_json(
            data_dir / "GIIE-TASK-C.json",
            _window1_pack(
                [
                    {
                        "document_id": "DOC-C",
                        "source_id": "SRC-C",
                        "url": "https://example.com/c",
                        "title": "Pack C",
                        "domain_priority": DOMAIN_P3,
                        "commercial_score": 40,
                        "evidence_confidence": "A",
                    }
                ]
            ),
        )
        path_a2 = _write_json(
            data_dir / "GIIE-TASK-A2.json",
            _window1_pack(
                [
                    {
                        "document_id": "DOC-A2",
                        "source_id": "SRC-A2",
                        "url": "https://example.com/a2",
                        "title": "Pack A2",
                        "domain_priority": DOMAIN_P2,
                        "commercial_score": 60,
                        "evidence_confidence": "B",
                    }
                ]
            ),
        )
        path_a = _write_json(
            data_dir / "GIIE-TASK-A.json",
            _window1_pack(
                [
                    {
                        "document_id": "DOC-A",
                        "source_id": "SRC-A",
                        "url": "https://example.com/a",
                        "title": "Pack A",
                        "domain_priority": DOMAIN_P1,
                        "commercial_score": 90,
                        "evidence_confidence": "A",
                    }
                ]
            ),
        )
        # Stamp C oldest and A newest so mtime-asc would be C, A2, A,
        # which is the opposite of lexicographic A, A2, C.
        os.utime(path_c, (1_000_000, 1_000_000))
        os.utime(path_a2, (2_000_000, 2_000_000))
        os.utime(path_a, (3_000_000, 3_000_000))
        found = discover_packs(data_dir)
        assert [path.name for path in found] == [
            "GIIE-TASK-A.json",
            "GIIE-TASK-A2.json",
            "GIIE-TASK-C.json",
        ]
        paths = _paths(tmp_path)
        result = _run(paths)
        assert result["pack_names"] == [
            "GIIE-TASK-A.json",
            "GIIE-TASK-A2.json",
            "GIIE-TASK-C.json",
        ]
        brief = _brief(paths["brief"])
        assert brief.find("`GIIE-TASK-A.json`") < brief.find("`GIIE-TASK-A2.json`")
        assert brief.find("`GIIE-TASK-A2.json`") < brief.find("`GIIE-TASK-C.json`")
        assert "GIIE-TASK-00.json" not in brief
        # Import actually ran: all three top-level documents are present.
        governed = load_publication_json(paths["governed"])
        assert set(_event_ids(governed)) == {"DOC-A", "DOC-A2", "DOC-C"}

    def test_empty_or_unmatched_directory_errors_without_writing_brief(
        self, tmp_path: Path
    ) -> None:
        missing = tmp_path / "missing-data"
        empty = tmp_path / "empty-data"
        empty.mkdir()
        unmatched = tmp_path / "unmatched"
        unmatched.mkdir()
        _write_json(unmatched / "readme.json", {"not": "a pack"})
        brief = tmp_path / "out" / "brief.md"
        raw = tmp_path / "out" / "raw.json"
        governed = tmp_path / "out" / "governed.json"
        db = tmp_path / "ledger.sqlite"
        cards = tmp_path / "cards"
        for data_dir in (missing, empty, unmatched):
            with pytest.raises(ValueError, match="GIIE-TASK-\\*\\.json|not a directory"):
                orchestrate(
                    data_dir=data_dir,
                    db_path=db,
                    cards_dir=cards,
                    raw_json=raw,
                    governed_json=governed,
                    brief_md=brief,
                )
            assert not brief.exists()
            assert not raw.exists()
            assert not governed.exists()


# ---------------------------------------------------------------------------
# Counting helpers (unknown buckets, no full pipeline required)
# ---------------------------------------------------------------------------


class TestCountingRules:
    def test_unknown_domain_and_route_buckets(self) -> None:
        events = [
            {"event_id": "E1", "domain_priority": DOMAIN_P1, "category": ROUTE_R1},
            {"event_id": "E2", "domain_priority": DOMAIN_P2, "category": ROUTE_R2},
            {"event_id": "E3", "domain_priority": DOMAIN_P3, "category": ROUTE_R4},
            {"event_id": "E4", "domain_priority": "", "category": ""},
            {"event_id": "E5", "domain_priority": "P9_OTHER", "category": "R9_OTHER"},
        ]
        domains = count_domain_distribution(events)
        assert domains == {
            DOMAIN_P1: 1,
            DOMAIN_P2: 1,
            DOMAIN_P3: 1,
            DOMAIN_UNKNOWN: 2,
        }
        routes = count_route_distribution(events)
        assert routes == {
            ROUTE_R1: 1,
            ROUTE_R2: 1,
            ROUTE_R3: 0,
            ROUTE_R4: 1,
            ROUTE_UNKNOWN: 2,
        }
        # Blank category falls back to the ledger route map.
        fallback = count_route_distribution(
            [{"event_id": "E4", "category": ""}, {"event_id": "E5", "category": ""}],
            {"E4": ROUTE_R3, "E5": None},
        )
        assert fallback[ROUTE_R3] == 1
        assert fallback[ROUTE_UNKNOWN] == 1

    def test_approval_other_bucket_and_known_zeros(self) -> None:
        counts = count_approval_statuses(
            {
                "A": {"approval_status": STATUS_APPROVED},
                "P": {"approval_status": STATUS_PENDING_HUMAN},
                "X": {"approval_status": "WEIRD"},
                "Y": {"approval_status": None},
            }
        )
        assert counts[STATUS_APPROVED] == 1
        assert counts[STATUS_PENDING_HUMAN] == 1
        assert counts[STATUS_REJECTED] == 0
        assert counts[STATUS_NOT_REQUIRED] == 0
        assert counts[STATUS_OTHER] == 2


# ---------------------------------------------------------------------------
# End-to-end brief statistics through sealed import/export/filter
# ---------------------------------------------------------------------------


def _stats_entries() -> dict[str, list[dict]]:
    """Two packs that yield a known route / domain / score mix."""
    pack_a = [
        {
            "document_id": "DOC-R1-HIGH",
            "source_id": "SRC-R1-HIGH",
            "url": "https://example.com/r1-high",
            "title": "High R1 Item",
            "domain_priority": DOMAIN_P1,
            "commercial_score": 95,
            "evidence_confidence": "A",
        },
        {
            "document_id": "DOC-R1-MID",
            "source_id": "SRC-R1-MID",
            "url": "https://example.com/r1-mid",
            "title": "Mid R1 Item",
            "domain_priority": DOMAIN_P2,
            "commercial_score": 80,
            "evidence_confidence": "B",
        },
        {
            "document_id": "DOC-R3-WAIT",
            "source_id": "SRC-R3-WAIT",
            "url": "https://example.com/r3-wait",
            "title": "Pending R3 Must Not Be Top Ten",
            "domain_priority": DOMAIN_P1,
            "commercial_score": 40,
            "evidence_confidence": "A",
        },
        {
            "document_id": "DOC-R4-WATCH",
            "source_id": "SRC-R4-WATCH",
            "url": "https://example.com/r4-watch",
            "title": "Archive Watch Item",
            "domain_priority": DOMAIN_P3,
            "commercial_score": 10,
            "evidence_confidence": "D",
        },
    ]
    pack_b = [
        {
            "document_id": "DOC-R2-HIGH",
            "source_id": "SRC-R2-HIGH",
            "url": "https://example.com/r2-high",
            "title": "High R2 Item",
            "domain_priority": DOMAIN_P2,
            "commercial_score": 70,
            "evidence_confidence": "C",
        },
        {
            "document_id": "DOC-R2-LOW",
            "source_id": "SRC-R2-LOW",
            "url": "https://example.com/r2-low",
            "title": "Low R2 Item",
            "domain_priority": DOMAIN_P1,
            "commercial_score": 55,
            "evidence_confidence": "B",
        },
        {
            "document_id": "DOC-R1-LOW",
            "source_id": "SRC-R1-LOW",
            "url": "https://example.com/r1-low",
            "title": "Low R1 Item",
            "domain_priority": DOMAIN_P3,
            "commercial_score": 76,
            "evidence_confidence": "A",
        },
        {
            "document_id": "DOC-APPROVE-ME",
            "source_id": "SRC-APPROVE-ME",
            "url": "https://example.com/approve-me",
            "title": "Approved R1 Item",
            "domain_priority": DOMAIN_P2,
            "commercial_score": 88,
            "evidence_confidence": "A",
        },
        {
            "document_id": "DOC-REJECT-ME",
            "source_id": "SRC-REJECT-ME",
            "url": "https://example.com/reject-me",
            "title": "Rejected R1 Item",
            "domain_priority": DOMAIN_P1,
            "commercial_score": 99,
            "evidence_confidence": "A",
        },
    ]
    return {"GIIE-TASK-A.json": pack_a, "GIIE-TASK-B.json": pack_b}


def _seed_stats_tree(tmp_path: Path) -> dict[str, Path]:
    paths = _paths(tmp_path)
    paths["data_dir"].mkdir()
    # Write B first so import walk / mtime cannot secretly match lex order.
    for name in ("GIIE-TASK-B.json", "GIIE-TASK-A.json"):
        _write_json(paths["data_dir"] / name, _window1_pack(_stats_entries()[name]))
    return paths


def _prepare_decisions(paths: dict[str, Path]) -> None:
    """Import once, record side-table decisions, then leave the tree ready."""
    _run(paths)
    approve(paths["db"], "DOC-APPROVE-ME")
    reject(paths["db"], "DOC-REJECT-ME")


class TestBriefStatistics:
    def test_default_mode_counts_and_top_pending_order(self, tmp_path: Path) -> None:
        paths = _seed_stats_tree(tmp_path)
        _prepare_decisions(paths)
        result = _run(paths)
        # Alias must produce the same kind of result.
        assert callable(run_orchestration)
        brief = _brief(paths["brief"])
        governed = load_publication_json(paths["governed"])
        raw = load_publication_json(paths["raw"])

        assert result["pack_names"] == ["GIIE-TASK-A.json", "GIIE-TASK-B.json"]
        assert BRIEF_TITLE in brief
        assert SECTION_PACKS in brief
        assert SECTION_SCALE in brief
        assert SECTION_DOMAIN in brief
        assert SECTION_ROUTE in brief
        assert SECTION_STATUS in brief
        assert SECTION_ACTIONS in brief
        assert brief.find("`GIIE-TASK-A.json`") < brief.find("`GIIE-TASK-B.json`")

        # REJECTED is still in the raw export (sealed exporter does not filter)
        # but is absent from the governed JSON.
        assert "DOC-REJECT-ME" in _event_ids(raw)
        assert "DOC-REJECT-ME" not in _event_ids(governed)
        assert "DOC-APPROVE-ME" in _event_ids(governed)
        assert "DOC-R4-WATCH" in _event_ids(governed)
        assert "DOC-R3-WAIT" in _event_ids(governed)
        assert result["event_count"] == 8
        assert result["source_count"] == 8
        assert _count_line(brief, LABEL_EVENTS, 8) in brief
        assert _count_line(brief, LABEL_SOURCES, 8) in brief

        # Domain / route counts exclude the rejected event.
        assert result["domain_counts"][DOMAIN_P1] == 3
        assert result["domain_counts"][DOMAIN_P2] == 3
        assert result["domain_counts"][DOMAIN_P3] == 2
        assert result["domain_counts"][DOMAIN_UNKNOWN] == 0
        assert _code_line(brief, DOMAIN_P1, 3) in brief
        assert _code_line(brief, DOMAIN_P2, 3) in brief
        assert _code_line(brief, DOMAIN_P3, 2) in brief
        assert result["route_counts"][ROUTE_R1] == 4
        assert result["route_counts"][ROUTE_R2] == 2
        assert result["route_counts"][ROUTE_R3] == 1
        assert result["route_counts"][ROUTE_R4] == 1
        assert result["route_counts"][ROUTE_UNKNOWN] == 0
        assert _code_line(brief, ROUTE_R1, 4) in brief
        assert _code_line(brief, ROUTE_R2, 2) in brief
        assert _code_line(brief, ROUTE_R3, 1) in brief
        assert _code_line(brief, ROUTE_R4, 1) in brief

        # Approval counts come from the ledger / side table, including REJECTED.
        assert result["approval_counts"][STATUS_APPROVED] == 1
        assert result["approval_counts"][STATUS_REJECTED] == 1
        assert result["approval_counts"][STATUS_PENDING_HUMAN] == 6
        assert result["approval_counts"][STATUS_NOT_REQUIRED] == 1
        assert _code_line(brief, STATUS_APPROVED, 1) in brief
        assert _code_line(brief, STATUS_REJECTED, 1) in brief
        assert _code_line(brief, STATUS_PENDING_HUMAN, 6) in brief
        assert _code_line(brief, STATUS_NOT_REQUIRED, 1) in brief

        action_ids = [item["document_id"] for item in result["top_actions"]]
        assert action_ids == [
            "DOC-R1-HIGH",
            "DOC-R1-MID",
            "DOC-R1-LOW",
            "DOC-R2-HIGH",
            "DOC-R2-LOW",
        ]
        # Rejected (highest score), approved, and pending R3/R4 stay out.
        for banned in (
            "DOC-REJECT-ME",
            "DOC-APPROVE-ME",
            "DOC-R3-WAIT",
            "DOC-R4-WATCH",
        ):
            assert banned not in action_ids
            assert "### " not in brief or "`{0}`".format(banned) not in brief.split(SECTION_ACTIONS, 1)[1]
        assert "DOC-R1-HIGH" in brief
        assert "https://example.com/r1-high" in brief
        assert "High R1 Item" in brief
        assert EMPTY_ACTIONS not in brief

        # Re-read via collect_brief_stats / render_brief stays consistent.
        stats = collect_brief_stats(governed, paths["db"], result["pack_names"])
        assert [item.document_id for item in stats.top_actions] == action_ids
        rendered = render_brief(governed, paths["db"], result["pack_names"], stats=stats)
        assert rendered == brief

    def test_top_ten_cutoff_excludes_eleventh(self, tmp_path: Path) -> None:
        paths = _paths(tmp_path)
        paths["data_dir"].mkdir()
        entries = []
        # 12 pending R1 items, scores 91 down to 80. Lowest two must drop.
        for index in range(12):
            score = 91 - index
            doc = "DOC-CUT-{0:02d}".format(index)
            entries.append(
                {
                    "document_id": doc,
                    "source_id": "SRC-CUT-{0:02d}".format(index),
                    "url": "https://example.com/cut/{0:02d}".format(index),
                    "title": "Cutoff {0}".format(index),
                    "domain_priority": DOMAIN_P1,
                    "commercial_score": score,
                    "evidence_confidence": "A",
                }
            )
        _write_json(
            paths["data_dir"] / "GIIE-TASK-CUT.json",
            _window1_pack(entries),
        )
        result = _run(paths)
        action_ids = [item["document_id"] for item in result["top_actions"]]
        assert len(action_ids) == TOP_PENDING_LIMIT
        assert action_ids == ["DOC-CUT-{0:02d}".format(i) for i in range(10)]
        assert "DOC-CUT-10" not in action_ids
        assert "DOC-CUT-11" not in action_ids
        brief = _brief(paths["brief"])
        assert "`DOC-CUT-00`" in brief
        assert "`DOC-CUT-09`" in brief
        assert "`DOC-CUT-10`" not in brief
        assert "`DOC-CUT-11`" not in brief

    def test_only_approved_drops_pending_from_publication_and_top_ten(
        self, tmp_path: Path
    ) -> None:
        paths = _seed_stats_tree(tmp_path)
        _prepare_decisions(paths)
        result = _run(paths, only_approved=True)
        governed = load_publication_json(paths["governed"])
        ids = set(_event_ids(governed))
        assert ids == {"DOC-APPROVE-ME", "DOC-R4-WATCH"}
        assert "DOC-R1-HIGH" not in ids
        assert "DOC-R2-HIGH" not in ids
        assert "DOC-R3-WAIT" not in ids
        assert "DOC-REJECT-ME" not in ids
        assert result["event_count"] == 2
        assert result["source_count"] == 2
        # Ledger status counts are unchanged; pending still exist in the ledger.
        assert result["approval_counts"][STATUS_APPROVED] == 1
        assert result["approval_counts"][STATUS_REJECTED] == 1
        assert result["approval_counts"][STATUS_PENDING_HUMAN] == 6
        assert result["approval_counts"][STATUS_NOT_REQUIRED] == 1
        # Top-10 is pending-in-publication only, so it is empty here.
        assert result["top_actions"] == []
        brief = _brief(paths["brief"])
        assert EMPTY_ACTIONS in brief
        assert "DOC-R1-HIGH" not in brief
        assert "DOC-APPROVE-ME" not in brief.split(SECTION_ACTIONS, 1)[1]
        assert _count_line(brief, LABEL_EVENTS, 2) in brief
        assert _code_line(brief, STATUS_PENDING_HUMAN, 6) in brief
        assert _code_line(brief, ROUTE_R1, 1) in brief
        assert _code_line(brief, ROUTE_R4, 1) in brief


# ---------------------------------------------------------------------------
# Encoding and CLI
# ---------------------------------------------------------------------------


class TestEncodingAndCli:
    def test_read_utf8_sig_write_utf8_brief_has_no_bom(self, tmp_path: Path) -> None:
        paths = _paths(tmp_path)
        paths["data_dir"].mkdir()
        pack = _window1_pack(
            [
                {
                    "document_id": "DOC-BOM",
                    "source_id": "SRC-BOM",
                    "url": "https://example.com/bom",
                    "title": "BOM Pack",
                    "domain_priority": DOMAIN_P1,
                    "commercial_score": 90,
                    "evidence_confidence": "A",
                }
            ]
        )
        _write_json(paths["data_dir"] / "GIIE-TASK-BOM.json", pack, bom=True)
        result = _run(paths)
        brief_bytes = paths["brief"].read_bytes()
        raw_bytes = paths["raw"].read_bytes()
        governed_bytes = paths["governed"].read_bytes()
        assert not brief_bytes.startswith(b"\xef\xbb\xbf")
        assert not raw_bytes.startswith(b"\xef\xbb\xbf")
        assert not governed_bytes.startswith(b"\xef\xbb\xbf")
        assert READ_ENCODING == "utf-8-sig"
        assert WRITE_ENCODING == "utf-8"
        assert read_text(paths["brief"]).startswith("# GIIE ")
        note = tmp_path / "note.txt"
        write_text(note, "hello orchestrator")
        assert note.read_bytes() == b"hello orchestrator"
        bom_path = tmp_path / "bom.txt"
        bom_path.write_bytes(b"\xef\xbb\xbfhello")
        assert read_text(bom_path) == "hello"
        source = ORCHESTRATOR_PATH.read_text(encoding="utf-8")
        assert 'encoding="utf-8-sig"' in source
        assert 'encoding="utf-8"' in source
        assert result["event_count"] == 1

    def test_cli_success_and_error_exit_codes(self, tmp_path: Path) -> None:
        paths = _paths(tmp_path)
        paths["data_dir"].mkdir()
        _write_json(
            paths["data_dir"] / "GIIE-TASK-CLI.json",
            _window1_pack(
                [
                    {
                        "document_id": "DOC-CLI",
                        "source_id": "SRC-CLI",
                        "url": "https://example.com/cli",
                        "title": "CLI Item",
                        "domain_priority": DOMAIN_P2,
                        "commercial_score": 60,
                        "evidence_confidence": "B",
                    }
                ]
            ),
        )
        exit_code = main(
            [
                "--data-dir",
                str(paths["data_dir"]),
                "--db",
                str(paths["db"]),
                "--cards-dir",
                str(paths["cards"]),
                "--raw-json",
                str(paths["raw"]),
                "--governed-json",
                str(paths["governed"]),
                "--brief-md",
                str(paths["brief"]),
            ]
        )
        assert exit_code == EXIT_OK
        assert paths["brief"].is_file()

        empty = tmp_path / "empty"
        empty.mkdir()
        empty_brief = tmp_path / "empty-out" / "brief.md"
        completed = subprocess.run(
            [
                sys.executable,
                str(ORCHESTRATOR_PATH),
                "--data-dir",
                str(empty),
                "--db",
                str(tmp_path / "empty.sqlite"),
                "--cards-dir",
                str(tmp_path / "empty-cards"),
                "--raw-json",
                str(tmp_path / "empty-out" / "raw.json"),
                "--governed-json",
                str(tmp_path / "empty-out" / "governed.json"),
                "--brief-md",
                str(empty_brief),
            ],
            cwd=str(tmp_path),
            capture_output=True,
            text=True,
        )
        assert completed.returncode == EXIT_USAGE
        assert completed.returncode != 0
        assert "ERROR:" in completed.stderr
        assert "GIIE-TASK-" in completed.stderr
        assert not empty_brief.exists()

        missing = subprocess.run(
            [
                sys.executable,
                str(ORCHESTRATOR_PATH),
                "--data-dir",
                str(tmp_path / "no-such-dir"),
                "--db",
                str(tmp_path / "missing.sqlite"),
                "--cards-dir",
                str(tmp_path / "missing-cards"),
                "--raw-json",
                str(tmp_path / "missing-out" / "raw.json"),
                "--governed-json",
                str(tmp_path / "missing-out" / "governed.json"),
                "--brief-md",
                str(tmp_path / "missing-out" / "brief.md"),
            ],
            cwd=str(tmp_path),
            capture_output=True,
            text=True,
        )
        assert missing.returncode == EXIT_USAGE
        assert "ERROR:" in missing.stderr
        assert not (tmp_path / "missing-out" / "brief.md").exists()

        # --only-approved is accepted by the CLI.
        only_code = main(
            [
                "--data-dir",
                str(paths["data_dir"]),
                "--db",
                str(tmp_path / "only.sqlite"),
                "--cards-dir",
                str(tmp_path / "only-cards"),
                "--raw-json",
                str(tmp_path / "only-raw.json"),
                "--governed-json",
                str(tmp_path / "only-gov.json"),
                "--brief-md",
                str(tmp_path / "only-brief.md"),
                "--only-approved",
            ]
        )
        assert only_code == EXIT_OK
        only_gov = load_publication_json(tmp_path / "only-gov.json")
        # Fresh ledger, the only item is pending R2, so strict mode drops it.
        assert only_gov.get("events") == []


# ---------------------------------------------------------------------------
# Launcher syntax
# ---------------------------------------------------------------------------


class TestDynamicGovernanceBat:
    def test_bat_is_ascii_crlf_and_wires_pipeline(self) -> None:
        assert DYNAMIC_BAT_PATH.is_file()
        raw = DYNAMIC_BAT_PATH.read_bytes()
        text = raw.decode("ascii")
        text.encode("ascii")
        assert b"\r\n" in raw
        assert raw.count(b"\n") == raw.count(b"\r\n")
        assert raw.count(b"\r") == raw.count(b"\r\n")
        for index, value in enumerate(raw):
            if value == 0x0A:
                assert index > 0 and raw[index - 1] == 0x0D
        with open(DYNAMIC_BAT_PATH, "r", encoding="utf-8-sig") as handle:
            opened = handle.read()
        opened.encode("ascii")
        assert 'cd /d "%~dp0"' in text
        assert "if errorlevel 1" in text
        assert "exit /b" in text.lower()
        assert "if not exist" in text.lower()
        assert "mkdir reports" in text
        assert "mkdir data" in text
        assert r"scripts\giie_batch_orchestrator.py" in text
        assert r"--data-dir data" in text
        assert r"--db data\giie_ledger.sqlite" in text
        assert r"--cards-dir reports\obsidian_cards" in text
        assert r"--raw-json reports\aasds_intel_publication.json" in text
        assert r"--governed-json reports\aasds_governed_publication.json" in text
        assert r"--brief-md reports\GIIE_EXECUTIVE_BRIEF.md" in text
        assert "--only-approved" not in text
        assert r"scripts\aasds_skin_router.py" in text
        assert r'if exist "scripts\aasds_skin_router.py"' in text.lower() or (
            "if exist scripts\\aasds_skin_router.py" in text.lower()
        )
        assert r"--input reports\aasds_governed_publication.json" in text
        assert r"--out-dir reports\governed_html" in text
        assert "--skin all" in text
        assert r"scripts\intelligence_dossier_skin.py" in text
        assert r"--output reports\giie_governed_dossier.html" in text
        assert r"scripts\giie_healthcheck.py" in text
        assert r"--root ." in text
        assert r"--db data\giie_ledger.sqlite" in text

        orch_at = text.find(r"scripts\giie_batch_orchestrator.py")
        router_if_at = text.lower().find(r'if exist "scripts\aasds_skin_router.py"')
        if router_if_at == -1:
            router_if_at = text.lower().find(r"if exist scripts\aasds_skin_router.py")
        skin_at = text.find(r"scripts\intelligence_dossier_skin.py")
        health_at = text.find(r"scripts\giie_healthcheck.py")
        assert orch_at != -1 and router_if_at != -1 and skin_at != -1 and health_at != -1
        assert orch_at < router_if_at < skin_at < health_at
        # Skin renderer must consume the filtered JSON, not the raw export.
        assert r"--input reports\aasds_governed_publication.json" in text[orch_at:]
        assert r"--input reports\aasds_intel_publication.json" not in text[orch_at:]

    def test_older_bats_were_not_modified(self) -> None:
        assert GOVERNED_BAT_PATH.is_file()
        assert FULL_BAT_PATH.is_file()
        assert OLD_BAT_PATH.is_file()
        governed_text = GOVERNED_BAT_PATH.read_bytes().decode("ascii")
        full_text = FULL_BAT_PATH.read_bytes().decode("ascii")
        old_text = OLD_BAT_PATH.read_bytes().decode("ascii")
        for needle in DYNAMIC_MARKERS:
            assert needle not in governed_text
            assert needle not in full_text
            assert needle not in old_text
        # The governed launcher still does not call the new orchestrator.
        assert r"scripts\giie_publication_filter.py" in governed_text
        assert r"scripts\giie_human_gate.py" in governed_text


def test_this_file_is_pure_ascii() -> None:
    raw = TEST_PATH.read_bytes()
    assert not raw.startswith(b"\xef\xbb\xbf")
    text = raw.decode("ascii")
    text.encode("ascii")
