"""Dynamic pack orchestration and executive-brief generation for GIIE V2.0.

Zero-memory CLI:

    python scripts/giie_batch_orchestrator.py --data-dir <data_dir> --db <sqlite_path>
        --cards-dir <md_dir> --raw-json <raw_pub_json> --governed-json <gov_pub_json>
        --brief-md <brief_md_path> [--only-approved]

Discovers GIIE-TASK-*.json files in --data-dir (the directory itself, not
nested vendor trees), sorts them by filename lexicographical order, and
runs the sealed pipeline: import every pack, export a raw AASDS
publication (ledger plus all discovered packs so secondary sources can
be backfilled), filter out rejected (or unapproved) records, and write a
Markdown executive brief.

--only-approved is forwarded only to the publication filter. Default
filter mode drops REJECTED and keeps APPROVED, PENDING_HUMAN, and
exemption R4. Strict mode keeps only APPROVED and exemption R4.

The brief is written with encoding="utf-8" and no BOM. Event and source
totals come from the governed publication JSON. Approval-status counts
come from the SQLite ledger, with human_gate_decisions winning over
documents.approval_status, so REJECTED records remain visible in the
brief after they have been removed from the governed JSON. The top-10
R1/R2 action list includes only PENDING_HUMAN items that still appear
in the governed publication.

Text file reads always use encoding="utf-8-sig".
Text file writes always use encoding="utf-8".
"""

from __future__ import annotations

import argparse
import fnmatch
import json
import sqlite3
import sys
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Mapping, Optional, Sequence, Union


_SCRIPTS_DIR = Path(__file__).resolve().parent
if str(_SCRIPTS_DIR) not in sys.path:
    sys.path.insert(0, str(_SCRIPTS_DIR))

from giie_batch_importer import import_intelligence_pack  # noqa: E402
from giie_publication_filter import (  # noqa: E402
    STATUS_APPROVED,
    STATUS_NOT_REQUIRED,
    STATUS_PENDING_HUMAN,
    STATUS_REJECTED,
    filter_publication,
    load_approval_index,
    load_publication_json,
    resolve_event_status,
    write_filtered_json,
)
from giie_to_aasds_exporter import export_to_aasds, write_aasds_json  # noqa: E402


READ_ENCODING = "utf-8-sig"
WRITE_ENCODING = "utf-8"

EXIT_OK = 0
EXIT_USAGE = 2

PACK_PATTERN = "GIIE-TASK-*.json"

DOMAIN_P1 = "P1_CULTURE_TOURISM"
DOMAIN_P2 = "P2_TECH_AI"
DOMAIN_P3 = "P3_FINANCE_MACRO"
KNOWN_DOMAINS = (DOMAIN_P1, DOMAIN_P2, DOMAIN_P3)
DOMAIN_UNKNOWN = "UNKNOWN"

ROUTE_R1 = "R1_WEAPON_UPGRADE"
ROUTE_R2 = "R2_OPP_VALIDATION"
ROUTE_R3 = "R3_INTEL_PRODUCT"
ROUTE_R4 = "R4_ARCHIVE_WATCH"
KNOWN_ROUTES = (ROUTE_R1, ROUTE_R2, ROUTE_R3, ROUTE_R4)
ROUTE_UNKNOWN = "UNKNOWN"
PENDING_ACTION_ROUTES = frozenset({ROUTE_R1, ROUTE_R2})

STATUS_OTHER = "OTHER"
KNOWN_STATUSES = (
    STATUS_APPROVED,
    STATUS_PENDING_HUMAN,
    STATUS_REJECTED,
    STATUS_NOT_REQUIRED,
)

TOP_PENDING_LIMIT = 10

PathLike = Union[str, Path]


