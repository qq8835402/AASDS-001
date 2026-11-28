"""Export validated GIIE ledger records into AASDS-001 publication JSON.

Reads the authoritative SQLite ledger (and optionally window-1 intelligence
packs imported through the sealed batch importer) and writes a publication
object with exactly three root keys: publication_meta, sources, and events.

Text reads go through the sealed engine helper read_text, which opens
files with encoding="utf-8-sig". Text writes go through write_text with
encoding="utf-8".
"""

from __future__ import annotations

import argparse
import json
import sqlite3
import sys
import tempfile
from pathlib import Path
from typing import Any, Iterable, Mapping, Optional, Sequence, Union


_SCRIPTS_DIR = Path(__file__).resolve().parent
if str(_SCRIPTS_DIR) not in sys.path:
    sys.path.insert(0, str(_SCRIPTS_DIR))

from giie_batch_importer import import_intelligence_pack  # noqa: E402
from giie_v2_engine import (  # noqa: E402
    READ_ENCODING,
    VALIDATED_STATES,
    WRITE_ENCODING,
    read_text,
    write_text,
)


PathLike = Union[str, Path]

DEFAULT_PUBLICATION_ID = "AASDS-001-GIIE-INTEL"
DEFAULT_TITLE = "AASDS-001 GIIE intelligence publication"
DEFAULT_BRAND_CODE = "AASDS-001"
DEFAULT_EDITION = "GIIE V2.0"

PRIORITY_P1 = "P1_CULTURE_TOURISM"
PRIORITY_P2 = "P2_TECH_AI"
PRIORITY_P3 = "P3_FINANCE_MACRO"
KNOWN_PRIORITIES = (PRIORITY_P1, PRIORITY_P2, PRIORITY_P3)
PRIORITY_RANK = {
    PRIORITY_P1: 0,
    PRIORITY_P2: 1,
    PRIORITY_P3: 2,
}

# Admission format pieces. The middle dot is U+00B7.
_ADMISSION_SCORE_SUFFIX = "\u5206"
_ADMISSION_SEPARATOR = " \u00b7 "
_ADMISSION_CONFIDENCE_SUFFIX = "\u7ea7\u4fe1\u6e90"

PACK_OPTIONAL_FIELDS = (
    "title_en",
    "date_range",
    "district",
    "season",
    "domain_priority",
    "domain",
    "priority",
)


def format_admission(score: Any, confidence: Any) -> str:
    """Render the dual-track admission string without inventing values.

    Both present: "{score}分 · {confidence}级信源"
    Score only:   "{score}分"
    Confidence only: "{confidence}级信源"
    Neither:      ""
    """
    score_text = _score_text(score)
    conf_text = _confidence_text(confidence)
    if score_text and conf_text:
        return (
            score_text
            + _ADMISSION_SCORE_SUFFIX
            + _ADMISSION_SEPARATOR
            + conf_text
            + _ADMISSION_CONFIDENCE_SUFFIX
        )
    if score_text:
        return score_text + _ADMISSION_SCORE_SUFFIX
    if conf_text:
        return conf_text + _ADMISSION_CONFIDENCE_SUFFIX
    return ""


def map_domain_priority(value: Any) -> str:
    """Map a raw field onto a domain priority token.

    Honors an explicit P1_CULTURE_TOURISM / P2_TECH_AI / P3_FINANCE_MACRO
    token when one is already present. Otherwise returns the default,
    P1_CULTURE_TOURISM. Does not infer a domain from product names.
    """
    token = _find_priority_token(value)
    return token if token is not None else PRIORITY_P1


def export_to_aasds(
    db_path: Optional[PathLike] = None,
    input_paths: Optional[Sequence[PathLike]] = None,
    title: Optional[str] = None,
) -> dict[str, Any]:
    """Build an AASDS-001 publication dict from a ledger and/or JSON packs.

    Packs are imported through the sealed giie_batch_importer so routes are
    recomputed by GIIEV2Engine. Pack-precomputed route values are ignored.
    If both db_path and input_paths are given, packs are imported into that
    database (INSERT OR REPLACE, existing rows are kept) and the export
    then reads the ledger.
    """
    packs = [Path(path) for path in (input_paths or [])]
    work_db = Path(db_path) if db_path else None
    pack_extras: dict[str, dict[str, Any]] = {}
    pack_sources: dict[str, dict[str, Any]] = {}

    if packs:
        pack_extras = _collect_pack_extras(packs)
        pack_sources = _collect_pack_sources(packs)
        with tempfile.TemporaryDirectory() as tmp:
            cards_dir = Path(tmp) / "cards"
            if work_db is None:
                work_db = Path(tmp) / "ledger.sqlite"
            for pack in packs:
                import_intelligence_pack(pack, work_db, cards_dir)
            return _export_from_sqlite(
                work_db,
                title=title,
                pack_extras=pack_extras,
                pack_sources=pack_sources,
            )

    if work_db is None:
        raise ValueError("db_path or input_paths is required")
    return _export_from_sqlite(
        work_db,
        title=title,
        pack_extras=pack_extras,
        pack_sources=pack_sources,
    )


