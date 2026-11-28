"""GIIE V2.0 standalone engine (Module 01 upgrade).

This module implements five required capabilities:

1. Three-layer records: SourceRecord (SRC), DocumentRecord (DOC), and
   ContentSnapshot (SNAPSHOT). Deduplication uses SHA-256 of the raw
   content and a normalized text fingerprint. Price and feature changes
   always append a new snapshot so history is retained.
2. A five-level signal maturity state machine: SIGNAL, UNVERIFIED,
   PARTIALLY_VERIFIED, VERIFIED, DISPUTED_STALE. There is no binary
   vaporware / air-project flag.
3. Dual-track scoring and four-way routing. commercial_score (0-100) and
   evidence_confidence (A/B/C/D) are assigned independently. Routes are
   R1_WEAPON_UPGRADE, R2_OPP_VALIDATION, R3_INTEL_PRODUCT, and
   R4_ARCHIVE_WATCH. R1-R3 default to approval_status = "PENDING_HUMAN".
4. BudgetGuard circuit breaker for max_sources, max_llm_calls,
   max_tokens, and max_api_cost_usd. Crossing a limit trips a physical
   fuse and raises BudgetExceededError; subsequent charged operations
   also raise BudgetExceededError.
5. One-way export of validated assets into a local SQLite database
   (authoritative write on this machine) plus read-only Markdown
   knowledge cards for Obsidian.

Text file reads always use encoding="utf-8-sig".
Text file writes always use encoding="utf-8".
"""

from __future__ import annotations

import hashlib
import json
import re
import sqlite3
import unicodedata
from dataclasses import dataclass, field
from datetime import datetime, timezone
from decimal import Decimal
from enum import Enum
from pathlib import Path
from typing import Any, Iterable, Mapping, Optional, Union


READ_ENCODING = "utf-8-sig"
WRITE_ENCODING = "utf-8"

APPROVAL_PENDING_HUMAN = "PENDING_HUMAN"
APPROVAL_NOT_REQUIRED = "NOT_REQUIRED"

CHANGE_CREATED = "created"
CHANGE_CONTENT = "content"
CHANGE_PRICE = "price"
CHANGE_FEATURES = "features"
CHANGE_PRICE_AND_FEATURES = "price_and_features"

VALIDATED_STATES = frozenset({"PARTIALLY_VERIFIED", "VERIFIED"})


class MaturityState(str, Enum):
    """Five-level signal maturity. This replaces binary vaporware checks."""

    SIGNAL = "SIGNAL"
    UNVERIFIED = "UNVERIFIED"
    PARTIALLY_VERIFIED = "PARTIALLY_VERIFIED"
    VERIFIED = "VERIFIED"
    DISPUTED_STALE = "DISPUTED_STALE"


class EvidenceConfidence(str, Enum):
    A = "A"
    B = "B"
    C = "C"
    D = "D"


class Route(str, Enum):
    R1_WEAPON_UPGRADE = "R1_WEAPON_UPGRADE"
    R2_OPP_VALIDATION = "R2_OPP_VALIDATION"
    R3_INTEL_PRODUCT = "R3_INTEL_PRODUCT"
    R4_ARCHIVE_WATCH = "R4_ARCHIVE_WATCH"


ALLOWED_TRANSITIONS: dict[MaturityState, frozenset[MaturityState]] = {
    MaturityState.SIGNAL: frozenset(
        {
            MaturityState.SIGNAL,
            MaturityState.UNVERIFIED,
            MaturityState.DISPUTED_STALE,
        }
    ),
    MaturityState.UNVERIFIED: frozenset(
        {
            MaturityState.UNVERIFIED,
            MaturityState.PARTIALLY_VERIFIED,
            MaturityState.DISPUTED_STALE,
        }
    ),
    MaturityState.PARTIALLY_VERIFIED: frozenset(
        {
            MaturityState.PARTIALLY_VERIFIED,
            MaturityState.VERIFIED,
            MaturityState.UNVERIFIED,
            MaturityState.DISPUTED_STALE,
        }
    ),
    MaturityState.VERIFIED: frozenset(
        {
            MaturityState.VERIFIED,
            MaturityState.PARTIALLY_VERIFIED,
            MaturityState.DISPUTED_STALE,
        }
    ),
    MaturityState.DISPUTED_STALE: frozenset(
        {
            MaturityState.DISPUTED_STALE,
            MaturityState.SIGNAL,
            MaturityState.UNVERIFIED,
            MaturityState.PARTIALLY_VERIFIED,
        }
    ),
}