@dataclass
class ActionItem:
    """One pending R1/R2 item still present in the governed publication."""

    document_id: str
    title: str
    route: str
    commercial_score: Optional[int]
    evidence_confidence: Optional[str]
    source_link: str = ""

    def to_dict(self) -> dict[str, Any]:
        return {
            "document_id": self.document_id,
            "title": self.title,
            "route": self.route,
            "commercial_score": self.commercial_score,
            "evidence_confidence": self.evidence_confidence,
            "source_link": self.source_link,
        }


@dataclass
class BriefStats:
    """Counts and action items used to render the executive brief."""

    packs: list[str] = field(default_factory=list)
    source_count: int = 0
    event_count: int = 0
    domain_counts: dict[str, int] = field(default_factory=dict)
    route_counts: dict[str, int] = field(default_factory=dict)
    approval_counts: dict[str, int] = field(default_factory=dict)
    top_actions: list[ActionItem] = field(default_factory=list)

    def to_dict(self) -> dict[str, Any]:
        return {
            "packs": list(self.packs),
            "source_count": self.source_count,
            "event_count": self.event_count,
            "domain_counts": dict(self.domain_counts),
            "route_counts": dict(self.route_counts),
            "approval_counts": dict(self.approval_counts),
            "top_actions": [item.to_dict() for item in self.top_actions],
        }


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


def discover_packs(data_dir: PathLike) -> list[Path]:
    """Return GIIE-TASK-*.json files in data_dir, sorted by filename.

    Discovery is not recursive: only the directory itself is scanned, not
    nested vendor trees. A missing directory, an empty directory, or a
    directory with no matching files raises ValueError.
    """
    root = Path(data_dir)
    if not root.is_dir():
        raise ValueError(
            "data directory not found or is not a directory: {0}".format(root)
        )
    packs = sorted(
        (
            path
            for path in root.iterdir()
            if path.is_file() and fnmatch.fnmatch(path.name, PACK_PATTERN)
        ),
        key=lambda path: path.name,
    )
    if not packs:
        raise ValueError(
            "no GIIE-TASK-*.json packs found in {0}".format(root)
        )
    return packs


def _text(value: Any) -> str:
    if value is None:
        return ""
    return str(value).strip()


def _optional_text(value: Any) -> Optional[str]:
    text = _text(value)
    return text or None


def _as_mapping_list(value: Any) -> list[dict[str, Any]]:
    if not isinstance(value, list):
        return []
    return [item for item in value if isinstance(item, dict)]


def _as_int_score(value: Any) -> Optional[int]:
    if value is None or value == "":
        return None
    if isinstance(value, bool):
        return None
    if isinstance(value, int):
        return value
    if isinstance(value, float) and value == int(value):
        return int(value)
    return None


def _table_exists(connection: sqlite3.Connection, name: str) -> bool:
    row = connection.execute(
        "SELECT 1 FROM sqlite_master WHERE type = 'table' AND name = ?",
        (name,),
    ).fetchone()
    return row is not None


def load_document_details(db_path: PathLike) -> dict[str, dict[str, Any]]:
    """Load ledger document rows plus a source URL when one exists.

    Missing fields are left blank. No scores, titles, or URLs are invented.
    """
    destination = Path(db_path)
    if not destination.is_file():
        raise FileNotFoundError("SQLite ledger not found: {0}".format(destination))
    connection = sqlite3.connect(destination)
    connection.row_factory = sqlite3.Row
    try:
        if not _table_exists(connection, "documents"):
            return {}
        has_sources = _table_exists(connection, "sources")
        query = """
            SELECT
                documents.document_id AS document_id,
                documents.title AS title,
                documents.route AS route,
                documents.commercial_score AS commercial_score,
                documents.evidence_confidence AS evidence_confidence,
                documents.source_id AS source_id,
                documents.canonical_url AS canonical_url
            FROM documents
        """
        rows = connection.execute(query).fetchall()
        urls: dict[str, str] = {}
        if has_sources:
            for source in connection.execute(
                "SELECT source_id, url FROM sources"
            ):
                source_id = _text(source["source_id"])
                url = _text(source["url"])
                if source_id and url:
                    urls[source_id] = url
    finally:
        connection.close()

    details: dict[str, dict[str, Any]] = {}
    for row in rows:
        document_id = _text(row["document_id"])
        if not document_id:
            continue
        source_id = _text(row["source_id"])
        source_link = urls.get(source_id) or _text(row["canonical_url"])
        details[document_id] = {
            "document_id": document_id,
            "title": _text(row["title"]),
            "route": _optional_text(row["route"]),
            "commercial_score": _as_int_score(row["commercial_score"]),
            "evidence_confidence": _optional_text(row["evidence_confidence"]),
            "source_id": source_id or None,
            "source_link": source_link,
        }
    return details


