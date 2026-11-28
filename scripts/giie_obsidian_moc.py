"""Obsidian Map-of-Content (MOC) generator for GIIE knowledge cards.

Zero-memory CLI that reads a GIIE SQLite ledger (and the optional
human_gate_decisions side table) plus an on-disk cards directory, then
writes a single Markdown index with YAML frontmatter and Obsidian
wikilinks. Existing per-document card files are never rewritten. The
ledger is opened read-only and is never UPDATE/INSERT/DELETEd.

Status resolution reuses giie_publication_filter.load_approval_index:
human_gate_decisions wins over documents.approval_status when the side
table exists; a missing side table falls back to the documents column.

Card discovery uses giie_human_gate.card_filename(document_id). A card
exists only when that exact .md file is present under --cards-dir. The
default index name _GIIE_INDEX_MOC.md and a custom --output path are
excluded so the index never links to itself.

Titles: documents.title, falling back to the latest snapshot's
features.product_name when the title is empty. A title is never
invented. Wikilink stem is the card filename without the .md suffix.
Format is [[stem|title]] when a title is present; [[stem]] when the
title is empty (the stem is not promoted to a display title).

YAML frontmatter counts:
  * total_cards counts existing card files that match a documents-table
    row (the MOC itself and unrelated .md files are excluded).
  * approved_count / pending_count / rejected_count count the full
    approval index (side table wins), including documents that have no
    card. NOT_REQUIRED is not included in these three fields.

Missing-card reminder lists ledger documents for which
DocumentRecord.is_validated() is true (maturity_state in the sealed
VALIDATED_STATES PARTIALLY_VERIFIED and VERIFIED, plus non-null score,
confidence, route, and approval_status) but no matching card file
exists. Entries are plain text, never a broken wikilink.

Text file reads always use encoding="utf-8-sig".
Text file writes always use encoding="utf-8".
"""

from __future__ import annotations

import argparse
import json
import sqlite3
import sys
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Mapping, Optional, Sequence, Union

from giie_human_gate import card_filename
from giie_publication_filter import (
    STATUS_APPROVED,
    STATUS_NOT_REQUIRED,
    STATUS_PENDING_HUMAN,
    STATUS_REJECTED,
    load_approval_index,
)
from giie_v2_engine import VALIDATED_STATES, DocumentRecord


READ_ENCODING = "utf-8-sig"
WRITE_ENCODING = "utf-8"

DEFAULT_MOC_FILENAME = "_GIIE_INDEX_MOC.md"

ROUTE_R1 = "R1_WEAPON_UPGRADE"
ROUTE_R2 = "R2_OPP_VALIDATION"
ROUTE_R3 = "R3_INTEL_PRODUCT"
ROUTE_R4 = "R4_ARCHIVE_WATCH"

STATUS_ORDER = (
    STATUS_PENDING_HUMAN,
    STATUS_APPROVED,
    STATUS_NOT_REQUIRED,
    STATUS_REJECTED,
)

ROUTE_ORDER = (ROUTE_R1, ROUTE_R2, ROUTE_R3, ROUTE_R4)

STATUS_HEADING_LABELS = {
    STATUS_PENDING_HUMAN: "PENDING_HUMAN\uff08\u5f85\u62cd\u677f\uff09",
    STATUS_APPROVED: "APPROVED\uff08\u5df2\u7b7e\u53d1\uff09",
    STATUS_NOT_REQUIRED: "NOT_REQUIRED\uff08\u514d\u5ba1\u5b58\u6863\uff09",
    STATUS_REJECTED: "REJECTED\uff08\u5df2\u9a73\u56de\uff09",
}

SECTION_BY_STATUS = "\u6309\u5ba1\u6279\u72b6\u6001\u5206\u7ec4"
SECTION_BY_ROUTE = "\u6309\u5546\u4e1a\u8def\u7531\u5206\u7ec4"
SECTION_MISSING_CARDS = "\u7f3a\u5361\u63d0\u9192"
MOC_TITLE = "GIIE \u77e5\u8bc6\u5e93\u603b\u7d22\u5f15\u770b\u677f"

PathLike = Union[str, Path]


