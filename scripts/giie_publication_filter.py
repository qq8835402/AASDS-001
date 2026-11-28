"""Post-filter AASDS publication JSON through the GIIE human approval gate.

Reads an already-exported publication object (publication_meta, sources,
events) and a GIIE SQLite ledger, then writes a filtered JSON file. This
module does not import packs and does not call the sealed exporter, so a
later INSERT OR REPLACE cannot reset approval_status mid-filter.

Status resolution consults human_gate_decisions first when that side
table exists; otherwise it uses documents.approval_status and
documents.route. REJECTED events are dropped in every mode, including a
rejected former R4_ARCHIVE_WATCH record. Default mode also keeps
APPROVED, PENDING_HUMAN, exemption R4, and events that are absent from
the ledger. Strict --only-approved mode keeps only APPROVED and
exemption R4 (NOT_REQUIRED / R4_ARCHIVE_WATCH) events.

Text file reads always use encoding="utf-8-sig".
Text file writes always use encoding="utf-8".
"""

from __future__ import annotations

import argparse
import json
import sqlite3
import sys
from pathlib import Path
from typing import Any, Mapping, Optional, Sequence, Union


READ_ENCODING = "utf-8-sig"
WRITE_ENCODING = "utf-8"

STATUS_PENDING_HUMAN = "PENDING_HUMAN"
STATUS_APPROVED = "APPROVED"
STATUS_REJECTED = "REJECTED"
STATUS_NOT_REQUIRED = "NOT_REQUIRED"

ROUTE_R4 = "R4_ARCHIVE_WATCH"

PathLike = Union[str, Path]


def read_text(path: PathLike) -> str:
    """Read a text file with encoding="utf-8-sig" (BOM-tolerant)."""
    with open(path, "r", encoding="utf-8-sig") as handle:
        return handle.read()


def write_text(path: PathLike, content: str) -> None:
    """Write a text file with encoding="utf-8"."""
    destination = Path(path)
    destination.parent.mkdir(parents=True, exist_ok=True)
    with open(destination, "w", encoding="utf-8", newline="\n") as handle:
        handle.write(content)


def load_publication_json(path: PathLike) -> dict[str, Any]:
    """Load a publication object from JSON using encoding="utf-8-sig"."""
    destination = Path(path)
    if not destination.is_file():
        raise FileNotFoundError("input JSON not found: {0}".format(destination))
    try:
        payload = json.loads(read_text(destination))
    except json.JSONDecodeError as exc:
        raise ValueError(
            "unreadable JSON: {0}: {1}".format(destination, exc)
        ) from exc
    if not isinstance(payload, dict):
        raise ValueError(
            "publication JSON must be an object: {0}".format(destination)
        )
    return payload


def write_filtered_json(payload: Mapping[str, Any], output_path: PathLike) -> Path:
    """Write publication JSON with encoding="utf-8" and ensure_ascii=False."""
    if WRITE_ENCODING != "utf-8":
        raise RuntimeError("write encoding drifted from utf-8")
    text = json.dumps(payload, ensure_ascii=False, indent=2) + "\n"
    destination = Path(output_path)
    write_text(destination, text)
    return destination


def load_approval_index(db_path: PathLike) -> dict[str, dict[str, Optional[str]]]:
    """Return document_id -> {approval_status, route, decision_source}.

    Side-table decisions win over documents.approval_status when present.
    A missing human_gate_decisions table is treated as no side-table rows.
    """
    connection = _connect(db_path)
    try:
        if not _table_exists(connection, "documents"):
            raise ValueError(
                "documents table not found in ledger: {0}".format(Path(db_path))
            )
        documents = {
            _text(row["document_id"]): {
                "approval_status": _optional_text(row["approval_status"]),
                "route": _optional_text(row["route"]),
            }
            for row in connection.execute(
                "SELECT document_id, approval_status, route FROM documents"
            )
            if _text(row["document_id"])
        }
        decisions: dict[str, str] = {}
        if _table_exists(connection, "human_gate_decisions"):
            for row in connection.execute(
                "SELECT document_id, approval_status FROM human_gate_decisions"
            ):
                document_id = _text(row["document_id"])
                status = _optional_text(row["approval_status"])
                if document_id and status is not None:
                    decisions[document_id] = status
    finally:
        connection.close()

    index: dict[str, dict[str, Optional[str]]] = {}
    for document_id, row in documents.items():
        if document_id in decisions:
            index[document_id] = {
                "approval_status": decisions[document_id],
                "route": row["route"],
                "decision_source": "side_table",
            }
        else:
            index[document_id] = {
                "approval_status": row["approval_status"],
                "route": row["route"],
                "decision_source": "documents",
            }
    for document_id, status in decisions.items():
        if document_id not in index:
            index[document_id] = {
                "approval_status": status,
                "route": None,
                "decision_source": "side_table",
            }
    return index


def resolve_event_status(
    event: Mapping[str, Any],
    index: Mapping[str, Mapping[str, Optional[str]]],
) -> dict[str, Optional[str]]:
    """Map a publication event to a resolved ledger status.

    event_id is the sealed exporter's document_id. No alternate id is
    invented when the event is absent from the ledger and the side table.
    """
    event_id = _text(event.get("event_id"))
    if event_id and event_id in index:
        resolved = dict(index[event_id])
        resolved["event_id"] = event_id
        return resolved
    return {
        "event_id": event_id or None,
        "approval_status": None,
        "route": None,
        "decision_source": "missing",
    }


