"""Human approval gate for the GIIE V2.0 SQLite ledger.

Zero-memory CLI that lists PENDING_HUMAN records and records APPROVED or
REJECTED decisions without modifying the sealed engine, importer, or
exporter. Approval timestamps are stored in a side table that survives
INSERT OR REPLACE of the documents table. Optional --cards-dir refreshes
the matching read-only Obsidian Markdown card from ledger state.

Text file reads always use encoding="utf-8-sig".
Text file writes always use encoding="utf-8".
"""

from __future__ import annotations

import argparse
import json
import re
import sqlite3
import sys
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Iterable, Mapping, Optional, Sequence, Union

from giie_v2_engine import (
    ContentSnapshot,
    DocumentRecord,
    SourceRecord,
    _render_markdown_card,
    utc_now_iso,
)


READ_ENCODING = "utf-8-sig"
WRITE_ENCODING = "utf-8"

STATUS_PENDING_HUMAN = "PENDING_HUMAN"
STATUS_APPROVED = "APPROVED"
STATUS_REJECTED = "REJECTED"

ROUTE_R1 = "R1_WEAPON_UPGRADE"
ROUTE_R2 = "R2_OPP_VALIDATION"
ROUTE_R3 = "R3_INTEL_PRODUCT"

ROUTE_RANK = {
    ROUTE_R1: 0,
    ROUTE_R2: 1,
    ROUTE_R3: 2,
}

DECISION_TABLE_SQL = """
CREATE TABLE IF NOT EXISTS human_gate_decisions (
    document_id TEXT PRIMARY KEY,
    approval_status TEXT NOT NULL,
    decided_at TEXT NOT NULL
);
"""

PathLike = Union[str, Path]


class DocumentNotFoundError(LookupError):
    """Raised when a document_id is not present in the ledger."""

    def __init__(self, document_id: str) -> None:
        self.document_id = document_id
        super().__init__("document_id not found: {0}".format(document_id))


@dataclass
class PendingRecord:
    """One PENDING_HUMAN row ready for display."""

    document_id: str
    title: str
    route: str
    commercial_score: Optional[int]
    evidence_confidence: Optional[str]
    source_links: list[str] = field(default_factory=list)

    def to_dict(self) -> dict[str, Any]:
        return {
            "document_id": self.document_id,
            "title": self.title,
            "route": self.route,
            "commercial_score": self.commercial_score,
            "evidence_confidence": self.evidence_confidence,
            "source_links": list(self.source_links),
        }


def decision_timestamp() -> str:
    """Return a testable ISO-8601 UTC timestamp (seconds, Z suffix)."""
    return utc_now_iso()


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


def card_filename(document_id: str) -> str:
    """Match the sealed engine Markdown card naming rule."""
    safe_name = re.sub(r"[^A-Za-z0-9._-]+", "_", document_id)
    return "{0}.md".format(safe_name)


def format_pending_list(records: Sequence[PendingRecord]) -> str:
    if not records:
        return "No PENDING_HUMAN records."
    lines = ["PENDING_HUMAN records: {0}".format(len(records)), ""]
    for index, record in enumerate(records):
        if index:
            lines.append("")
        links = ", ".join(record.source_links)
        score = "" if record.commercial_score is None else str(record.commercial_score)
        confidence = record.evidence_confidence or ""
        lines.extend(
            [
                "document_id: {0}".format(record.document_id),
                "title: {0}".format(record.title),
                "route: {0}".format(record.route),
                "commercial_score: {0}".format(score),
                "evidence_confidence: {0}".format(confidence),
                "source_links: {0}".format(links),
            ]
        )
    return "\n".join(lines)


def list_pending(db_path: PathLike) -> list[PendingRecord]:
    """Return PENDING_HUMAN rows sorted by route, then commercial_score desc."""
    connection = _connect(db_path)
    try:
        return _list_pending(connection)
    finally:
        connection.close()