@dataclass
class MocEntry:
    """One ledger document as it appears in the MOC index."""

    document_id: str
    title: str
    stem: str
    route: Optional[str]
    approval_status: Optional[str]
    commercial_score: Optional[int]
    maturity_state: str
    has_card: bool
    is_validated: bool
    decision_source: str = "documents"

    def to_dict(self) -> dict[str, Any]:
        return {
            "document_id": self.document_id,
            "title": self.title,
            "stem": self.stem,
            "route": self.route,
            "approval_status": self.approval_status,
            "commercial_score": self.commercial_score,
            "maturity_state": self.maturity_state,
            "has_card": self.has_card,
            "is_validated": self.is_validated,
            "decision_source": self.decision_source,
        }


@dataclass
class MocIndex:
    """Collected ledger + on-disk card state used to render a MOC."""

    entries: list[MocEntry] = field(default_factory=list)
    approval_counts: dict[str, int] = field(default_factory=dict)
    moc_path: Path = Path(DEFAULT_MOC_FILENAME)
    cards_dir: Path = Path(".")
    db_path: Path = Path(".")

    @property
    def total_cards(self) -> int:
        """Existing individual card files matched to documents-table rows."""
        return sum(1 for entry in self.entries if entry.has_card)

    @property
    def approved_count(self) -> int:
        return int(self.approval_counts.get(STATUS_APPROVED, 0))

    @property
    def pending_count(self) -> int:
        return int(self.approval_counts.get(STATUS_PENDING_HUMAN, 0))

    @property
    def rejected_count(self) -> int:
        return int(self.approval_counts.get(STATUS_REJECTED, 0))


def read_text(path: PathLike) -> str:
    """Read a text file with encoding="utf-8-sig" (BOM-tolerant)."""
    with open(path, "r", encoding="utf-8-sig") as handle:
        return handle.read()


def write_text(path: PathLike, content: str) -> None:
    """Write a text file with encoding="utf-8" (no BOM)."""
    destination = Path(path)
    destination.parent.mkdir(parents=True, exist_ok=True)
    with open(destination, "w", encoding="utf-8", newline="\n") as handle:
        handle.write(content)


def default_moc_path(cards_dir: PathLike) -> Path:
    """Return <cards-dir>/_GIIE_INDEX_MOC.md."""
    return Path(cards_dir) / DEFAULT_MOC_FILENAME


def resolve_moc_path(cards_dir: PathLike, output: Optional[PathLike] = None) -> Path:
    """Honor --output when given; otherwise use the default MOC path."""
    if output is None:
        return default_moc_path(cards_dir)
    return Path(output)


def card_stem(document_id: str) -> str:
    """Wikilink stem: card_filename(document_id) without the .md suffix."""
    name = card_filename(document_id)
    if name.lower().endswith(".md"):
        return name[:-3]
    return Path(name).stem


def sanitize_wikilink_title(title: str) -> str:
    """Strip characters that would break an Obsidian wikilink.

    Pipe is replaced with a slash; raw [[ and ]] are flattened to a
    single bracket so the closing delimiter stays unambiguous. No
    display title is invented.
    """
    cleaned = title.replace("[[", "[").replace("]]", "]").replace("|", "/")
    return cleaned.strip()


def format_wikilink(stem: str, title: str) -> str:
    """Return [[stem|title]] or [[stem]] when the title is empty.

    An empty title does not fall back to the stem as display text;
    [[stem]] stays a valid Obsidian link without inventing a title.
    """
    display = sanitize_wikilink_title(title)
    if display:
        return "[[{0}|{1}]]".format(stem, display)
    return "[[{0}]]".format(stem)


def resolve_title(document_title: Any, product_name: Any) -> str:
    """documents.title, else latest snapshot product_name; never invent."""
    return _text(document_title) or _text(product_name)