def write_aasds_json(payload: Mapping[str, Any], output_path: PathLike) -> Path:
    """Write publication JSON with encoding=\"utf-8\" and ensure_ascii=False."""
    if WRITE_ENCODING != "utf-8":
        raise RuntimeError("sealed engine write encoding drifted from utf-8")
    text = json.dumps(payload, ensure_ascii=False, indent=2) + "\n"
    destination = Path(output_path)
    write_text(destination, text)
    return destination


def main(argv: Optional[Sequence[str]] = None) -> int:
    parser = argparse.ArgumentParser(
        description="Export validated GIIE records to AASDS-001 publication JSON."
    )
    parser.add_argument(
        "--db",
        default=None,
        help="Path to the authoritative SQLite ledger",
    )
    parser.add_argument(
        "--input",
        action="append",
        default=None,
        help="Window-1 intelligence JSON pack (repeatable)",
    )
    parser.add_argument(
        "--output",
        required=True,
        help="Destination path for reports/aasds publication JSON",
    )
    parser.add_argument(
        "--title",
        default=None,
        help="Optional publication title override",
    )
    args = parser.parse_args(list(argv) if argv is not None else None)
    if not args.db and not args.input:
        parser.error("one of --db or --input is required")
    payload = export_to_aasds(
        db_path=args.db,
        input_paths=args.input,
        title=args.title,
    )
    output_path = write_aasds_json(payload, args.output)
    sys.stdout.write(
        "events: {0}\nsources: {1}\noutput: {2}\n".format(
            len(payload.get("events") or []),
            len(payload.get("sources") or []),
            output_path,
        )
    )
    sys.stdout.flush()
    return 0


def _score_text(score: Any) -> Optional[str]:
    if score is None or score == "":
        return None
    if isinstance(score, bool):
        return None
    if isinstance(score, int):
        return str(score)
    if isinstance(score, float) and score == int(score):
        return str(int(score))
    text = str(score).strip()
    return text or None


def _confidence_text(confidence: Any) -> Optional[str]:
    if confidence is None:
        return None
    if hasattr(confidence, "value"):
        confidence = confidence.value
    text = str(confidence).strip()
    return text or None


def _text(value: Any) -> str:
    if value is None:
        return ""
    return str(value)


def _optional_text(value: Any) -> Optional[str]:
    text = _text(value).strip()
    return text or None


def _find_priority_token(value: Any, *, _seen: Optional[set[int]] = None) -> Optional[str]:
    if value is None or value == "":
        return None
    if _seen is None:
        _seen = set()
    obj_id = id(value)
    if obj_id in _seen:
        return None
    if isinstance(value, (dict, list, tuple)):
        _seen.add(obj_id)

    if isinstance(value, str):
        stripped = value.strip()
        if stripped in PRIORITY_RANK:
            return stripped
        upper = stripped.upper()
        if upper in PRIORITY_RANK:
            return upper
        for token in KNOWN_PRIORITIES:
            if token in stripped or token in upper:
                return token
        return None

    if isinstance(value, Mapping):
        for key in ("domain_priority", "domain", "priority"):
            if key in value:
                found = _find_priority_token(value.get(key), _seen=_seen)
                if found is not None:
                    return found
        for item in value.values():
            found = _find_priority_token(item, _seen=_seen)
            if found is not None:
                return found
        return None

    if isinstance(value, (list, tuple)):
        for item in value:
            found = _find_priority_token(item, _seen=_seen)
            if found is not None:
                return found
        return None

    return _find_priority_token(str(value), _seen=_seen)


def _load_json(path: PathLike) -> Any:
    if READ_ENCODING != "utf-8-sig" or WRITE_ENCODING != "utf-8":
        raise RuntimeError("sealed engine encodings drifted from utf-8-sig / utf-8")
    # read_text opens the file with encoding="utf-8-sig"
    return json.loads(read_text(path))