class BudgetExceededError(Exception):
    """Raised when a budget ceiling is crossed and the fuse is tripped."""

    def __init__(self, resource: str, used: Any, limit: Any) -> None:
        self.resource = resource
        self.used = used
        self.limit = limit
        super().__init__(
            "Budget exceeded for {0}: {1} > {2}".format(resource, used, limit)
        )


class InvalidTransitionError(ValueError):
    """Raised when a maturity transition is not allowed."""

    def __init__(self, current: str, target: str) -> None:
        self.current = current
        self.target = target
        super().__init__(
            "Invalid maturity transition: {0} -> {1}".format(current, target)
        )


class RecordNotFoundError(KeyError):
    """Raised when a requested record is not in the in-memory store."""


def utc_now_iso() -> str:
    return (
        datetime.now(timezone.utc)
        .replace(microsecond=0)
        .isoformat()
        .replace("+00:00", "Z")
    )


def read_text(path: Union[str, Path]) -> str:
    """Read a text file with encoding=\"utf-8-sig\" (BOM-tolerant)."""
    with open(path, "r", encoding="utf-8-sig") as handle:
        return handle.read()


def write_text(path: Union[str, Path], content: str) -> None:
    """Write a text file with encoding=\"utf-8\"."""
    destination = Path(path)
    destination.parent.mkdir(parents=True, exist_ok=True)
    with open(destination, "w", encoding="utf-8", newline="\n") as handle:
        handle.write(content)


def sha256_text(text: str) -> str:
    return hashlib.sha256(text.encode("utf-8")).hexdigest()


_PUNCT_RE = re.compile(r"[^\w\s]+", re.UNICODE)
_WHITESPACE_RE = re.compile(r"\s+")


def normalize_text(text: str) -> str:
    """Standardize text before fingerprinting: NFKC, casefold, strip punct."""
    normalized = unicodedata.normalize("NFKC", text).casefold()
    normalized = _PUNCT_RE.sub(" ", normalized)
    normalized = _WHITESPACE_RE.sub(" ", normalized).strip()
    return normalized


def text_fingerprint(text: str) -> str:
    """SHA-256 of the standardized text (content-level fingerprint)."""
    return sha256_text(normalize_text(text))


def content_sha256(text: str) -> str:
    """SHA-256 of the raw content bytes (exact-payload hash)."""
    return sha256_text(text)


def canonicalize_price(price: Any) -> Optional[str]:
    if price is None or price == "":
        return None
    if isinstance(price, bool):
        raise TypeError("price cannot be a boolean")
    if isinstance(price, Decimal):
        return format(price, "f")
    if isinstance(price, int):
        return format(Decimal(price), "f")
    if isinstance(price, float):
        return format(Decimal(str(price)), "f")
    return str(price)


def canonicalize_features(features: Any) -> Optional[str]:
    if features is None:
        return None
    return json.dumps(features, sort_keys=True, ensure_ascii=True, default=str)


def _short_id(prefix: str, material: str) -> str:
    return "{0}-{1}".format(prefix, sha256_text(material)[:16])


def _as_maturity(value: Union[str, MaturityState]) -> MaturityState:
    if isinstance(value, MaturityState):
        return value
    try:
        return MaturityState(value)
    except ValueError as exc:
        raise ValueError("Unknown maturity state: {0}".format(value)) from exc


def _as_confidence(value: Union[str, EvidenceConfidence]) -> str:
    if isinstance(value, EvidenceConfidence):
        return value.value
    if value not in {item.value for item in EvidenceConfidence}:
        raise ValueError("evidence_confidence must be one of A, B, C, D")
    return value