def document_is_validated(
    *,
    maturity_state: Any,
    commercial_score: Any,
    evidence_confidence: Any,
    route: Any,
    approval_status: Any,
    document_id: str = "",
    source_id: str = "",
    title: str = "",
) -> bool:
    """True when the sealed DocumentRecord.is_validated() rule passes."""
    record = DocumentRecord(
        document_id=document_id,
        source_id=source_id,
        title=title,
        maturity_state=_text(maturity_state) or "",
        commercial_score=_score(commercial_score),
        evidence_confidence=_optional_text(evidence_confidence),
        route=_optional_text(route),
        approval_status=_optional_text(approval_status),
    )
    if record.maturity_state not in VALIDATED_STATES:
        return False
    return record.is_validated()


def count_approval_statuses(
    index: Mapping[str, Mapping[str, Optional[str]]],
) -> dict[str, int]:
    """Count every approval-index row by resolved approval_status."""
    counts = {
        STATUS_APPROVED: 0,
        STATUS_PENDING_HUMAN: 0,
        STATUS_REJECTED: 0,
        STATUS_NOT_REQUIRED: 0,
    }
    for row in index.values():
        status = _optional_text((row or {}).get("approval_status"))
        if status is None:
            continue
        counts[status] = counts.get(status, 0) + 1
    return counts


def collect_index(
    db_path: PathLike,
    cards_dir: PathLike,
    output: Optional[PathLike] = None,
) -> MocIndex:
    """Read the ledger and cards directory; never write."""
    ledger = Path(db_path)
    if not ledger.is_file():
        raise FileNotFoundError("SQLite ledger not found: {0}".format(ledger))
    cards = Path(cards_dir)
    if not cards.is_dir():
        raise FileNotFoundError("cards directory not found: {0}".format(cards))
    moc_path = resolve_moc_path(cards, output)
    excluded = _excluded_paths(cards, moc_path)
    approval_index = load_approval_index(ledger)
    approval_counts = count_approval_statuses(approval_index)
    connection = _connect_readonly(ledger)
    try:
        if not _table_exists(connection, "documents"):
            raise ValueError(
                "documents table not found in ledger: {0}".format(ledger)
            )
        product_names = _load_latest_product_names(connection)
        rows = list(
            connection.execute(
                """
                SELECT document_id, source_id, title, canonical_url,
                       maturity_state, commercial_score, evidence_confidence,
                       route, approval_status
                FROM documents
                """
            )
        )
    finally:
        connection.close()

    entries: list[MocEntry] = []
    for row in rows:
        document_id = _text(row["document_id"])
        if not document_id:
            continue
        resolved = approval_index.get(document_id) or {}
        title = resolve_title(
            row["title"],
            product_names.get(document_id, ""),
        )
        stem = card_stem(document_id)
        entries.append(
            MocEntry(
                document_id=document_id,
                title=title,
                stem=stem,
                route=_optional_text(resolved.get("route", row["route"])),
                approval_status=_optional_text(resolved.get("approval_status")),
                commercial_score=_score(row["commercial_score"]),
                maturity_state=_text(row["maturity_state"]),
                has_card=_card_exists(cards, document_id, excluded),
                is_validated=document_is_validated(
                    maturity_state=row["maturity_state"],
                    commercial_score=row["commercial_score"],
                    evidence_confidence=row["evidence_confidence"],
                    route=row["route"],
                    approval_status=row["approval_status"],
                    document_id=document_id,
                    source_id=_text(row["source_id"]),
                    title=_text(row["title"]),
                ),
                decision_source=_text(resolved.get("decision_source")) or "documents",
            )
        )
    return MocIndex(
        entries=entries,
        approval_counts=approval_counts,
        moc_path=moc_path,
        cards_dir=cards,
        db_path=ledger,
    )