def approve(
    db_path: PathLike,
    document_id: str,
    cards_dir: Optional[PathLike] = None,
) -> dict[str, str]:
    """Set one record to APPROVED and record a decision timestamp."""
    return _decide(db_path, document_id, STATUS_APPROVED, cards_dir=cards_dir)


def reject(
    db_path: PathLike,
    document_id: str,
    cards_dir: Optional[PathLike] = None,
) -> dict[str, str]:
    """Set one record to REJECTED and record a decision timestamp."""
    return _decide(db_path, document_id, STATUS_REJECTED, cards_dir=cards_dir)


def approve_all_r1(
    db_path: PathLike,
    cards_dir: Optional[PathLike] = None,
) -> list[dict[str, str]]:
    """Approve every PENDING_HUMAN document routed to R1_WEAPON_UPGRADE."""
    connection = _connect(db_path)
    try:
        rows = connection.execute(
            """
            SELECT document_id
            FROM documents
            WHERE approval_status = ? AND route = ?
            ORDER BY commercial_score DESC, document_id ASC
            """,
            (STATUS_PENDING_HUMAN, ROUTE_R1),
        ).fetchall()
        stamp = decision_timestamp()
        results = [
            _set_status(
                connection,
                row["document_id"],
                STATUS_APPROVED,
                stamp,
                cards_dir=cards_dir,
            )
            for row in rows
        ]
        connection.commit()
        return results
    finally:
        connection.close()


def get_decision(db_path: PathLike, document_id: str) -> dict[str, Any]:
    """Return ledger approval_status plus durable decision timestamp if any."""
    connection = _connect(db_path)
    try:
        document = connection.execute(
            """
            SELECT document_id, approval_status, updated_at
            FROM documents
            WHERE document_id = ?
            """,
            (document_id,),
        ).fetchone()
        if document is None:
            raise DocumentNotFoundError(document_id)
        decision = connection.execute(
            """
            SELECT approval_status, decided_at
            FROM human_gate_decisions
            WHERE document_id = ?
            """,
            (document_id,),
        ).fetchone()
        return {
            "document_id": document["document_id"],
            "approval_status": document["approval_status"],
            "decided_at": decision["decided_at"] if decision is not None else None,
        }
    finally:
        connection.close()


def main(argv: Optional[Sequence[str]] = None) -> int:
    parser = argparse.ArgumentParser(
        description="List or decide PENDING_HUMAN GIIE ledger records."
    )
    parser.add_argument("--db", required=True, help="Path to the SQLite ledger")
    parser.add_argument(
        "--cards-dir",
        default=None,
        help="Optional Obsidian card directory to refresh after a decision",
    )
    action = parser.add_mutually_exclusive_group(required=True)
    action.add_argument(
        "--list",
        action="store_true",
        help="List PENDING_HUMAN records in route / score order",
    )
    action.add_argument(
        "--approve",
        metavar="DOCUMENT_ID",
        default=None,
        help="Approve one document_id",
    )
    action.add_argument(
        "--approve-all-r1",
        action="store_true",
        dest="approve_all_r1",
        help="Approve every pending R1_WEAPON_UPGRADE record",
    )
    action.add_argument(
        "--reject",
        metavar="DOCUMENT_ID",
        default=None,
        help="Reject one document_id",
    )
    args = parser.parse_args(list(argv) if argv is not None else None)
    try:
        if args.list:
            records = list_pending(args.db)
            sys.stdout.write(format_pending_list(records) + "\n")
            sys.stdout.flush()
            return 0
        if args.approve_all_r1:
            results = approve_all_r1(args.db, cards_dir=args.cards_dir)
            sys.stdout.write(_format_approve_all(results) + "\n")
            sys.stdout.flush()
            return 0
        if args.approve:
            result = approve(args.db, args.approve, cards_dir=args.cards_dir)
            sys.stdout.write(_format_decision(result) + "\n")
            sys.stdout.flush()
            return 0
        result = reject(args.db, args.reject, cards_dir=args.cards_dir)
        sys.stdout.write(_format_decision(result) + "\n")
        sys.stdout.flush()
        return 0
    except DocumentNotFoundError as exc:
        sys.stderr.write("ERROR: {0}\n".format(exc))
        sys.stderr.flush()
        return 2
    except FileNotFoundError as exc:
        sys.stderr.write("ERROR: {0}\n".format(exc))
        sys.stderr.flush()
        return 2
    except OSError as exc:
        sys.stderr.write("ERROR: {0}\n".format(exc))
        sys.stderr.flush()
        return 2