def _as_mapping_list(value: Any) -> list[dict[str, Any]]:
    if not isinstance(value, list):
        return []
    return [item for item in value if isinstance(item, dict)]


def _source_ids_of(value: Any) -> list[str]:
    if value is None or value == "":
        return []
    if isinstance(value, str):
        return [value] if value.strip() else []
    if isinstance(value, Iterable) and not isinstance(value, (bytes, bytearray, dict)):
        result: list[str] = []
        for item in value:
            text = _text(item).strip()
            if text:
                result.append(text)
        return result
    text = _text(value).strip()
    return [text] if text else []


def _collect_pack_extras(paths: Sequence[PathLike]) -> dict[str, dict[str, Any]]:
    """Collect optional case fields that the sealed importer does not persist.

    Scores and routes are never taken from the pack. Only factual optional
    fields (domain priority, title_en, dates, district, season, plus
    fallbacks for product_name / local_arbitrage_edge / source_ids) are kept.
    """
    extras: dict[str, dict[str, Any]] = {}
    for path in paths:
        payload = _load_json(path)
        if not isinstance(payload, dict):
            continue
        for case in _as_mapping_list(payload.get("cases")):
            case_id = _optional_text(case.get("case_id")) or _optional_text(
                case.get("document_id")
            )
            if not case_id:
                continue
            entry: dict[str, Any] = {}
            for key in PACK_OPTIONAL_FIELDS:
                if key in case:
                    entry[key] = case.get(key)
            if "product_name" in case:
                entry["product_name"] = case.get("product_name")
            if "local_arbitrage_edge" in case:
                entry["local_arbitrage_edge"] = case.get("local_arbitrage_edge")
            if "source_ids" in case:
                entry["source_ids"] = case.get("source_ids")
            if "title" in case and "product_name" not in entry:
                entry["title"] = case.get("title")
            extras[case_id] = entry
    return extras


def _collect_pack_sources(paths: Sequence[PathLike]) -> dict[str, dict[str, Any]]:
    """Index pack sources so secondary ids can be filled without inventing URLs."""
    catalog: dict[str, dict[str, Any]] = {}
    for path in paths:
        payload = _load_json(path)
        if not isinstance(payload, dict):
            continue
        for row in _as_mapping_list(payload.get("sources")):
            source_id = _optional_text(row.get("source_id"))
            if not source_id or source_id in catalog:
                continue
            metadata = dict(_raw_metadata_dict(row.get("raw_metadata")))
            for key in ("http_status_note", "source_type", "kind", "locator"):
                if key in row and key not in metadata:
                    metadata[key] = row.get(key)
            catalog[source_id] = {
                "source_id": source_id,
                "url": _text(row.get("url")),
                "title": _text(row.get("title") or row.get("name") or ""),
                "publisher": _text(row.get("publisher")),
                "raw_metadata": metadata,
            }
    return catalog


def _parse_json_field(value: Any) -> Any:
    if value is None or value == "":
        return None
    if isinstance(value, (dict, list)):
        return value
    if isinstance(value, (bytes, bytearray)):
        value = value.decode("utf-8")
    if isinstance(value, str):
        try:
            return json.loads(value)
        except json.JSONDecodeError:
            return None
    return None


def _features_dict(value: Any) -> dict[str, Any]:
    parsed = _parse_json_field(value)
    return parsed if isinstance(parsed, dict) else {}


def _raw_metadata_dict(value: Any) -> dict[str, Any]:
    parsed = _parse_json_field(value)
    return parsed if isinstance(parsed, dict) else {}


def _is_validated_row(row: Mapping[str, Any]) -> bool:
    if row.get("maturity_state") not in VALIDATED_STATES:
        return False
    if row.get("commercial_score") is None or row.get("evidence_confidence") in (
        None,
        "",
    ):
        return False
    if row.get("route") in (None, "") or row.get("approval_status") in (None, ""):
        return False
    return True


def _connect(db_path: Path) -> sqlite3.Connection:
    connection = sqlite3.connect(db_path)
    connection.row_factory = sqlite3.Row
    return connection