def count_domain_distribution(events: Sequence[Mapping[str, Any]]) -> dict[str, int]:
    """Count governed events by domain_priority.

    Only P1_CULTURE_TOURISM, P2_TECH_AI, and P3_FINANCE_MACRO are
    recognized. A missing or unknown value is counted under UNKNOWN.
    All four keys are always present, including zeros.
    """
    counts = {key: 0 for key in KNOWN_DOMAINS}
    counts[DOMAIN_UNKNOWN] = 0
    for event in events:
        token = _text(event.get("domain_priority"))
        if token in KNOWN_DOMAINS:
            counts[token] += 1
        else:
            counts[DOMAIN_UNKNOWN] += 1
    return counts


def count_route_distribution(
    events: Sequence[Mapping[str, Any]],
    ledger_routes: Optional[Mapping[str, Optional[str]]] = None,
) -> dict[str, int]:
    """Count governed events by commercial route.

    The event category is used first; if it is blank, the ledger route
    for event_id is used. Only R1-R4 standard codes are counted as named
    buckets. Any other or missing value is counted under UNKNOWN.
    All five keys are always present, including zeros.
    """
    routes = dict(ledger_routes or {})
    counts = {key: 0 for key in KNOWN_ROUTES}
    counts[ROUTE_UNKNOWN] = 0
    for event in events:
        route = _text(event.get("category"))
        if not route:
            route = _text(routes.get(_text(event.get("event_id"))))
        if route in KNOWN_ROUTES:
            counts[route] += 1
        else:
            counts[ROUTE_UNKNOWN] += 1
    return counts


def count_approval_statuses(
    index: Mapping[str, Mapping[str, Optional[str]]]
) -> dict[str, int]:
    """Count every ledger / side-table row by resolved approval_status.

    The four standard statuses are always present. Any other or missing
    value is accumulated under OTHER and included only when the count
    is greater than zero.
    """
    counts = {key: 0 for key in KNOWN_STATUSES}
    other = 0
    for row in index.values():
        status = _optional_text((row or {}).get("approval_status"))
        if status in counts:
            counts[status] += 1
        else:
            other += 1
    if other:
        counts[STATUS_OTHER] = other
    return counts


def _publication_source_urls(payload: Mapping[str, Any]) -> dict[str, str]:
    urls: dict[str, str] = {}
    for source in _as_mapping_list(payload.get("sources")):
        source_id = _text(source.get("source_id"))
        url = _text(source.get("url"))
        if source_id and url and source_id not in urls:
            urls[source_id] = url
    return urls


def _action_sort_key(item: ActionItem) -> tuple[int, int, str]:
    if item.commercial_score is None:
        score_bucket, score_value = 1, 0
    else:
        score_bucket, score_value = 0, -int(item.commercial_score)
    return (score_bucket, score_value, item.document_id)