def _format_decision(result: Mapping[str, str]) -> str:
    return "{0} {1} at {2}".format(
        result["approval_status"],
        result["document_id"],
        result["decided_at"],
    )


def _format_approve_all(results: Sequence[Mapping[str, str]]) -> str:
    if not results:
        return "APPROVED 0 R1_WEAPON_UPGRADE record(s)."
    lines = ["APPROVED {0} R1_WEAPON_UPGRADE record(s):".format(len(results))]
    for item in results:
        lines.append("- {0} at {1}".format(item["document_id"], item["decided_at"]))
    return "\n".join(lines)


def _connect(db_path: PathLike) -> sqlite3.Connection:
    destination = Path(db_path)
    if not destination.is_file():
        raise FileNotFoundError("SQLite ledger not found: {0}".format(destination))
    connection = sqlite3.connect(destination)
    connection.row_factory = sqlite3.Row
    connection.execute(DECISION_TABLE_SQL)
    _reapply_durable_decisions(connection)
    connection.commit()
    return connection


def _reapply_durable_decisions(connection: sqlite3.Connection) -> None:
    """Restore side-table decisions if a later INSERT OR REPLACE reset documents."""
    rows = connection.execute(
        "SELECT document_id, approval_status FROM human_gate_decisions"
    ).fetchall()
    for row in rows:
        existing = connection.execute(
            "SELECT approval_status FROM documents WHERE document_id = ?",
            (row["document_id"],),
        ).fetchone()
        if existing is None:
            continue
        if existing["approval_status"] != row["approval_status"]:
            connection.execute(
                "UPDATE documents SET approval_status = ? WHERE document_id = ?",
                (row["approval_status"], row["document_id"]),
            )


def _decide(
    db_path: PathLike,
    document_id: str,
    status: str,
    cards_dir: Optional[PathLike] = None,
) -> dict[str, str]:
    connection = _connect(db_path)
    try:
        result = _set_status(
            connection,
            document_id,
            status,
            decision_timestamp(),
            cards_dir=cards_dir,
        )
        connection.commit()
        return result
    finally:
        connection.close()


def _set_status(
    connection: sqlite3.Connection,
    document_id: str,
    status: str,
    decided_at: str,
    cards_dir: Optional[PathLike] = None,
) -> dict[str, str]:
    existing = connection.execute(
        "SELECT document_id FROM documents WHERE document_id = ?",
        (document_id,),
    ).fetchone()
    if existing is None:
        raise DocumentNotFoundError(document_id)
    connection.execute(
        "UPDATE documents SET approval_status = ?, updated_at = ? WHERE document_id = ?",
        (status, decided_at, document_id),
    )
    connection.execute(
        """
        INSERT OR REPLACE INTO human_gate_decisions (
            document_id, approval_status, decided_at
        ) VALUES (?, ?, ?)
        """,
        (document_id, status, decided_at),
    )
    if cards_dir is not None:
        _refresh_card(connection, document_id, Path(cards_dir))
    return {
        "document_id": document_id,
        "approval_status": status,
        "decided_at": decided_at,
    }


def _list_pending(connection: sqlite3.Connection) -> list[PendingRecord]:
    document_rows = [
        dict(row)
        for row in connection.execute(
            """
            SELECT document_id, source_id, title, canonical_url,
                   commercial_score, evidence_confidence, route, approval_status
            FROM documents
            WHERE approval_status = ?
            """,
            (STATUS_PENDING_HUMAN,),
        ).fetchall()
    ]
    sources = _load_sources(connection)
    latest = _load_latest_snapshots(connection)
    records = [
        _pending_from_row(row, sources, latest.get(row["document_id"]) or {})
        for row in document_rows
    ]
    records.sort(key=_pending_sort_key)
    return records


