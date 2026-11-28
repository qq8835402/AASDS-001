"""Zero-memory batch importer for GIIE V2.0 intelligence JSON packs.

Reads a window-1 pack (sources / cases / opportunities) or a flat record
list, loads records into the sealed GIIEV2Engine, and exports validated
assets to a local SQLite ledger and read-only Obsidian Markdown cards.

Text reads go through the sealed engine helper read_text, which opens
files with encoding="utf-8-sig". Text writes are performed by the sealed
engine export path, which uses write_text with encoding="utf-8".
"""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path
from typing import Any, Iterable, Mapping, Optional, Sequence, Union


_SCRIPTS_DIR = Path(__file__).resolve().parent
if str(_SCRIPTS_DIR) not in sys.path:
    sys.path.insert(0, str(_SCRIPTS_DIR))

from giie_v2_engine import (  # noqa: E402
    BudgetGuard,
    GIIEV2Engine,
    MaturityState,
    READ_ENCODING,
    Route,
    WRITE_ENCODING,
    read_text,
)


STATUS_ALIASES = {
    "CORROBORATED": "PARTIALLY_VERIFIED",
    "INSUFFICIENT": "UNVERIFIED",
}

# Higher number wins. DISPUTED_STALE is intentionally unranked: it is used
# only when no ranked maturity is present among the linked sources.
MATURITY_RANK = {
    MaturityState.VERIFIED.value: 4,
    MaturityState.PARTIALLY_VERIFIED.value: 3,
    MaturityState.UNVERIFIED.value: 2,
    MaturityState.SIGNAL.value: 1,
}

KNOWN_MATURITY = frozenset(item.value for item in MaturityState)
VALID_CONFIDENCE = frozenset({"A", "B", "C", "D"})
ROUTE_KEYS = (
    Route.R1_WEAPON_UPGRADE.value,
    Route.R2_OPP_VALIDATION.value,
    Route.R3_INTEL_PRODUCT.value,
    Route.R4_ARCHIVE_WATCH.value,
)
SUMMARY_KEYS = ("imported", "intercepted_drafts") + ROUTE_KEYS

CASE_CONTENT_FIELDS = (
    "product_name",
    "operator_org",
    "user_pain_and_scenario",
    "monetization_and_payer",
    "product_and_ui_gene",
    "tech_stack_and_dependencies",
    "moat_and_growth",
    "local_arbitrage_edge",
    "source_ids",
)

SOURCE_CORE_FIELDS = frozenset(
    {"source_id", "url", "title", "publisher", "retrieved_at"}
)
FLAT_CONSUMED_FIELDS = frozenset(
    {
        "source_id",
        "url",
        "title",
        "publisher",
        "verification_status",
        "commercial_score",
        "evidence_confidence",
        "content",
        "document_id",
        "canonical_url",
        "accessed_at",
        "retrieved_at",
        "price",
        "features",
        "route",
        "approval_status",
        "maturity_state",
        "case_id",
    }
)

DEFAULT_MAX_SOURCES = 100
SOURCE_BUDGET_BUFFER = 20


PathLike = Union[str, Path]


def map_verification_status(value: Any) -> Optional[str]:
    """Map a pack status onto a canonical MaturityState value.

    CORROBORATED becomes PARTIALLY_VERIFIED and INSUFFICIENT becomes
    UNVERIFIED. Names that already match a MaturityState are kept.
    Matching is case-insensitive. Unknown values return None.
    """
    if value is None:
        return None
    raw = str(value).strip().upper()
    if not raw:
        return None
    if raw in STATUS_ALIASES:
        return STATUS_ALIASES[raw]
    if raw in KNOWN_MATURITY:
        return raw
    return None


def highest_mapped_maturity(statuses: Iterable[Any]) -> Optional[str]:
    """Return the highest mapped maturity from a collection of statuses."""
    mapped = [item for item in (map_verification_status(s) for s in statuses) if item]
    ranked = [item for item in mapped if item in MATURITY_RANK]
    if ranked:
        return max(ranked, key=lambda item: MATURITY_RANK[item])
    if any(item == MaturityState.DISPUTED_STALE.value for item in mapped):
        return MaturityState.DISPUTED_STALE.value
    return None