def compute_route(
    commercial_score: int, evidence_confidence: str
) -> tuple[str, str]:
    """Map independent score tracks onto a route and approval status.

    Routing rules (deterministic, highest match wins):
      R1_WEAPON_UPGRADE  : commercial_score >= 75 and confidence in {A, B}
      R2_OPP_VALIDATION  : commercial_score >= 50 and confidence in {A, B, C}
      R3_INTEL_PRODUCT   : confidence in {A, B} or commercial_score >= 35
      R4_ARCHIVE_WATCH   : everything else

    R1-R3 default to PENDING_HUMAN. R4 is NOT_REQUIRED.
    """
    if not isinstance(commercial_score, int) or isinstance(commercial_score, bool):
        raise ValueError("commercial_score must be an int in [0, 100]")
    if commercial_score < 0 or commercial_score > 100:
        raise ValueError("commercial_score must be an int in [0, 100]")
    confidence = _as_confidence(evidence_confidence)

    if commercial_score >= 75 and confidence in {"A", "B"}:
        return Route.R1_WEAPON_UPGRADE.value, APPROVAL_PENDING_HUMAN
    if commercial_score >= 50 and confidence in {"A", "B", "C"}:
        return Route.R2_OPP_VALIDATION.value, APPROVAL_PENDING_HUMAN
    if confidence in {"A", "B"} or commercial_score >= 35:
        return Route.R3_INTEL_PRODUCT.value, APPROVAL_PENDING_HUMAN
    return Route.R4_ARCHIVE_WATCH.value, APPROVAL_NOT_REQUIRED


@dataclass
class SourceRecord:
    """SRC layer: the originating publisher / URL."""

    source_id: str
    url: str
    title: str = ""
    publisher: str = ""
    retrieved_at: str = ""
    raw_metadata: dict[str, Any] = field(default_factory=dict)

    KIND = "SRC"

    def to_dict(self) -> dict[str, Any]:
        return {
            "kind": self.KIND,
            "source_id": self.source_id,
            "url": self.url,
            "title": self.title,
            "publisher": self.publisher,
            "retrieved_at": self.retrieved_at,
            "raw_metadata": dict(self.raw_metadata),
        }


@dataclass
class DocumentRecord:
    """DOC layer: a logical work item sitting on top of a source."""

    document_id: str
    source_id: str
    title: str
    canonical_url: str = ""
    maturity_state: str = MaturityState.SIGNAL.value
    commercial_score: Optional[int] = None
    evidence_confidence: Optional[str] = None
    route: Optional[str] = None
    approval_status: Optional[str] = None
    created_at: str = ""
    updated_at: str = ""

    KIND = "DOC"

    def is_validated(self) -> bool:
        """True when scoring, routing, and maturity all pass export checks."""
        if self.commercial_score is None or self.evidence_confidence is None:
            return False
        if self.route is None or self.approval_status is None:
            return False
        return self.maturity_state in VALIDATED_STATES

    def to_dict(self) -> dict[str, Any]:
        return {
            "kind": self.KIND,
            "document_id": self.document_id,
            "source_id": self.source_id,
            "title": self.title,
            "canonical_url": self.canonical_url,
            "maturity_state": self.maturity_state,
            "commercial_score": self.commercial_score,
            "evidence_confidence": self.evidence_confidence,
            "route": self.route,
            "approval_status": self.approval_status,
            "created_at": self.created_at,
            "updated_at": self.updated_at,
        }


@dataclass
class ContentSnapshot:
    """SNAPSHOT layer: an immutable capture of content, price, and features."""

    snapshot_id: str
    document_id: str
    sha256: str
    text_fingerprint: str
    content: str
    price: Optional[str] = None
    features: Optional[str] = None
    captured_at: str = ""
    change_kind: str = CHANGE_CREATED
    is_duplicate: bool = False

    KIND = "SNAPSHOT"

    def features_obj(self) -> Any:
        if self.features is None:
            return None
        return json.loads(self.features)

    def to_dict(self) -> dict[str, Any]:
        return {
            "kind": self.KIND,
            "snapshot_id": self.snapshot_id,
            "document_id": self.document_id,
            "sha256": self.sha256,
            "text_fingerprint": self.text_fingerprint,
            "content": self.content,
            "price": self.price,
            "features": self.features_obj(),
            "captured_at": self.captured_at,
            "change_kind": self.change_kind,
            "is_duplicate": self.is_duplicate,
        }


@dataclass
class IngestResult:
    source: SourceRecord
    document: DocumentRecord
    snapshot: ContentSnapshot
    created_new_snapshot: bool