def select_top_pending_actions(
    events: Sequence[Mapping[str, Any]],
    index: Mapping[str, Mapping[str, Optional[str]]],
    details: Mapping[str, Mapping[str, Any]],
    publication_urls: Optional[Mapping[str, str]] = None,
    limit: int = TOP_PENDING_LIMIT,
) -> list[ActionItem]:
    """Select pending-in-publication R1/R2 items for the brief.

    An item is included only when all of the following are true:
    it appears in the governed events list, the resolved approval
    status (side table first) is PENDING_HUMAN, and the route is
    R1_WEAPON_UPGRADE or R2_OPP_VALIDATION. Items are sorted by
    commercial_score descending, with missing scores last, then by
    document_id ascending. At most `limit` items are returned.
    """
    urls = dict(publication_urls or {})
    selected: list[ActionItem] = []
    for event in events:
        event_id = _text(event.get("event_id"))
        if not event_id:
            continue
        resolved = resolve_event_status(event, index)
        if resolved.get("approval_status") != STATUS_PENDING_HUMAN:
            continue
        detail = details.get(event_id) or {}
        route = (
            _optional_text(resolved.get("route"))
            or _optional_text(event.get("category"))
            or _optional_text(detail.get("route"))
        )
        if route not in PENDING_ACTION_ROUTES:
            continue
        source_ref = _text(event.get("source_ref")) or _text(detail.get("source_id"))
        source_link = (
            _text(detail.get("source_link"))
            or _text(urls.get(source_ref))
        )
        title = _text(event.get("title")) or _text(detail.get("title"))
        selected.append(
            ActionItem(
                document_id=event_id,
                title=title,
                route=route,
                commercial_score=_as_int_score(detail.get("commercial_score")),
                evidence_confidence=_optional_text(detail.get("evidence_confidence")),
                source_link=source_link,
            )
        )
    selected.sort(key=_action_sort_key)
    return selected[: max(0, int(limit))]


def collect_brief_stats(
    payload: Mapping[str, Any],
    db_path: PathLike,
    pack_names: Sequence[str],
    limit: int = TOP_PENDING_LIMIT,
) -> BriefStats:
    """Build brief statistics from a governed publication and the ledger."""
    events = _as_mapping_list(payload.get("events"))
    sources = _as_mapping_list(payload.get("sources"))
    index = load_approval_index(db_path)
    details = load_document_details(db_path)
    ledger_routes = {
        document_id: row.get("route") for document_id, row in index.items()
    }
    return BriefStats(
        packs=[str(name) for name in pack_names],
        source_count=len(sources),
        event_count=len(events),
        domain_counts=count_domain_distribution(events),
        route_counts=count_route_distribution(events, ledger_routes),
        approval_counts=count_approval_statuses(index),
        top_actions=select_top_pending_actions(
            events,
            index,
            details,
            publication_urls=_publication_source_urls(payload),
            limit=limit,
        ),
    )