def _pending_sort_key(record: PendingRecord) -> tuple[int, int, int, str]:
    route_rank = ROUTE_RANK.get(record.route or "", len(ROUTE_RANK))
    if record.commercial_score is None:
        score_bucket, score_value = 1, 0
    else:
        score_bucket, score_value = 0, -int(record.commercial_score)
    return (route_rank, score_bucket, score_value, record.document_id)


def _pending_from_row(
    row: Mapping[str, Any],
    sources: Mapping[str, Mapping[str, Any]],
    snapshot: Mapping[str, Any],
) -> PendingRecord:
    features = snapshot.get("features") or {}
    product_name = _text(features.get("product_name"))
    title = _text(row.get("title")) or product_name
    return PendingRecord(
        document_id=_text(row.get("document_id")),
        title=title,
        route=_text(row.get("route")),
        commercial_score=_score(row.get("commercial_score")),
        evidence_confidence=_optional_text(row.get("evidence_confidence")),
        source_links=_collect_source_links(row, sources, features),
    )


def _collect_source_links(
    row: Mapping[str, Any],
    sources: Mapping[str, Mapping[str, Any]],
    features: Mapping[str, Any],
) -> list[str]:
    links: list[str] = []
    seen: set[str] = set()

    def add(url: str) -> None:
        if url and url not in seen:
            seen.add(url)
            links.append(url)

    source_ids = [_text(row.get("source_id"))]
    for item in _source_ids_of(features.get("source_ids")):
        if item not in source_ids:
            source_ids.append(item)
    for source_id in source_ids:
        record = sources.get(source_id) or {}
        add(_text(record.get("url")))
    add(_text(row.get("canonical_url")))
    return links


def _load_sources(connection: sqlite3.Connection) -> dict[str, dict[str, Any]]:
    result: dict[str, dict[str, Any]] = {}
    for row in connection.execute(
        "SELECT source_id, url, title, publisher FROM sources"
    ):
        result[row["source_id"]] = {
            "source_id": row["source_id"],
            "url": row["url"] or "",
            "title": row["title"] or "",
            "publisher": row["publisher"] or "",
        }
    return result


def _load_latest_snapshots(
    connection: sqlite3.Connection,
) -> dict[str, dict[str, Any]]:
    latest: dict[str, dict[str, Any]] = {}
    for row in connection.execute(
        "SELECT snapshot_id, document_id, features, captured_at FROM snapshots"
    ):
        document_id = row["document_id"]
        candidate = (_text(row["captured_at"]), _text(row["snapshot_id"]))
        current = latest.get(document_id)
        if current is None or candidate > (current["captured_at"], current["snapshot_id"]):
            latest[document_id] = {
                "captured_at": candidate[0],
                "snapshot_id": candidate[1],
                "features": _features_dict(row["features"]),
            }
    return latest


def _refresh_card(
    connection: sqlite3.Connection,
    document_id: str,
    cards_dir: Path,
) -> Path:
    document_row = connection.execute(
        """
        SELECT document_id, source_id, title, canonical_url, maturity_state,
               commercial_score, evidence_confidence, route, approval_status,
               created_at, updated_at
        FROM documents
        WHERE document_id = ?
        """,
        (document_id,),
    ).fetchone()
    if document_row is None:
        raise DocumentNotFoundError(document_id)
    source_row = connection.execute(
        """
        SELECT source_id, url, title, publisher, retrieved_at, raw_metadata
        FROM sources
        WHERE source_id = ?
        """,
        (document_row["source_id"],),
    ).fetchone()
    source = _source_from_row(source_row, document_row["source_id"])
    document = _document_from_row(document_row)
    snapshots = _load_document_snapshots(connection, document_id)
    body = _render_markdown_card(
        document=document,
        source=source,
        snapshots=snapshots,
        exported_at=decision_timestamp(),
    )
    path = Path(cards_dir) / card_filename(document_id)
    write_text(path, body)
    return path