class BudgetGuard:
    """Hard budget ceiling with a physical fuse (cannot reset itself)."""

    def __init__(
        self,
        max_sources: int = 100,
        max_llm_calls: int = 50,
        max_tokens: int = 100_000,
        max_api_cost_usd: Union[int, float, str, Decimal] = 5,
    ) -> None:
        if max_sources < 0 or max_llm_calls < 0 or max_tokens < 0:
            raise ValueError("budget ceilings cannot be negative")
        self.max_sources = int(max_sources)
        self.max_llm_calls = int(max_llm_calls)
        self.max_tokens = int(max_tokens)
        self.max_api_cost_usd = Decimal(str(max_api_cost_usd))
        if self.max_api_cost_usd < 0:
            raise ValueError("budget ceilings cannot be negative")

        self.used_sources = 0
        self.used_llm_calls = 0
        self.used_tokens = 0
        self.used_api_cost_usd = Decimal("0")

        self.fused: bool = False
        self.fuse_resource: Optional[str] = None
        self.fuse_used: Any = None
        self.fuse_limit: Any = None

    def _raise_if_fused(self) -> None:
        if self.fused:
            raise BudgetExceededError(
                self.fuse_resource or "fused",
                self.fuse_used,
                self.fuse_limit,
            )

    def _trip(self, resource: str, used: Any, limit: Any) -> None:
        self.fused = True
        self.fuse_resource = resource
        self.fuse_used = used
        self.fuse_limit = limit
        raise BudgetExceededError(resource, used, limit)

    def charge_sources(self, count: int = 1) -> None:
        self._raise_if_fused()
        if count < 0:
            raise ValueError("charge count cannot be negative")
        projected = self.used_sources + count
        if projected > self.max_sources:
            self._trip("max_sources", projected, self.max_sources)
        self.used_sources = projected

    def charge_llm_calls(self, count: int = 1) -> None:
        self._raise_if_fused()
        if count < 0:
            raise ValueError("charge count cannot be negative")
        projected = self.used_llm_calls + count
        if projected > self.max_llm_calls:
            self._trip("max_llm_calls", projected, self.max_llm_calls)
        self.used_llm_calls = projected

    def charge_tokens(self, count: int) -> None:
        self._raise_if_fused()
        if count < 0:
            raise ValueError("charge count cannot be negative")
        projected = self.used_tokens + count
        if projected > self.max_tokens:
            self._trip("max_tokens", projected, self.max_tokens)
        self.used_tokens = projected

    def charge_api_cost_usd(self, amount: Union[int, float, str, Decimal]) -> None:
        self._raise_if_fused()
        increment = Decimal(str(amount))
        if increment < 0:
            raise ValueError("charge amount cannot be negative")
        projected = self.used_api_cost_usd + increment
        if projected > self.max_api_cost_usd:
            self._trip("max_api_cost_usd", projected, self.max_api_cost_usd)
        self.used_api_cost_usd = projected

    def record_llm_usage(
        self,
        calls: int = 0,
        tokens: int = 0,
        cost_usd: Union[int, float, str, Decimal] = 0,
    ) -> None:
        """Charge the three LLM meters atomically; first trip fuses the guard."""
        self._raise_if_fused()
        # Pre-check all three so a later meter cannot partially apply after a
        # earlier meter already incremented in this same call. Charges still
        # apply in order once all pre-checks pass; a trip mid-call still
        # fuses physically.
        pending_calls = self.used_llm_calls + calls
        pending_tokens = self.used_tokens + tokens
        pending_cost = self.used_api_cost_usd + Decimal(str(cost_usd))
        if calls < 0 or tokens < 0 or Decimal(str(cost_usd)) < 0:
            raise ValueError("charge count cannot be negative")
        if pending_calls > self.max_llm_calls:
            self._trip("max_llm_calls", pending_calls, self.max_llm_calls)
        if pending_tokens > self.max_tokens:
            self._trip("max_tokens", pending_tokens, self.max_tokens)
        if pending_cost > self.max_api_cost_usd:
            self._trip("max_api_cost_usd", pending_cost, self.max_api_cost_usd)
        self.used_llm_calls = pending_calls
        self.used_tokens = pending_tokens
        self.used_api_cost_usd = pending_cost