def render_brief(
    payload: Mapping[str, Any],
    db_path: PathLike,
    pack_names: Sequence[str],
    stats: Optional[BriefStats] = None,
) -> str:
    """Render the executive Markdown brief (utf-8, no BOM when written)."""
    model = stats or collect_brief_stats(payload, db_path, pack_names)
    lines: list[str] = []
    lines.append("# GIIE \u9ad8\u7ba1\u51b3\u7b56\u7b80\u62a5")
    lines.append("")
    lines.append(
        "\u672c\u7b80\u62a5\u57fa\u4e8e\u53d7\u63a7\u6cbb\u7406\u51fa\u7248\u7ed3\u679c\u4e0e SQLite "
        "\u8d26\u672c\u751f\u6210\u3002\u5ba1\u6279\u72b6\u6001\u4ee5 `human_gate_decisions` "
        "\u4fa7\u8868\u4f18\u5148\u4e8e `documents.approval_status`\u3002"
        "\u4e8b\u4ef6\u6570\u4e0e\u4fe1\u6e90\u6570\u53d6\u81ea\u8fc7\u6ee4\u540e\u7684\u53d7\u63a7\u6cbb\u7406 JSON\uff1b"
        "`REJECTED` \u7b49\u5ba1\u6279\u7edf\u8ba1\u53d6\u81ea\u8d26\u672c\uff08\u542b\u5df2\u88ab\u8fc7\u6ee4\u51fa\u51fa\u7248\u7a3f\u7684\u8bb0\u5f55\uff09\u3002"
    )
    lines.append("")
    lines.append("## \u5df2\u63a5\u5165\u60c5\u62a5\u5305")
    lines.append("")
    lines.append(
        "\u5171 {0} \u5305\uff0c\u6309\u6587\u4ef6\u540d\u5347\u5e8f\uff1a".format(len(model.packs))
    )
    lines.append("")
    if model.packs:
        for index, name in enumerate(model.packs, start=1):
            lines.append("{0}. `{1}`".format(index, name))
    else:
        lines.append("- (\u65e0)")
    lines.append("")
    lines.append("## \u51fa\u7248\u89c4\u6a21\uff08\u53d7\u63a7\u6cbb\u7406 JSON\uff09")
    lines.append("")
    lines.append("- \u603b\u4fe1\u6e90\u6570\uff1a{0}".format(model.source_count))
    lines.append("- \u6709\u6548\u4e8b\u4ef6\u6570\uff1a{0}".format(model.event_count))
    lines.append("")
    lines.append("## \u9886\u57df\u4f18\u5148\u7ea7\u5206\u5e03")
    lines.append("")
    lines.append(
        "\u7edf\u8ba1\u5bf9\u8c61\u4e3a\u53d7\u63a7\u6cbb\u7406 JSON \u4e2d\u7684\u4e8b\u4ef6\u3002"
        "\u672a\u77e5\u6216\u7f3a\u5931\u7684 `domain_priority` \u8ba1\u5165 `UNKNOWN`\u3002"
    )
    lines.append("")
    for key in KNOWN_DOMAINS + (DOMAIN_UNKNOWN,):
        lines.append("- `{0}`\uff1a{1}".format(key, model.domain_counts.get(key, 0)))
    lines.append("")
    lines.append("## \u5546\u4e1a\u8def\u7531\u5206\u5e03")
    lines.append("")
    lines.append(
        "\u7edf\u8ba1\u5bf9\u8c61\u4e3a\u53d7\u63a7\u6cbb\u7406 JSON \u4e2d\u7684\u4e8b\u4ef6\u3002"
        "\u8def\u7531\u53d6\u4e8b\u4ef6 `category`\uff0c\u82e5\u7f3a\u5931\u5219\u56de\u9000\u8d26\u672c `route`\u3002"
        "\u975e\u6807\u51c6\u8def\u7531\u8ba1\u5165 `UNKNOWN`\u3002"
    )
    lines.append("")
    for key in KNOWN_ROUTES + (ROUTE_UNKNOWN,):
        lines.append("- `{0}`\uff1a{1}".format(key, model.route_counts.get(key, 0)))
    lines.append("")
    lines.append("## \u5ba1\u6279\u72b6\u6001\u7edf\u8ba1")
    lines.append("")
    lines.append(
        "\u7edf\u8ba1\u5bf9\u8c61\u4e3a\u8d26\u672c\u4e2d\u7684\u5168\u90e8\u6587\u6863\uff08`human_gate_decisions` \u4f18\u5148\uff09\u3002"
        "\u56e0\u6b64 `REJECTED` \u5373\u4f7f\u5df2\u4ece\u53d7\u63a7\u6cbb\u7406 JSON \u4e2d\u5254\u9664\uff0c\u4ecd\u8ba1\u5165\u672c\u8868\u3002"
    )
    lines.append("")
    status_keys = list(KNOWN_STATUSES)
    if STATUS_OTHER in model.approval_counts:
        status_keys.append(STATUS_OTHER)
    for key in status_keys:
        lines.append("- `{0}`\uff1a{1}".format(key, model.approval_counts.get(key, 0)))
    lines.append("")
    lines.append(
        "## \u5f85\u5ba1 R1/R2 \u884c\u52a8\u9879\uff08\u8bc4\u5206\u6700\u9ad8\u524d {0} \u6761\uff09".format(
            TOP_PENDING_LIMIT
        )
    )
    lines.append("")
    lines.append(
        "\u4ec5\u5217\u5165\u53d7\u63a7\u6cbb\u7406 JSON \u4e2d\u3001\u72b6\u6001\u4e3a `PENDING_HUMAN`\u3001"
        "\u4e14\u8def\u7531\u4e3a `R1_WEAPON_UPGRADE` \u6216 `R2_OPP_VALIDATION` \u7684\u4e8b\u4ef6\uff0c"
        "\u6309 `commercial_score` \u964d\u5e8f\u3001`document_id` \u5347\u5e8f\u3002"
        "\u5728 `--only-approved` \u6a21\u5f0f\u4e0b\uff0c\u5f85\u5ba1 R1/R2 \u4e0d\u518d\u51fa\u73b0\u5728\u51fa\u7248\u7a3f\u4e2d\uff0c"
        "\u56e0\u6b64\u4e5f\u4e0d\u518d\u5217\u5165\u672c\u6e05\u5355\u3002"
    )
    lines.append("")
    if not model.top_actions:
        lines.append(
            "\u5f53\u524d\u6ca1\u6709\u5f85\u5ba1\u7684 R1/R2 \u884c\u52a8\u9879\u3002"
        )
    else:
        for offset, item in enumerate(model.top_actions, start=1):
            lines.append("### {0}. `{1}`".format(offset, item.document_id))
            lines.append("")
            title = item.title if item.title else ""
            score = (
                "" if item.commercial_score is None else str(item.commercial_score)
            )
            confidence = item.evidence_confidence or ""
            lines.append("- \u6807\u9898\uff1a{0}".format(title))
            lines.append("- \u8def\u7531\uff1a`{0}`".format(item.route))
            lines.append("- commercial_score\uff1a{0}".format(score))
            lines.append("- evidence_confidence\uff1a{0}".format(confidence))
            if item.source_link:
                lines.append("- \u4fe1\u6e90\uff1a{0}".format(item.source_link))
            lines.append("")
        if lines[-1] != "":
            lines.append("")
    text = "\n".join(lines).rstrip() + "\n"
    return text