def _document_from_row(row: sqlite3.Row) -> DocumentRecord:
    return DocumentRecord(
        document_id=row["document_id"],
        source_id=row["source_id"] or "",
        title=row["title"] or "",
        canonical_url=row["canonical_url"] or "",
        maturity_state=row["maturity_state"],
        commercial_score=_score(row["commercial_score"]),
        evidence_confidence=row["evidence_confidence"],
        route=row["route"],
        approval_status=row["approval_status"],
        created_at=row["created_at"] or "",
        updated_at=row["updated_at"] or "",
    )


def _source_from_row(row: Optional[sqlite3.Row], source_id: str) -> SourceRecord:
    if row is None:
        return SourceRecord(source_id=source_id, url="")
    metadata = _raw_metadata_dict(row["raw_metadata"])
    return SourceRecord(
        source_id=row["source_id"],
        url=row["url"] or "",
        title=row["title"] or "",
        publisher=row["publisher"] or "",
        retrieved_at=row["retrieved_at"] or "",
        raw_metadata=metadata,
    )


def _load_document_snapshots(
    connection: sqlite3.Connection, document_id: str
) -> list[ContentSnapshot]:
    rows = connection.execute(
        """
        SELECT snapshot_id, document_id, sha256, text_fingerprint, content,
               price, features, captured_at, change_kind
        FROM snapshots
        WHERE document_id = ?
        """,
        (document_id,),
    ).fetchall()
    items = [
        ContentSnapshot(
            snapshot_id=row["snapshot_id"],
            document_id=row["document_id"],
            sha256=row["sha256"],
            text_fingerprint=row["text_fingerprint"],
            content=row["content"] or "",
            price=row["price"],
            features=row["features"],
            captured_at=row["captured_at"] or "",
            change_kind=row["change_kind"] or "",
            is_duplicate=False,
        )
        for row in rows
    ]
    items.sort(key=lambda item: (item.captured_at, item.snapshot_id))
    return items


def _features_dict(value: Any) -> dict[str, Any]:
    parsed = _parse_json_field(value)
    return dict(parsed) if isinstance(parsed, dict) else {}


def _raw_metadata_dict(value: Any) -> dict[str, Any]:
    parsed = _parse_json_field(value)
    return dict(parsed) if isinstance(parsed, dict) else {}


def _parse_json_field(value: Any) -> Any:
    if value in (None, ""):
        return None
    if isinstance(value, (dict, list)):
        return value
    if isinstance(value, (bytes, bytearray)):
        value = value.decode("utf-8")
    try:
        return json.loads(value)
    except (TypeError, ValueError):
        return None


def _source_ids_of(value: Any) -> list[str]:
    if value in (None, ""):
        return []
    if isinstance(value, str):
        parsed = _parse_json_field(value)
        if parsed is not None:
            value = parsed
        else:
            text = value.strip()
            return [text] if text else []
    if isinstance(value, Mapping):
        for key in ("source_ids", "ids"):
            if key in value:
                return _source_ids_of(value.get(key))
        return []
    if isinstance(value, Iterable) and not isinstance(value, (bytes, bytearray)):
        result: list[str] = []
        for item in value:
            text = _text(item)
            if text and text not in result:
                result.append(text)
        return result
    text = _text(value)
    return [text] if text else []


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
    "STATUS_APPROVED",
    "STATUS_PENDING_HUMAN",
    "STATUS_REJECTED",
    "DocumentNotFoundError",
    "PendingRecord",
    "READ_ENCODING",
    "WRITE_ENCODING",
    "approve",
    "approve_all_r1",
    "card_filename",
    "decision_timestamp",
    "format_pending_list",
    "get_decision",
    "list_pending",
    "main",
    "read_text",
    "reject",
    "write_text",
]


if __name__ == "__main__":
    raise SystemExit(main())
