"""Build render candidates from injected renderer capability records."""
from collections.abc import Callable, Mapping, Sequence
from typing import Any

OUTPUTS = {"html", "pdf", "pdf_a", "pdf_x"}


def build_render_plan(
    publication: Mapping[str, Any],
    output_targets: Sequence[str],
    renderer_ids: Sequence[str],
    capability_lookup: Callable[[str], Mapping[str, Any] | None],
) -> dict[str, Any]:
    """Return eligible render jobs without invoking a renderer."""
    if (not isinstance(publication, Mapping) or isinstance(output_targets, (str, bytes))
            or not isinstance(output_targets, Sequence) or isinstance(renderer_ids, (str, bytes))
            or not isinstance(renderer_ids, Sequence) or not callable(capability_lookup)):
        raise TypeError("publication, sequences, and capability_lookup have invalid types")
    publication_type = publication.get("publication_type")
    if not isinstance(publication_type, str) or not publication_type.strip():
        raise ValueError("publication_type must be non-empty")
    required = publication.get("required_features", ())
    if isinstance(required, (str, bytes)) or not isinstance(required, Sequence):
        raise TypeError("required_features must be a Sequence")
    if any(not isinstance(item, str) for item in (*output_targets, *renderer_ids, *required)):
        raise TypeError("outputs, renderer IDs, and required features must be strings")
    duplicate = len(set(renderer_ids)) != len(renderer_ids)
    if duplicate:
        return {"ready": False, "jobs": [], "unsupported_outputs": [], "error": "DUPLICATE_RENDERER_ID"}
    records: list[Mapping[str, Any]] = []
    for renderer_id in renderer_ids:
        try:
            record = capability_lookup(renderer_id)
        except Exception as exc:
            raise RuntimeError(f"capability lookup failed for {renderer_id}") from exc
        if record is not None:
            if not isinstance(record, Mapping):
                raise TypeError(f"capability for {renderer_id} must be a Mapping or None")
            records.append(record)
    jobs: list[dict[str, Any]] = []
    unsupported: list[str] = []
    for output in output_targets:
        if output not in OUTPUTS:
            unsupported.append(output)
            continue
        eligible = []
        for record in records:
            if (record.get("enabled") is not True or record.get("license_status", "confirmed") not in {"confirmed", "authorized", "licensed"}
                    or publication_type not in record.get("supported_publication_types", ())
                    or output not in record.get("supported_outputs", ())
                    or not set(required).issubset(record.get("supported_features", ()))):
                continue
            eligible.append(record)
        eligible.sort(key=lambda item: item.get("priority", 0))
        candidates = [item.get("renderer_id") for item in eligible if isinstance(item.get("renderer_id"), str)]
        if candidates:
            jobs.append({"output": output, "candidates": candidates})
        else:
            unsupported.append(output)
    return {"ready": bool(jobs) and not unsupported, "jobs": jobs, "unsupported_outputs": unsupported}
