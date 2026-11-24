"""Validation for normalized knowledge records shared by isolated domains."""
from collections.abc import Mapping
from typing import Any

_DOMAINS = {"dba", "five_lines"}
_TRUST_LEVELS = {"A", "B", "C", "D", "UNKNOWN"}
_STATUSES = {"PASS", "PARTIAL", "UNVERIFIED", "UNKNOWN", "NOT_FORMALIZED"}
_REQUIRED = {"domain_id", "knowledge_id", "title", "content", "source_refs", "trust_level", "status", "limitations"}


def validate_knowledge_records(records: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """Validate an injected batch and return its records without modifying them."""
    if not isinstance(records, list):
        raise ValueError("records must be a list")
    seen: set[tuple[str, str]] = set()
    for index, record in enumerate(records):
        if not isinstance(record, Mapping):
            raise ValueError(f"records[{index}] must be a mapping")
        missing = _REQUIRED - record.keys()
        if missing:
            raise ValueError(f"records[{index}] missing required fields: {', '.join(sorted(missing))}")
        domain = record["domain_id"]
        if domain not in _DOMAINS:
            raise ValueError(f"records[{index}].domain_id is invalid")
        knowledge_id = record["knowledge_id"]
        if not isinstance(knowledge_id, str) or not knowledge_id.strip():
            raise ValueError(f"records[{index}].knowledge_id must be non-empty")
        key = (domain, knowledge_id)
        if key in seen:
            raise ValueError(f"duplicate knowledge_id in domain: {domain}/{knowledge_id}")
        seen.add(key)
        refs = record["source_refs"]
        if not isinstance(refs, list) or not refs:
            raise ValueError(f"records[{index}].source_refs must be a non-empty list")
        for ref_index, ref in enumerate(refs):
            if not isinstance(ref, Mapping) or not str(ref.get("source_id", "")).strip() or not str(ref.get("locator", "")).strip():
                raise ValueError(f"records[{index}].source_refs[{ref_index}] requires source_id and locator")
        if record["trust_level"] not in _TRUST_LEVELS:
            raise ValueError(f"records[{index}].trust_level is invalid")
        if record["status"] not in _STATUSES:
            raise ValueError(f"records[{index}].status is invalid")
        if not isinstance(record["limitations"], list):
            raise ValueError(f"records[{index}].limitations must be a list")
    return records