def _load_sources(connection: sqlite3.Connection) -> dict[str, dict[str, Any]]:
    rows = connection.execute(
        "SELECT source_id, url, title, publisher, raw_metadata FROM sources"
    ).fetchall()
    result: dict[str, dict[str, Any]] = {}
    for row in rows:
        metadata = _raw_metadata_dict(row["raw_metadata"])
        result[row["source_id"]] = {
            "source_id": _text(row["source_id"]),
            "url": _text(row["url"]),
            "title": _text(row["title"]),
            "publisher": _text(row["publisher"]),
            "raw_metadata": metadata,
        }
    return result


def _load_latest_snapshots(connection: sqlite3.Connection) -> dict[str, dict[str, Any]]:
    rows = connection.execute(
        """
        SELECT snapshot_id, document_id, features, captured_at
        FROM snapshots
        """
    ).fetchall()
    latest: dict[str, dict[str, Any]] = {}
    for row in rows:
        document_id = row["document_id"]
        current = latest.get(document_id)
        candidate = (
            _text(row["captured_at"]),
            _text(row["snapshot_id"]),
            _features_dict(row["features"]),
        )
        if current is None or (candidate[0], candidate[1]) > (
            current["captured_at"],
            current["snapshot_id"],
        ):
            latest[document_id] = {
                "captured_at": candidate[0],
                "snapshot_id": candidate[1],
                "features": candidate[2],
            }
    return latest


def _source_name(record: Mapping[str, Any]) -> str:
    return _text(record.get("title") or record.get("publisher") or "")


def _source_quote(record: Mapping[str, Any]) -> str:
    metadata = record.get("raw_metadata") or {}
    if isinstance(metadata, Mapping) and metadata.get("http_status_note") not in (None, ""):
        return _text(metadata.get("http_status_note"))
    if record.get("http_status_note") not in (None, ""):
        return _text(record.get("http_status_note"))
    if record.get("quote") not in (None, ""):
        return _text(record.get("quote"))
    return ""


def _source_kind(record: Mapping[str, Any]) -> str:
    metadata = record.get("raw_metadata") or {}
    if not isinstance(metadata, Mapping):
        return ""
    if "kind" in metadata:
        return _text(metadata.get("kind"))
    if "source_type" in metadata:
        return _text(metadata.get("source_type"))
    return ""


def _source_locator(record: Mapping[str, Any]) -> str:
    metadata = record.get("raw_metadata") or {}
    if isinstance(metadata, Mapping) and "locator" in metadata:
        return _text(metadata.get("locator"))
    return ""


def _empty_source(source_id: str) -> dict[str, Any]:
    return {
        "source_id": source_id,
        "name": "",
        "url": "",
        "quote": "",
        "kind": "",
        "locator": "",
    }


def _build_source_entry(
    source_id: str,
    ledger: Mapping[str, Mapping[str, Any]],
    pack_sources: Optional[Mapping[str, Mapping[str, Any]]] = None,
) -> dict[str, Any]:
    record = ledger.get(source_id)
    if record is None and pack_sources:
        record = pack_sources.get(source_id)
    if record is None:
        return _empty_source(source_id)
    return {
        "source_id": source_id,
        "name": _source_name(record),
        "url": _text(record.get("url")),
        "quote": _source_quote(record),
        "kind": _source_kind(record),
        "locator": _source_locator(record),
    }


def _first_present(features: Mapping[str, Any], extras: Mapping[str, Any], key: str) -> str:
    if key in features and features.get(key) not in (None,):
        return _text(features.get(key))
    if key in extras and extras.get(key) not in (None,):
        return _text(extras.get(key))
    return ""


def _priority_sources(
    features: Mapping[str, Any], extras: Mapping[str, Any]
) -> list[Any]:
    """Collect only explicit priority fields, never prose body text."""
    return [
        features.get("domain_priority"),
        features.get("domain"),
        features.get("priority"),
        extras.get("domain_priority"),
        extras.get("domain"),
        extras.get("priority"),
    ]