def parse_score_pair(row: Mapping[str, Any]) -> Optional[tuple[int, str]]:
    """Extract (commercial_score, evidence_confidence) or None if unusable."""
    if "commercial_score" not in row or "evidence_confidence" not in row:
        return None
    score = row.get("commercial_score")
    confidence = row.get("evidence_confidence")
    if score is None or confidence is None or score == "" or confidence == "":
        return None
    if isinstance(score, bool):
        return None
    score_int: Optional[int] = None
    if isinstance(score, int):
        score_int = score
    elif isinstance(score, float) and score == int(score):
        score_int = int(score)
    elif isinstance(score, str):
        stripped = score.strip()
        if stripped.isdigit() or (stripped.startswith("-") and stripped[1:].isdigit()):
            score_int = int(stripped)
    if score_int is None or score_int < 0 or score_int > 100:
        return None
    conf = str(confidence).strip().upper()
    if conf not in VALID_CONFIDENCE:
        return None
    return score_int, conf


def format_summary(result: Mapping[str, Any]) -> str:
    """Render the stable ASCII CLI summary (one key per line)."""
    lines = [
        "{0}: {1}".format(key, int(result.get(key, 0))) for key in SUMMARY_KEYS
    ]
    return "\n".join(lines) + "\n"


def _empty_counts() -> dict[str, int]:
    counts = {"imported": 0, "intercepted_drafts": 0}
    for key in ROUTE_KEYS:
        counts[key] = 0
    return counts


def _load_json(path: PathLike) -> Any:
    """Load a JSON document with a BOM-tolerant utf-8-sig decode."""
    if READ_ENCODING != "utf-8-sig" or WRITE_ENCODING != "utf-8":
        raise RuntimeError("sealed engine encodings drifted from utf-8-sig / utf-8")
    # read_text opens the file with encoding="utf-8-sig"
    return json.loads(read_text(path))


def _as_mapping_list(value: Any) -> list[dict[str, Any]]:
    if not isinstance(value, list):
        return []
    return [item for item in value if isinstance(item, dict)]


def _text(value: Any) -> str:
    if value is None:
        return ""
    return str(value)


def _optional_text(value: Any) -> Optional[str]:
    text = _text(value).strip()
    return text or None


def _source_ids_of(value: Any) -> list[str]:
    if value is None or value == "":
        return []
    if isinstance(value, str):
        return [value]
    if isinstance(value, Iterable) and not isinstance(value, (bytes, bytearray, dict)):
        return [_text(item) for item in value if _text(item)]
    return [_text(value)]


def _extra_metadata(row: Mapping[str, Any], consumed: set[str]) -> dict[str, Any]:
    return {key: value for key, value in row.items() if key not in consumed}


def _render_case_content(case: Mapping[str, Any]) -> str:
    lines = []
    for key in CASE_CONTENT_FIELDS:
        value = case.get(key, "")
        if isinstance(value, list):
            value = ", ".join(_text(item) for item in value)
        elif value is None:
            value = ""
        lines.append("{0}: {1}".format(key, value))
    return "\n".join(lines)


def _case_features(case: Mapping[str, Any]) -> dict[str, Any]:
    features: dict[str, Any] = {}
    for key in CASE_CONTENT_FIELDS:
        if key in case:
            features[key] = case[key]
    return features


def _is_window1(payload: Any) -> bool:
    return isinstance(payload, dict) and (
        isinstance(payload.get("sources"), list)
        or isinstance(payload.get("cases"), list)
    )


def _iter_flat_items(payload: Any) -> list[dict[str, Any]]:
    if isinstance(payload, list):
        return _as_mapping_list(payload)
    if not isinstance(payload, dict):
        raise ValueError("unsupported intelligence JSON shape")
    for key in ("records", "items", "documents"):
        if key in payload:
            return _as_mapping_list(payload.get(key))
    if any(
        field in payload
        for field in ("url", "source_id", "document_id", "verification_status", "title")
    ):
        return [payload]
    raise ValueError("unsupported intelligence JSON shape")


def _choose_engine(engine: Optional[GIIEV2Engine], source_count: int) -> GIIEV2Engine:
    if engine is not None:
        return engine
    ceiling = max(DEFAULT_MAX_SOURCES, int(source_count) + SOURCE_BUDGET_BUFFER)
    return GIIEV2Engine(budget=BudgetGuard(max_sources=ceiling))


def _retrieved_at(row: Mapping[str, Any]) -> Optional[str]:
    return _optional_text(row.get("retrieved_at")) or _optional_text(
        row.get("accessed_at")
    )