def is_exemption_r4(approval_status: Optional[str], route: Optional[str]) -> bool:
    """True when the record is an R4 archive-watch exemption."""
    return route == ROUTE_R4 or approval_status == STATUS_NOT_REQUIRED


def should_keep_event(
    event: Mapping[str, Any],
    index: Mapping[str, Mapping[str, Optional[str]]],
    only_approved: bool = False,
) -> bool:
    """Return True when the event survives the selected publication mode."""
    resolved = resolve_event_status(event, index)
    status = resolved.get("approval_status")
    route = resolved.get("route")
    if status == STATUS_REJECTED:
        return False
    if status == STATUS_APPROVED or is_exemption_r4(status, route):
        return True
    if only_approved:
        return False
    return True


def referenced_source_ids(events: Sequence[Mapping[str, Any]]) -> list[str]:
    """Collect source_ref values from remaining events, first-seen order."""
    seen: set[str] = set()
    ordered: list[str] = []
    for event in events:
        for source_id in _event_source_refs(event):
            if source_id not in seen:
                seen.add(source_id)
                ordered.append(source_id)
    return ordered


def filter_publication(
    payload: Mapping[str, Any],
    db_path: PathLike,
    only_approved: bool = False,
) -> dict[str, Any]:
    """Return a filtered copy of an AASDS publication object.

    publication_meta is copied unchanged. Remaining events and sources
    keep their relative input order. Sources no longer referenced by a
    kept event's source_ref are dropped. Source fields are not rewritten.
    """
    index = load_approval_index(db_path)
    events = _as_mapping_list(payload.get("events"))
    sources = _as_mapping_list(payload.get("sources"))
    kept_events = [
        event
        for event in events
        if should_keep_event(event, index, only_approved=only_approved)
    ]
    referenced = set(referenced_source_ids(kept_events))
    kept_sources = [
        source
        for source in sources
        if _text(source.get("source_id")) in referenced
    ]
    filtered = dict(payload)
    filtered["events"] = kept_events
    filtered["sources"] = kept_sources
    return filtered


def main(argv: Optional[Sequence[str]] = None) -> int:
    parser = argparse.ArgumentParser(
        description=(
            "Filter REJECTED (and optionally unapproved) events out of "
            "an already-exported AASDS publication JSON."
        )
    )
    parser.add_argument("--db", required=True, help="Path to the SQLite ledger")
    parser.add_argument(
        "--in-json",
        required=True,
        dest="in_json",
        help="Path to the already-exported AASDS publication JSON",
    )
    parser.add_argument(
        "--out-json",
        required=True,
        dest="out_json",
        help="Destination path for the filtered publication JSON",
    )
    parser.add_argument(
        "--only-approved",
        action="store_true",
        dest="only_approved",
        help="Keep only APPROVED and exemption R4 records",
    )
    args = parser.parse_args(list(argv) if argv is not None else None)
    try:
        payload = load_publication_json(args.in_json)
        filtered = filter_publication(
            payload,
            args.db,
            only_approved=args.only_approved,
        )
        output_path = write_filtered_json(filtered, args.out_json)
    except FileNotFoundError as exc:
        sys.stderr.write("ERROR: {0}\n".format(exc))
        sys.stderr.flush()
        return 2
    except (OSError, ValueError, sqlite3.Error) as exc:
        sys.stderr.write("ERROR: {0}\n".format(exc))
        sys.stderr.flush()
        return 2
    sys.stdout.write(
        "events: {0}\nsources: {1}\noutput: {2}\n".format(
            len(filtered.get("events") or []),
            len(filtered.get("sources") or []),
            output_path,
        )
    )
    sys.stdout.flush()
    return 0


def _connect(db_path: PathLike) -> sqlite3.Connection:
    destination = Path(db_path)
    if not destination.is_file():
        raise FileNotFoundError("SQLite ledger not found: {0}".format(destination))
    connection = sqlite3.connect(destination)
    connection.row_factory = sqlite3.Row
    return connection


def _table_exists(connection: sqlite3.Connection, name: str) -> bool:
    row = connection.execute(
        "SELECT 1 FROM sqlite_master WHERE type = 'table' AND name = ?",
        (name,),
    ).fetchone()
    return row is not None


def _as_mapping_list(value: Any) -> list[dict[str, Any]]:
    if not isinstance(value, list):
        return []
    return [item for item in value if isinstance(item, dict)]


def _event_source_refs(event: Mapping[str, Any]) -> list[str]:
    value = event.get("source_ref")
    if isinstance(value, str):
        text = value.strip()
        return [text] if text else []
    if isinstance(value, list):
        refs: list[str] = []
        for item in value:
            text = _text(item)
            if text and text not in refs:
                refs.append(text)
        return refs
    return []


def _text(value: Any) -> str:
    if value is None:
        return ""
    return str(value).strip()


def _optional_text(value: Any) -> Optional[str]:
    text = _text(value)
    return text or None


__all__ = [
    "READ_ENCODING",
    "ROUTE_R4",
    "STATUS_APPROVED",
    "STATUS_NOT_REQUIRED",
    "STATUS_PENDING_HUMAN",
    "STATUS_REJECTED",
    "WRITE_ENCODING",
    "filter_publication",
    "is_exemption_r4",
    "load_approval_index",
    "load_publication_json",
    "main",
    "read_text",
    "referenced_source_ids",
    "resolve_event_status",
    "should_keep_event",
    "write_filtered_json",
    "write_text",
]


if __name__ == "__main__":
    raise SystemExit(main())