def orchestrate(
    data_dir: PathLike,
    db_path: PathLike,
    cards_dir: PathLike,
    raw_json: PathLike,
    governed_json: PathLike,
    brief_md: PathLike,
    only_approved: bool = False,
) -> dict[str, Any]:
    """Discover packs, import, export, filter, and write the brief.

    Discovery runs first. If it fails, no output files are written.
    """
    packs = discover_packs(data_dir)
    pack_names = [path.name for path in packs]
    for pack in packs:
        import_intelligence_pack(pack, db_path, cards_dir)
    raw_payload = export_to_aasds(db_path=db_path, input_paths=packs)
    raw_path = write_aasds_json(raw_payload, raw_json)
    raw_loaded = load_publication_json(raw_path)
    governed_payload = filter_publication(
        raw_loaded,
        db_path,
        only_approved=only_approved,
    )
    governed_path = write_filtered_json(governed_payload, governed_json)
    stats = collect_brief_stats(governed_payload, db_path, pack_names)
    brief_text = render_brief(
        governed_payload,
        db_path,
        pack_names,
        stats=stats,
    )
    brief_path = Path(brief_md)
    write_text(brief_path, brief_text)
    return {
        "packs": [str(path) for path in packs],
        "pack_names": pack_names,
        "raw_json": str(raw_path),
        "governed_json": str(governed_path),
        "brief_md": str(brief_path),
        "only_approved": bool(only_approved),
        "source_count": stats.source_count,
        "event_count": stats.event_count,
        "domain_counts": dict(stats.domain_counts),
        "route_counts": dict(stats.route_counts),
        "approval_counts": dict(stats.approval_counts),
        "top_actions": [item.to_dict() for item in stats.top_actions],
        "stats": stats,
    }


