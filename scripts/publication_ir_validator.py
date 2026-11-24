"""Dependency-injected validation for publication IR objects."""
from collections.abc import Callable, Mapping
from typing import Any

PUBLICATION_TYPES = {"research_report", "textbook", "travel_magazine", "business_analysis", "technology_handbook"}
BLOCK_TYPES = {"text", "image", "chart", "diagram", "table", "quote", "footnote"}
REQUIRED_PUBLICATION = ("publication_id", "title", "publication_type", "language", "sections")
REQUIRED_BLOCK = ("block_id", "type", "source_refs", "asset_refs")


def validate_publication_ir(publication: Mapping[str, Any], reference_exists: Callable[[str, str], bool]) -> dict[str, Any]:
    if not isinstance(publication, Mapping) or not callable(reference_exists):
        raise TypeError("publication must be a Mapping and reference_exists must be callable")
    errors: list[dict[str, str]] = []
    stats = {"sections": 0, "blocks": 0, "references_checked": 0}
    missing = [key for key in REQUIRED_PUBLICATION if key not in publication]
    if missing:
        errors.append({"code": "MISSING_FIELD", "path": missing[0]})
        return {"valid": False, "errors": errors, "stats": stats}
    def error(code: str, path: str) -> None:
        errors.append({"code": code, "path": path})
    ids: set[Any] = set()
    def add_id(value: Any, path: str) -> None:
        try:
            duplicate = value in ids
            ids.add(value)
        except TypeError:
            error("INVALID_FIELD", path)
            return
        if duplicate:
            error("DUPLICATE_ID", path)
    add_id(publication["publication_id"], "publication_id")
    if publication["publication_type"] not in PUBLICATION_TYPES:
        error("INVALID_FIELD", "publication_type")
    sections = publication["sections"]
    if not isinstance(sections, list) or not sections:
        error("INVALID_FIELD", "sections")
        sections = []
    stats["sections"] = len(sections)
    for si, section in enumerate(sections):
        sp = f"sections[{si}]"
        if not isinstance(section, Mapping):
            error("INVALID_FIELD", sp); continue
        if "section_id" not in section or "blocks" not in section:
            error("MISSING_FIELD", sp); continue
        add_id(section["section_id"], f"{sp}.section_id")
        blocks = section["blocks"]
        if not isinstance(blocks, list) or not blocks:
            error("INVALID_FIELD", f"{sp}.blocks"); continue
        for bi, block in enumerate(blocks):
            bp = f"{sp}.blocks[{bi}]"
            if not isinstance(block, Mapping):
                error("INVALID_FIELD", bp); continue
            missing_block = [k for k in REQUIRED_BLOCK if k not in block]
            if missing_block:
                error("MISSING_FIELD", f"{bp}.{missing_block[0]}"); continue
            add_id(block["block_id"], f"{bp}.block_id")
            kind = block["type"]
            if kind not in BLOCK_TYPES:
                error("INVALID_FIELD", f"{bp}.type")
            elif kind in {"text", "quote", "footnote"} and (not isinstance(block.get("content"), str) or not block["content"].strip()):
                error("MISSING_FIELD", f"{bp}.content")
            if kind == "image" and not block["asset_refs"]:
                error("MISSING_ASSET_REFERENCE", f"{bp}.asset_refs")
            stats["blocks"] += 1
            for field, source, code in (("source_refs", "source", "SOURCE_NOT_FOUND"), ("asset_refs", "asset", "ASSET_NOT_FOUND")):
                refs = block[field]
                if not isinstance(refs, list):
                    error("INVALID_FIELD", f"{bp}.{field}"); continue
                for ri, ref in enumerate(refs):
                    stats["references_checked"] += 1
                    try:
                        exists = reference_exists(source, ref)
                    except Exception as exc:
                        raise RuntimeError(f"reference lookup failed at {bp}.{field}[{ri}]") from exc
                    if not exists:
                        error(code, f"{bp}.{field}[{ri}]")
    return {"valid": not errors, "errors": errors, "stats": stats}