def _classify_change(
    previous: Optional[ContentSnapshot],
    sha256: str,
    fingerprint: str,
    price: Optional[str],
    features: Optional[str],
) -> Optional[str]:
    """Return change_kind, or None when this capture is a pure duplicate."""
    if previous is None:
        return CHANGE_CREATED
    same_payload = (
        previous.sha256 == sha256 or previous.text_fingerprint == fingerprint
    )
    price_changed = previous.price != price
    features_changed = previous.features != features
    if same_payload and not price_changed and not features_changed:
        return None
    if same_payload and price_changed and features_changed:
        return CHANGE_PRICE_AND_FEATURES
    if same_payload and price_changed:
        return CHANGE_PRICE
    if same_payload and features_changed:
        return CHANGE_FEATURES
    return CHANGE_CONTENT


def _render_markdown_card(
    document: DocumentRecord,
    source: SourceRecord,
    snapshots: Iterable[ContentSnapshot],
    exported_at: str,
) -> str:
    history = list(snapshots)
    latest = history[-1] if history else None
    lines = [
        "---",
        "readonly: true",
        "giie_card: true",
        "document_id: {0}".format(document.document_id),
        "source_id: {0}".format(document.source_id),
        "maturity_state: {0}".format(document.maturity_state),
        "commercial_score: {0}".format(document.commercial_score),
        "evidence_confidence: {0}".format(document.evidence_confidence),
        "route: {0}".format(document.route),
        "approval_status: {0}".format(document.approval_status),
        "latest_sha256: {0}".format(latest.sha256 if latest else ""),
        "latest_fingerprint: {0}".format(latest.text_fingerprint if latest else ""),
        "exported_at: {0}".format(exported_at),
        "---",
        "",
        "# {0}".format(document.title or document.document_id),
        "",
        "This card is a read-only export for Obsidian. Do not edit it.",
        "",
        "- Source URL: {0}".format(source.url),
        "- Source title: {0}".format(source.title),
        "- Publisher: {0}".format(source.publisher),
        "- Canonical URL: {0}".format(document.canonical_url),
        "",
        "## Latest snapshot",
        "",
    ]
    if latest is None:
        lines.append("No snapshot is available.")
        lines.append("")
    else:
        lines.extend(
            [
                "- Captured at: {0}".format(latest.captured_at),
                "- Change kind: {0}".format(latest.change_kind),
                "- Price: {0}".format(latest.price if latest.price is not None else ""),
                "- Features: {0}".format(latest.features if latest.features is not None else ""),
                "- SHA-256: {0}".format(latest.sha256),
                "- Text fingerprint: {0}".format(latest.text_fingerprint),
                "",
                "## Price and feature history",
                "",
                "| captured_at | change_kind | price | sha256 |",
                "| --- | --- | --- | --- |",
            ]
        )
        for item in history:
            lines.append(
                "| {0} | {1} | {2} | {3} |".format(
                    item.captured_at,
                    item.change_kind,
                    item.price if item.price is not None else "",
                    item.sha256,
                )
            )
        lines.extend(["", "## Content", "", latest.content, ""])
    return "\n".join(lines)


SQLITE_SCHEMA = """
CREATE TABLE IF NOT EXISTS sources (
    source_id TEXT PRIMARY KEY,
    url TEXT NOT NULL,
    title TEXT,
    publisher TEXT,
    retrieved_at TEXT,
    raw_metadata TEXT
);

CREATE TABLE IF NOT EXISTS documents (
    document_id TEXT PRIMARY KEY,
    source_id TEXT NOT NULL,
    title TEXT,
    canonical_url TEXT,
    maturity_state TEXT NOT NULL,
    commercial_score INTEGER,
    evidence_confidence TEXT,
    route TEXT,
    approval_status TEXT,
    created_at TEXT,
    updated_at TEXT,
    FOREIGN KEY (source_id) REFERENCES sources(source_id)
);

CREATE TABLE IF NOT EXISTS snapshots (
    snapshot_id TEXT PRIMARY KEY,
    document_id TEXT NOT NULL,
    sha256 TEXT NOT NULL,
    text_fingerprint TEXT NOT NULL,
    content TEXT NOT NULL,
    price TEXT,
    features TEXT,
    captured_at TEXT NOT NULL,
    change_kind TEXT NOT NULL,
    FOREIGN KEY (document_id) REFERENCES documents(document_id)
);
"""