def _build_event(
    row: Mapping[str, Any],
    features: Mapping[str, Any],
    extras: Mapping[str, Any],
) -> tuple[dict[str, Any], Optional[int], list[str]]:
    document_id = _text(row["document_id"])
    product_name = _first_present(features, extras, "product_name")
    title = product_name or _text(row["title"])
    highlight = _first_present(features, extras, "local_arbitrage_edge")
    title_en = _first_present(features, extras, "title_en")
    date_range = _first_present(features, extras, "date_range")
    district = _first_present(features, extras, "district")
    season = _first_present(features, extras, "season")
    domain_priority = map_domain_priority(_priority_sources(features, extras))
    source_ref = _text(row["source_id"])
    referenced = []
    if source_ref:
        referenced.append(source_ref)
    for item in _source_ids_of(features.get("source_ids")) + _source_ids_of(
        extras.get("source_ids")
    ):
        if item not in referenced:
            referenced.append(item)
    event = {
        "event_id": document_id,
        "title": title,
        "title_en": title_en,
        "date_range": date_range,
        "district": district,
        "highlight": highlight,
        "category": _text(row["route"]),
        "admission": format_admission(
            row["commercial_score"], row["evidence_confidence"]
        ),
        "season": season,
        "source_ref": source_ref,
        "domain_priority": domain_priority,
        "image": "",
        "media_status": "",
        "ai_visual_label": "",
        "ai_visual": False,
    }
    score = row["commercial_score"]
    score_int: Optional[int]
    if isinstance(score, int) and not isinstance(score, bool):
        score_int = score
    elif isinstance(score, float) and score == int(score):
        score_int = int(score)
    else:
        score_int = None
    return event, score_int, referenced


def _sort_events(
    items: list[tuple[dict[str, Any], Optional[int]]]
) -> list[dict[str, Any]]:
    def key(item: tuple[dict[str, Any], Optional[int]]) -> tuple[int, int, int, str]:
        event, score = item
        rank = PRIORITY_RANK.get(event["domain_priority"], len(PRIORITY_RANK))
        if score is None:
            score_bucket, score_value = 1, 0
        else:
            score_bucket, score_value = 0, -int(score)
        return (rank, score_bucket, score_value, event["event_id"])

    return [event for event, _score in sorted(items, key=key)]


def _publication_meta(title: Optional[str]) -> dict[str, Any]:
    resolved = _optional_text(title) or DEFAULT_TITLE
    return {
        "publication_id": DEFAULT_PUBLICATION_ID,
        "title": resolved,
        "brand_code": DEFAULT_BRAND_CODE,
        "edition": DEFAULT_EDITION,
        "cover_image": "",
        "subtitle": "",
    }


def _export_from_sqlite(
    db_path: PathLike,
    title: Optional[str] = None,
    pack_extras: Optional[Mapping[str, Mapping[str, Any]]] = None,
    pack_sources: Optional[Mapping[str, Mapping[str, Any]]] = None,
) -> dict[str, Any]:
    destination = Path(db_path)
    if not destination.is_file():
        raise FileNotFoundError(str(destination))
    extras_by_id = dict(pack_extras or {})
    sources_catalog = dict(pack_sources or {})
    connection = _connect(destination)
    try:
        ledger_sources = _load_sources(connection)
        latest_snapshots = _load_latest_snapshots(connection)
        document_rows = [
            dict(row)
            for row in connection.execute(
                """
                SELECT document_id, source_id, title, canonical_url,
                       maturity_state, commercial_score, evidence_confidence,
                       route, approval_status
                FROM documents
                """
            ).fetchall()
        ]
    finally:
        connection.close()

    event_items: list[tuple[dict[str, Any], Optional[int]]] = []
    referenced_ids: list[str] = []
    seen_refs: set[str] = set()
    for row in document_rows:
        if not _is_validated_row(row):
            continue
        document_id = _text(row["document_id"])
        snapshot = latest_snapshots.get(document_id) or {}
        features = snapshot.get("features") or {}
        extras = extras_by_id.get(document_id) or {}
        event, score, refs = _build_event(row, features, extras)
        event_items.append((event, score))
        for source_id in refs:
            if source_id not in seen_refs:
                seen_refs.add(source_id)
                referenced_ids.append(source_id)

    events = _sort_events(event_items)
    sources = [
        _build_source_entry(source_id, ledger_sources, sources_catalog)
        for source_id in referenced_ids
    ]
    sources.sort(key=lambda item: item["source_id"])
    return {
        "publication_meta": _publication_meta(title),
        "sources": sources,
        "events": events,
    }


__all__ = [
    "DEFAULT_BRAND_CODE",
    "DEFAULT_EDITION",
    "DEFAULT_PUBLICATION_ID",
    "DEFAULT_TITLE",
    "PRIORITY_P1",
    "PRIORITY_P2",
    "PRIORITY_P3",
    "export_to_aasds",
    "format_admission",
    "main",
    "map_domain_priority",
    "write_aasds_json",
]


if __name__ == "__main__":
    raise SystemExit(main())