def run_orchestration(
    data_dir: PathLike,
    db_path: PathLike,
    cards_dir: PathLike,
    raw_json: PathLike,
    governed_json: PathLike,
    brief_md: PathLike,
    only_approved: bool = False,
) -> dict[str, Any]:
    """Alias for orchestrate()."""
    return orchestrate(
        data_dir=data_dir,
        db_path=db_path,
        cards_dir=cards_dir,
        raw_json=raw_json,
        governed_json=governed_json,
        brief_md=brief_md,
        only_approved=only_approved,
    )


def format_success(result: Mapping[str, Any]) -> str:
    """Render a short ASCII success summary for stdout."""
    return (
        "packs: {0}\n"
        "events: {1}\n"
        "sources: {2}\n"
        "brief: {3}\n".format(
            len(result.get("pack_names") or result.get("packs") or []),
            int(result.get("event_count") or 0),
            int(result.get("source_count") or 0),
            result.get("brief_md") or "",
        )
    )


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        description=(
            "Discover GIIE-TASK-*.json packs, import, export, filter, "
            "and write an executive Markdown brief."
        )
    )
    parser.add_argument("--data-dir", required=True, dest="data_dir", help="Directory of GIIE-TASK-*.json packs")
    parser.add_argument("--db", required=True, dest="db", help="Path to the SQLite ledger")
    parser.add_argument("--cards-dir", required=True, dest="cards_dir", help="Destination directory for Markdown cards")
    parser.add_argument("--raw-json", required=True, dest="raw_json", help="Destination path for the raw AASDS JSON")
    parser.add_argument(
        "--governed-json",
        required=True,
        dest="governed_json",
        help="Destination path for the filtered governed JSON",
    )
    parser.add_argument("--brief-md", required=True, dest="brief_md", help="Destination path for the executive brief")
    parser.add_argument(
        "--only-approved",
        action="store_true",
        dest="only_approved",
        help="Keep only APPROVED and exemption R4 records in the governed JSON",
    )
    return parser


def main(argv: Optional[Sequence[str]] = None) -> int:
    parser = build_parser()
    args = parser.parse_args(list(argv) if argv is not None else None)
    try:
        result = orchestrate(
            data_dir=args.data_dir,
            db_path=args.db,
            cards_dir=args.cards_dir,
            raw_json=args.raw_json,
            governed_json=args.governed_json,
            brief_md=args.brief_md,
            only_approved=args.only_approved,
        )
    except FileNotFoundError as exc:
        sys.stderr.write("ERROR: {0}\n".format(exc))
        sys.stderr.flush()
        return EXIT_USAGE
    except (OSError, ValueError, sqlite3.Error, json.JSONDecodeError) as exc:
        sys.stderr.write("ERROR: {0}\n".format(exc))
        sys.stderr.flush()
        return EXIT_USAGE
    sys.stdout.write(format_success(result))
    sys.stdout.flush()
    return EXIT_OK


__all__ = [
    "DOMAIN_P1",
    "DOMAIN_P2",
    "DOMAIN_P3",
    "DOMAIN_UNKNOWN",
    "EXIT_OK",
    "EXIT_USAGE",
    "PACK_PATTERN",
    "READ_ENCODING",
    "ROUTE_R1",
    "ROUTE_R2",
    "ROUTE_R3",
    "ROUTE_R4",
    "ROUTE_UNKNOWN",
    "STATUS_APPROVED",
    "STATUS_NOT_REQUIRED",
    "STATUS_OTHER",
    "STATUS_PENDING_HUMAN",
    "STATUS_REJECTED",
    "TOP_PENDING_LIMIT",
    "WRITE_ENCODING",
    "ActionItem",
    "BriefStats",
    "build_parser",
    "collect_brief_stats",
    "count_approval_statuses",
    "count_domain_distribution",
    "count_route_distribution",
    "discover_packs",
    "format_success",
    "load_document_details",
    "main",
    "orchestrate",
    "read_text",
    "render_brief",
    "run_orchestration",
    "select_top_pending_actions",
    "write_text",
]


if __name__ == "__main__":
    raise SystemExit(main())