def build_moc(index: MocIndex) -> str:
    """Render a complete MOC Markdown document (no leading BOM)."""
    lines = [
        "---",
        "type: giie-moc",
        "total_cards: {0}".format(index.total_cards),
        "approved_count: {0}".format(index.approved_count),
        "pending_count: {0}".format(index.pending_count),
        "rejected_count: {0}".format(index.rejected_count),
        "---",
        "",
        "# {0}".format(MOC_TITLE),
        "",
        "## {0}".format(SECTION_BY_STATUS),
        "",
    ]
    by_status = _group_entries(
        [entry for entry in index.entries if entry.has_card],
        key="approval_status",
        order=STATUS_ORDER,
    )
    for status in STATUS_ORDER:
        lines.append("### {0}".format(STATUS_HEADING_LABELS[status]))
        lines.append("")
        group = by_status.get(status) or []
        if group:
            for entry in group:
                lines.append("- {0}".format(format_wikilink(entry.stem, entry.title)))
            lines.append("")
    lines.append("## {0}".format(SECTION_BY_ROUTE))
    lines.append("")
    by_route = _group_entries(
        [entry for entry in index.entries if entry.has_card],
        key="route",
        order=ROUTE_ORDER,
    )
    for route in ROUTE_ORDER:
        lines.append("### {0}".format(route))
        lines.append("")
        group = by_route.get(route) or []
        if group:
            for entry in group:
                lines.append("- {0}".format(format_wikilink(entry.stem, entry.title)))
            lines.append("")
    lines.append("## {0}".format(SECTION_MISSING_CARDS))
    lines.append("")
    missing = [
        entry
        for entry in index.entries
        if entry.is_validated and not entry.has_card
    ]
    missing.sort(key=lambda item: item.document_id)
    for entry in missing:
        lines.append("- {0}".format(_missing_card_line(entry)))
    if missing:
        lines.append("")
    text = "\n".join(lines)
    if not text.endswith("\n"):
        text += "\n"
    return text


def write_moc(
    db_path: PathLike,
    cards_dir: PathLike,
    output: Optional[PathLike] = None,
) -> Path:
    """Collect the index, render the MOC, and write it with encoding=utf-8."""
    index = collect_index(db_path, cards_dir, output=output)
    body = build_moc(index)
    if WRITE_ENCODING != "utf-8":
        raise RuntimeError("write encoding drifted from utf-8")
    write_text(index.moc_path, body)
    return index.moc_path


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        description=(
            "Generate an Obsidian Map-of-Content index from a GIIE "
            "SQLite ledger and a directory of knowledge cards."
        )
    )
    parser.add_argument("--db", required=True, help="Path to the SQLite ledger")
    parser.add_argument(
        "--cards-dir",
        required=True,
        dest="cards_dir",
        help="Directory of per-document Obsidian Markdown cards",
    )
    parser.add_argument(
        "--output",
        default=None,
        help=(
            "Destination Markdown path (default: "
            "<cards-dir>/{0})".format(DEFAULT_MOC_FILENAME)
        ),
    )
    return parser


def main(argv: Optional[Sequence[str]] = None) -> int:
    parser = build_parser()
    args = parser.parse_args(list(argv) if argv is not None else None)
    try:
        path = write_moc(args.db, args.cards_dir, output=args.output)
    except FileNotFoundError as exc:
        sys.stderr.write("ERROR: {0}\n".format(exc))
        sys.stderr.flush()
        return 2
    except (OSError, ValueError, sqlite3.Error) as exc:
        sys.stderr.write("ERROR: {0}\n".format(exc))
        sys.stderr.flush()
        return 2
    sys.stdout.write("moc: {0}\n".format(path))
    sys.stdout.flush()
    return 0


def _connect_readonly(db_path: PathLike) -> sqlite3.Connection:
    destination = Path(db_path)
    if not destination.is_file():
        raise FileNotFoundError("SQLite ledger not found: {0}".format(destination))
    # Open by path (not URI) for compatibility with sealed helpers; this
    # function never executes INSERT/UPDATE/DELETE.
    connection = sqlite3.connect(destination)
    connection.row_factory = sqlite3.Row
    return connection


def _table_exists(connection: sqlite3.Connection, name: str) -> bool:
    row = connection.execute(
        "SELECT 1 FROM sqlite_master WHERE type = 'table' AND name = ?",
        (name,),
    ).fetchone()
    return row is not None


def _excluded_paths(cards_dir: Path, moc_path: Path) -> set[Path]:
    excluded: set[Path] = set()
    for path in (cards_dir / DEFAULT_MOC_FILENAME, moc_path):
        excluded.add(_safe_resolve(path))
    return excluded


def _safe_resolve(path: Path) -> Path:
    try:
        return path.resolve()
    except OSError:
        return path