def _register_source(
    engine: GIIEV2Engine,
    row: Mapping[str, Any],
    *,
    extra_exclude: set[str] = SOURCE_CORE_FIELDS,
) -> Optional[str]:
    url = _optional_text(row.get("url"))
    source_id = _optional_text(row.get("source_id"))
    if source_id and source_id in engine.sources:
        return engine.upsert_source(
            url=url or engine.sources[source_id].url,
            title=_text(row.get("title") or ""),
            publisher=_text(row.get("publisher") or ""),
            source_id=source_id,
            retrieved_at=_retrieved_at(row),
            raw_metadata=_extra_metadata(row, extra_exclude),
        ).source_id
    if not url:
        return None
    return engine.upsert_source(
        url=url,
        title=_text(row.get("title") or ""),
        publisher=_text(row.get("publisher") or ""),
        source_id=source_id,
        retrieved_at=_retrieved_at(row),
        raw_metadata=_extra_metadata(row, extra_exclude),
    ).source_id


def _first_existing_source_id(
    source_ids: Sequence[str], available: Mapping[str, Any]
) -> Optional[str]:
    for source_id in source_ids:
        if source_id in available:
            return source_id
    return None


def _build_result(
    imported_ids: Sequence[str],
    intercepted_ids: Sequence[str],
    engine: GIIEV2Engine,
) -> dict[str, Any]:
    counts = _empty_counts()
    counts["imported"] = len(imported_ids)
    counts["intercepted_drafts"] = len(intercepted_ids)
    for document_id in imported_ids:
        document = engine.get_document(document_id)
        route = document.route
        if route in counts:
            counts[route] += 1
    counts["document_ids"] = list(imported_ids)
    counts["intercepted_document_ids"] = list(intercepted_ids)
    return counts


def _ingest_document(
    engine: GIIEV2Engine,
    *,
    source_id: str,
    title: str,
    document_id: Optional[str],
    canonical_url: str,
    maturity: str,
    content: str,
    price: Any,
    features: Any,
    scores: Optional[tuple[int, str]],
) -> tuple[str, bool]:
    """Upsert a document into the engine. Return (id, is_imported)."""
    document = engine.upsert_document(
        source_id=source_id,
        title=title or document_id or source_id,
        document_id=document_id,
        canonical_url=canonical_url,
        maturity_state=maturity,
    )
    engine.capture_snapshot(
        document.document_id,
        content if content is not None else "",
        price=price,
        features=features,
    )
    if scores is not None:
        try:
            engine.score_and_route(
                document.document_id, scores[0], scores[1]
            )
        except ValueError:
            pass
    return document.document_id, document.is_validated()


def _import_window1(
    payload: Mapping[str, Any],
    engine: GIIEV2Engine,
) -> tuple[list[str], list[str]]:
    sources = _as_mapping_list(payload.get("sources"))
    cases = _as_mapping_list(payload.get("cases"))
    opportunities = _as_mapping_list(payload.get("opportunities"))

    scores_by_case: dict[str, tuple[int, str]] = {}
    for item in opportunities:
        case_id = _optional_text(item.get("case_id"))
        parsed = parse_score_pair(item)
        if case_id and parsed is not None:
            scores_by_case[case_id] = parsed

    registered: dict[str, str] = {}
    for source in sources:
        source_id = _register_source(engine, source)
        intended = _optional_text(source.get("source_id"))
        if source_id:
            registered[source_id] = source_id
            if intended:
                registered[intended] = source_id

    # Status lookup uses the pack rows (including sources that could not
    # be registered) so maturity can still be computed from verification
    # flags even when a later case only needs the highest mapped state.
    status_by_source: dict[str, Any] = {}
    url_by_source: dict[str, str] = {}
    for source in sources:
        source_id = _optional_text(source.get("source_id"))
        if not source_id:
            continue
        status_by_source[source_id] = source.get("verification_status")
        if _optional_text(source.get("url")):
            url_by_source[source_id] = _optional_text(source.get("url")) or ""

    imported_ids: list[str] = []
    intercepted_ids: list[str] = []
    for case in cases:
        case_id = (
            _optional_text(case.get("case_id"))
            or _optional_text(case.get("document_id"))
            or "UNKNOWN"
        )
        linked_ids = _source_ids_of(case.get("source_ids"))
        resolved = _first_existing_source_id(linked_ids, engine.sources)
        linked_statuses = [
            status_by_source[item] for item in linked_ids if item in status_by_source
        ]
        maturity = highest_mapped_maturity(linked_statuses)
        if resolved is None or not _optional_text(engine.sources[resolved].url):
            intercepted_ids.append(case_id)
            continue
        if maturity is None:
            intercepted_ids.append(case_id)
            continue
        source = engine.sources[resolved]
        document_id, imported = _ingest_document(
            engine,
            source_id=resolved,
            title=_text(case.get("product_name") or case.get("title") or case_id),
            document_id=case_id,
            canonical_url=source.url,
            maturity=maturity,
            content=_render_case_content(case),
            price=case.get("price"),
            features=_case_features(case),
            scores=scores_by_case.get(case_id),
        )
        if imported:
            imported_ids.append(document_id)
        else:
            intercepted_ids.append(document_id)
    return imported_ids, intercepted_ids