class GIIEV2Engine:
    """In-memory GIIE V2.0 working set with one-way SQLite / Markdown export."""

    def __init__(self, budget: Optional[BudgetGuard] = None) -> None:
        self.budget = budget if budget is not None else BudgetGuard()
        self.sources: dict[str, SourceRecord] = {}
        self.documents: dict[str, DocumentRecord] = {}
        self.snapshots: dict[str, list[ContentSnapshot]] = {}
        self._source_ids_by_url: dict[str, str] = {}

    def _ensure_not_fused(self) -> None:
        self.budget._raise_if_fused()

    def get_source(self, source_id: str) -> SourceRecord:
        try:
            return self.sources[source_id]
        except KeyError as exc:
            raise RecordNotFoundError(source_id) from exc

    def get_document(self, document_id: str) -> DocumentRecord:
        try:
            return self.documents[document_id]
        except KeyError as exc:
            raise RecordNotFoundError(document_id) from exc

    def list_snapshots(self, document_id: str) -> list[ContentSnapshot]:
        if document_id not in self.documents:
            raise RecordNotFoundError(document_id)
        return list(self.snapshots.get(document_id, []))

    def upsert_source(
        self,
        url: str,
        title: str = "",
        publisher: str = "",
        source_id: Optional[str] = None,
        retrieved_at: Optional[str] = None,
        raw_metadata: Optional[Mapping[str, Any]] = None,
    ) -> SourceRecord:
        self._ensure_not_fused()
        existing_id = source_id or self._source_ids_by_url.get(url)
        if existing_id and existing_id in self.sources:
            record = self.sources[existing_id]
            if title:
                record.title = title
            if publisher:
                record.publisher = publisher
            if retrieved_at:
                record.retrieved_at = retrieved_at
            if raw_metadata:
                record.raw_metadata.update(dict(raw_metadata))
            return record

        self.budget.charge_sources(1)
        new_id = source_id or _short_id("SRC", url)
        record = SourceRecord(
            source_id=new_id,
            url=url,
            title=title,
            publisher=publisher,
            retrieved_at=retrieved_at or utc_now_iso(),
            raw_metadata=dict(raw_metadata or {}),
        )
        self.sources[new_id] = record
        self._source_ids_by_url[url] = new_id
        return record

    def upsert_document(
        self,
        source_id: str,
        title: str,
        document_id: Optional[str] = None,
        canonical_url: str = "",
        maturity_state: Union[str, MaturityState] = MaturityState.SIGNAL,
    ) -> DocumentRecord:
        self._ensure_not_fused()
        if source_id not in self.sources:
            raise RecordNotFoundError(source_id)
        state = _as_maturity(maturity_state).value
        existing_id = document_id or _short_id("DOC", source_id + "\0" + title + "\0" + canonical_url)
        now = utc_now_iso()
        if existing_id in self.documents:
            record = self.documents[existing_id]
            record.title = title
            record.canonical_url = canonical_url or record.canonical_url
            record.updated_at = now
            return record
        record = DocumentRecord(
            document_id=existing_id,
            source_id=source_id,
            title=title,
            canonical_url=canonical_url,
            maturity_state=state,
            created_at=now,
            updated_at=now,
        )
        self.documents[existing_id] = record
        self.snapshots.setdefault(existing_id, [])
        return record

    def capture_snapshot(
        self,
        document_id: str,
        content: str,
        price: Any = None,
        features: Any = None,
        captured_at: Optional[str] = None,
    ) -> ContentSnapshot:
        self._ensure_not_fused()
        document = self.get_document(document_id)
        digest = content_sha256(content)
        fingerprint = text_fingerprint(content)
        price_value = canonicalize_price(price)
        features_value = canonicalize_features(features)
        history = self.snapshots.setdefault(document_id, [])
        previous = history[-1] if history else None
        change_kind = _classify_change(
            previous, digest, fingerprint, price_value, features_value
        )
        if change_kind is None and previous is not None:
            duplicate = ContentSnapshot(
                snapshot_id=previous.snapshot_id,
                document_id=previous.document_id,
                sha256=previous.sha256,
                text_fingerprint=previous.text_fingerprint,
                content=previous.content,
                price=previous.price,
                features=previous.features,
                captured_at=previous.captured_at,
                change_kind=previous.change_kind,
                is_duplicate=True,
            )
            return duplicate

        stamp = captured_at or utc_now_iso()
        snapshot_id = _short_id(
            "SNAP",
            "|".join(
                [
                    document_id,
                    digest,
                    fingerprint,
                    price_value or "",
                    features_value or "",
                    stamp,
                    change_kind or CHANGE_CREATED,
                    str(len(history)),
                ]
            ),
        )
        snapshot = ContentSnapshot(
            snapshot_id=snapshot_id,
            document_id=document_id,
            sha256=digest,
            text_fingerprint=fingerprint,
            content=content,
            price=price_value,
            features=features_value,
            captured_at=stamp,
            change_kind=change_kind or CHANGE_CREATED,
            is_duplicate=False,
        )
        history.append(snapshot)
        document.updated_at = stamp
        return snapshot

    def ingest(
        self,
        url: str,
        title: str,
        content: str,
        publisher: str = "",
        source_title: str = "",
        canonical_url: str = "",
        source_id: Optional[str] = None,
        document_id: Optional[str] = None,
        price: Any = None,
        features: Any = None,
        raw_metadata: Optional[Mapping[str, Any]] = None,
    ) -> IngestResult:
        """Create or reuse SRC/DOC layers and capture a SNAPSHOT."""
        source = self.upsert_source(
            url=url,
            title=source_title or title,
            publisher=publisher,
            source_id=source_id,
            raw_metadata=raw_metadata,
        )
        document = self.upsert_document(
            source_id=source.source_id,
            title=title,
            document_id=document_id,
            canonical_url=canonical_url or url,
        )
        snapshot = self.capture_snapshot(
            document_id=document.document_id,
            content=content,
            price=price,
            features=features,
        )
        return IngestResult(
            source=source,
            document=document,
            snapshot=snapshot,
            created_new_snapshot=not snapshot.is_duplicate,
        )

    def transition_maturity(
        self,
        document_id: str,
        target: Union[str, MaturityState],
    ) -> DocumentRecord:
        self._ensure_not_fused()
        document = self.get_document(document_id)
        current = _as_maturity(document.maturity_state)
        dest = _as_maturity(target)
        allowed = ALLOWED_TRANSITIONS[current]
        if dest not in allowed:
            raise InvalidTransitionError(current.value, dest.value)
        document.maturity_state = dest.value
        document.updated_at = utc_now_iso()
        return document

    def set_commercial_score(self, document_id: str, score: int) -> DocumentRecord:
        """Set commercial_score independently of evidence_confidence."""
        self._ensure_not_fused()
        if not isinstance(score, int) or isinstance(score, bool) or score < 0 or score > 100:
            raise ValueError("commercial_score must be an int in [0, 100]")
        document = self.get_document(document_id)
        document.commercial_score = score
        self._refresh_route(document)
        document.updated_at = utc_now_iso()
        return document

    def set_evidence_confidence(
        self, document_id: str, confidence: Union[str, EvidenceConfidence]
    ) -> DocumentRecord:
        """Set evidence_confidence independently of commercial_score."""
        self._ensure_not_fused()
        document = self.get_document(document_id)
        document.evidence_confidence = _as_confidence(confidence)
        self._refresh_route(document)
        document.updated_at = utc_now_iso()
        return document

    def score_and_route(
        self,
        document_id: str,
        commercial_score: int,
        evidence_confidence: Union[str, EvidenceConfidence],
    ) -> DocumentRecord:
        self.set_commercial_score(document_id, commercial_score)
        return self.set_evidence_confidence(document_id, evidence_confidence)

    def _refresh_route(self, document: DocumentRecord) -> None:
        if document.commercial_score is None or document.evidence_confidence is None:
            document.route = None
            document.approval_status = None
            return
        route, approval = compute_route(
            document.commercial_score, document.evidence_confidence
        )
        document.route = route
        document.approval_status = approval

    def record_llm_usage(
        self,
        calls: int = 0,
        tokens: int = 0,
        cost_usd: Union[int, float, str, Decimal] = 0,
    ) -> None:
        self.budget.record_llm_usage(calls=calls, tokens=tokens, cost_usd=cost_usd)

    def validated_documents(self) -> list[DocumentRecord]:
        return [item for item in self.documents.values() if item.is_validated()]

    def export_to_sqlite(self, db_path: Union[str, Path]) -> int:
        """One-way authoritative write of validated assets into SQLite.

        Existing rows for the same primary keys are replaced. The in-memory
        working set is never mutated from the database (export is one-way).
        """
        self._ensure_not_fused()
        destination = Path(db_path)
        destination.parent.mkdir(parents=True, exist_ok=True)
        validated = self.validated_documents()
        source_ids = {item.source_id for item in validated}
        connection = sqlite3.connect(destination)
        try:
            connection.executescript(SQLITE_SCHEMA)
            for source_id in sorted(source_ids):
                source = self.get_source(source_id)
                connection.execute(
                    """
                    INSERT OR REPLACE INTO sources (
                        source_id, url, title, publisher, retrieved_at, raw_metadata
                    ) VALUES (?, ?, ?, ?, ?, ?)
                    """,
                    (
                        source.source_id,
                        source.url,
                        source.title,
                        source.publisher,
                        source.retrieved_at,
                        json.dumps(source.raw_metadata, ensure_ascii=True, sort_keys=True),
                    ),
                )
            for document in validated:
                connection.execute(
                    """
                    INSERT OR REPLACE INTO documents (
                        document_id, source_id, title, canonical_url,
                        maturity_state, commercial_score, evidence_confidence,
                        route, approval_status, created_at, updated_at
                    ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                    """,
                    (
                        document.document_id,
                        document.source_id,
                        document.title,
                        document.canonical_url,
                        document.maturity_state,
                        document.commercial_score,
                        document.evidence_confidence,
                        document.route,
                        document.approval_status,
                        document.created_at,
                        document.updated_at,
                    ),
                )
                for snapshot in self.list_snapshots(document.document_id):
                    connection.execute(
                        """
                        INSERT OR REPLACE INTO snapshots (
                            snapshot_id, document_id, sha256, text_fingerprint,
                            content, price, features, captured_at, change_kind
                        ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)
                        """,
                        (
                            snapshot.snapshot_id,
                            snapshot.document_id,
                            snapshot.sha256,
                            snapshot.text_fingerprint,
                            snapshot.content,
                            snapshot.price,
                            snapshot.features,
                            snapshot.captured_at,
                            snapshot.change_kind,
                        ),
                    )
            connection.commit()
        finally:
            connection.close()
        return len(validated)

    def export_markdown_cards(self, cards_dir: Union[str, Path]) -> list[Path]:
        """Write read-only Markdown knowledge cards for validated assets."""
        self._ensure_not_fused()
        directory = Path(cards_dir)
        directory.mkdir(parents=True, exist_ok=True)
        exported_at = utc_now_iso()
        written: list[Path] = []
        for document in self.validated_documents():
            source = self.get_source(document.source_id)
            body = _render_markdown_card(
                document=document,
                source=source,
                snapshots=self.list_snapshots(document.document_id),
                exported_at=exported_at,
            )
            safe_name = re.sub(r"[^A-Za-z0-9._-]+", "_", document.document_id)
            path = directory / "{0}.md".format(safe_name)
            write_text(path, body)
            written.append(path)
        return written

    def export_validated_assets(
        self, db_path: Union[str, Path], cards_dir: Union[str, Path]
    ) -> dict[str, Any]:
        count = self.export_to_sqlite(db_path)
        cards = self.export_markdown_cards(cards_dir)
        return {"documents": count, "cards": [str(path) for path in cards]}


__all__ = [
    "APPROVAL_NOT_REQUIRED",
    "APPROVAL_PENDING_HUMAN",
    "ALLOWED_TRANSITIONS",
    "BudgetExceededError",
    "BudgetGuard",
    "CHANGE_CONTENT",
    "CHANGE_CREATED",
    "CHANGE_FEATURES",
    "CHANGE_PRICE",
    "CHANGE_PRICE_AND_FEATURES",
    "ContentSnapshot",
    "DocumentRecord",
    "EvidenceConfidence",
    "GIIEV2Engine",
    "IngestResult",
    "InvalidTransitionError",
    "MaturityState",
    "READ_ENCODING",
    "RecordNotFoundError",
    "Route",
    "SourceRecord",
    "WRITE_ENCODING",
    "canonicalize_features",
    "canonicalize_price",
    "compute_route",
    "content_sha256",
    "normalize_text",
    "read_text",
    "sha256_text",
    "text_fingerprint",
    "utc_now_iso",
    "write_text",
]