def _card_exists(cards_dir: Path, document_id: str, excluded: set[Path]) -> bool:
    path = cards_dir / card_filename(document_id)
    if not path.is_file():
        return False
    return _safe_resolve(path) not in excluded


def _load_latest_product_names(connection: sqlite3.Connection) -> dict[str, str]:
    """product_name from the latest snapshot, same ordering as human_gate."""
    if not _table_exists(connection, "snapshots"):
        return {}
    latest: dict[str, tuple[str, str, str]] = {}
    for row in connection.execute(
        "SELECT snapshot_id, document_id, features, captured_at FROM snapshots"
    ):
        document_id = _text(row["document_id"])
        if not document_id:
            continue
        candidate = (_text(row["captured_at"]), _text(row["snapshot_id"]))
        current = latest.get(document_id)
        if current is None or candidate > (current[0], current[1]):
            features = _features_dict(row["features"])
            latest[document_id] = (
                candidate[0],
                candidate[1],
                _text(features.get("product_name")),
            )
    return {key: value[2] for key, value in latest.items()}


def _features_dict(value: Any) -> dict[str, Any]:
    if value in (None, ""):
        return {}
    if isinstance(value, dict):
        return dict(value)
    raw = value
    if isinstance(raw, (bytes, bytearray)):
        raw = raw.decode("utf-8")
    try:
        parsed = json.loads(raw)
    except (TypeError, ValueError):
        return {}
    return dict(parsed) if isinstance(parsed, dict) else {}


def _group_entries(
    entries: Sequence[MocEntry],
    *,
    key: str,
    order: Sequence[str],
) -> dict[str, list[MocEntry]]:
    grouped: dict[str, list[MocEntry]] = {name: [] for name in order}
    for entry in entries:
        value = getattr(entry, key)
        if value in grouped:
            grouped[value].append(entry)
    for name in order:
        grouped[name].sort(key=_group_sort_key)
    return grouped


def _group_sort_key(entry: MocEntry) -> tuple[int, int, str]:
    """commercial_score descending (None last), then document_id ascending."""
    if entry.commercial_score is None:
        score_bucket, score_value = 1, 0
    else:
        score_bucket, score_value = 0, -int(entry.commercial_score)
    return (score_bucket, score_value, entry.document_id)


def _missing_card_line(entry: MocEntry) -> str:
    if entry.title:
        return "{0} - {1}".format(entry.document_id, entry.title)
    return entry.document_id


def _text(value: Any) -> str:
    if value is None:
        return ""
    return str(value).strip()


def _optional_text(value: Any) -> Optional[str]:
    text = _text(value)
    return text or None


def _score(value: Any) -> Optional[int]:
    if value is None or value == "":
        return None
    if isinstance(value, bool):
        return None
    if isinstance(value, int):
        return value
    if isinstance(value, float) and value == int(value):
        return int(value)
    try:
        return int(str(value).strip())
    except (TypeError, ValueError):
        return None


__all__ = [
    "DEFAULT_MOC_FILENAME",
    "MOC_TITLE",
    "READ_ENCODING",
    "ROUTE_ORDER",
    "ROUTE_R1",
    "ROUTE_R2",
    "ROUTE_R3",
    "ROUTE_R4",
    "SECTION_BY_ROUTE",
    "SECTION_BY_STATUS",
    "SECTION_MISSING_CARDS",
    "STATUS_APPROVED",
    "STATUS_HEADING_LABELS",
    "STATUS_NOT_REQUIRED",
    "STATUS_ORDER",
    "STATUS_PENDING_HUMAN",
    "STATUS_REJECTED",
    "WRITE_ENCODING",
    "MocEntry",
    "MocIndex",
    "build_moc",
    "build_parser",
    "card_stem",
    "collect_index",
    "count_approval_statuses",
    "default_moc_path",
    "document_is_validated",
    "format_wikilink",
    "main",
    "read_text",
    "resolve_moc_path",
    "resolve_title",
    "sanitize_wikilink_title",
    "write_moc",
    "write_text",
]


if __name__ == "__main__":
    raise SystemExit(main())