def _import_flat(
    items: Sequence[Mapping[str, Any]],
    engine: GIIEV2Engine,
) -> tuple[list[str], list[str]]:
    imported_ids: list[str] = []
    intercepted_ids: list[str] = []
    for index, item in enumerate(items):
        document_id = (
            _optional_text(item.get("document_id"))
            or _optional_text(item.get("case_id"))
            or "DOC-{0}".format(index + 1)
        )
        url = _optional_text(item.get("url"))
        source_id = _optional_text(item.get("source_id"))
        usable_existing = bool(source_id and source_id in engine.sources)
        identity_ok = bool(url or usable_existing)
        maturity = map_verification_status(
            item.get("verification_status")
            if "verification_status" in item
            else item.get("maturity_state")
        )
        if not identity_ok or maturity is None:
            intercepted_ids.append(document_id)
            continue
        resolved = _register_source(
            engine,
            item,
            extra_exclude=FLAT_CONSUMED_FIELDS,
        )
        if not resolved:
            intercepted_ids.append(document_id)
            continue
        source = engine.sources[resolved]
        canonical = _optional_text(item.get("canonical_url")) or source.url
        title = _text(item.get("title") or document_id)
        content = item.get("content")
        if content is None:
            content = title
        document_id, imported = _ingest_document(
            engine,
            source_id=resolved,
            title=title,
            document_id=document_id,
            canonical_url=canonical,
            maturity=maturity,
            content=_text(content),
            price=item.get("price"),
            features=item.get("features"),
            scores=parse_score_pair(item),
        )
        if imported:
            imported_ids.append(document_id)
        else:
            intercepted_ids.append(document_id)
    return imported_ids, intercepted_ids


def import_intelligence_pack(
    input_path: PathLike,
    db_path: PathLike,
    cards_dir: PathLike,
    engine: Optional[GIIEV2Engine] = None,
) -> dict[str, Any]:
    """Import a pack and export validated assets.

    Returns a dict with imported / intercepted_drafts counts, per-route
    counts for exported documents, plus document id lists.
    """
    payload = _load_json(input_path)
    if _is_window1(payload):
        source_count = sum(
            1
            for row in _as_mapping_list(payload.get("sources"))
            if _optional_text(row.get("url"))
        )
        working = _choose_engine(engine, source_count)
        imported_ids, intercepted_ids = _import_window1(payload, working)
    else:
        items = _iter_flat_items(payload)
        source_count = sum(1 for row in items if _optional_text(row.get("url")))
        working = _choose_engine(engine, source_count)
        imported_ids, intercepted_ids = _import_flat(items, working)

    # export_validated_assets writes SQLite and Markdown with encoding="utf-8"
    working.export_validated_assets(db_path, cards_dir)
    return _build_result(imported_ids, intercepted_ids, working)


def main(argv: Optional[Sequence[str]] = None) -> int:
    parser = argparse.ArgumentParser(
        description="Import a GIIE intelligence JSON pack into GIIEV2Engine."
    )
    parser.add_argument("--input", required=True, help="Path to the intelligence JSON pack")
    parser.add_argument("--db", required=True, help="Destination SQLite ledger path")
    parser.add_argument(
        "--cards-dir", required=True, help="Destination directory for Markdown cards"
    )
    args = parser.parse_args(list(argv) if argv is not None else None)
    result = import_intelligence_pack(args.input, args.db, args.cards_dir)
    sys.stdout.write(format_summary(result))
    sys.stdout.flush()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
