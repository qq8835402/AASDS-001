"""Offline structural validation for publication evidence registries."""
from collections.abc import Callable, Mapping
from typing import Any


def validate_evidence_registry(registry: Mapping[str, Any], source_exists: Callable[[str], bool]) -> dict[str, Any]:
    if not isinstance(registry, Mapping) or not callable(source_exists):
        raise TypeError("registry must be a Mapping and source_exists must be callable")
    errors: list[dict[str, str]] = []
    stats = {"sources": 0, "claims": 0, "citations": 0, "sources_checked": 0}

    def error(code: str, path: str, message: str) -> None:
        errors.append({"code": code, "path": path, "message": message})

    fields = ("sources", "claims", "citations")
    for field in fields:
        if field not in registry:
            error("MISSING_FIELD", field, "必需字段缺失")
        elif not isinstance(registry[field], list):
            error("INVALID_FIELD", field, "必须为列表")
        else:
            stats[field] = len(registry[field])
    ids: dict[str, set[Any]] = {"source_id": set(), "claim_id": set(), "citation_id": set()}
    source_ids: set[Any] = set()
    claim_ids: set[Any] = set()
    for field, id_key in (("sources", "source_id"), ("claims", "claim_id"), ("citations", "citation_id")):
        items = registry.get(field, [])
        if not isinstance(items, list):
            continue
        for i, item in enumerate(items):
            path = f"{field}[{i}]"
            if not isinstance(item, Mapping):
                error("INVALID_FIELD", path, "条目必须为对象")
                continue
            if id_key not in item:
                error("MISSING_FIELD", f"{path}.{id_key}", "必需字段缺失")
                continue
            value = item[id_key]
            try:
                duplicate = value in ids[id_key]
                ids[id_key].add(value)
            except TypeError:
                error("INVALID_FIELD", f"{path}.{id_key}", "标识必须可哈希")
                continue
            if duplicate:
                error("DUPLICATE_ID", f"{path}.{id_key}", "标识重复")
            if id_key == "source_id":
                source_ids.add(value)
            elif id_key == "claim_id":
                claim_ids.add(value)
    claims = registry.get("claims", [])
    if isinstance(claims, list):
        for i, claim in enumerate(claims):
            if not isinstance(claim, Mapping):
                continue
            refs = claim.get("source_refs", [])
            if not isinstance(refs, list):
                error("INVALID_FIELD", f"claims[{i}].source_refs", "必须为列表")
                continue
            if claim.get("claim_type") == "factual" and not refs:
                error("UNSUPPORTED_CLAIM", f"claims[{i}].source_refs", "事实主张缺少来源")
            for j, ref in enumerate(refs):
                if ref not in source_ids:
                    error("SOURCE_NOT_FOUND", f"claims[{i}].source_refs[{j}]", "来源不存在")
                    continue
                stats["sources_checked"] += 1
                try:
                    exists = source_exists(ref)
                except Exception as exc:
                    raise RuntimeError(f"source lookup failed at claims[{i}].source_refs[{j}]") from exc
                if not exists:
                    error("SOURCE_NOT_FOUND", f"claims[{i}].source_refs[{j}]", "来源不存在")
    citations = registry.get("citations", [])
    if isinstance(citations, list):
        for i, citation in enumerate(citations):
            if not isinstance(citation, Mapping):
                continue
            if citation.get("claim_id") not in claim_ids or citation.get("source_id") not in source_ids:
                error("BROKEN_CITATION", f"citations[{i}]", "引用指向不存在的主张或来源")
    return {"valid": not errors, "errors": errors, "stats": stats}
