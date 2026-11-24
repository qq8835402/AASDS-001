import pytest

from scripts.render_plan_builder import build_render_plan


def capability(renderer_id, outputs=("pdf",), features=("svg",), priority=0, **extra):
    return {"renderer_id": renderer_id, "supported_publication_types": ["travel_magazine"],
            "supported_outputs": list(outputs), "supported_features": list(features),
            "enabled": True, "priority": priority, **extra}


def build(records, outputs=("pdf",), ids=None, features=("svg",)):
    ids = ids or list(records)
    return build_render_plan({"publication_type": "travel_magazine", "required_features": features},
                             outputs, ids, records.get)


def test_priority_order_and_injected_lookup():
    result = build({"a": capability("a", priority=5), "b": capability("b", priority=1)})
    assert result == {"ready": True, "jobs": [{"output": "pdf", "candidates": ["b", "a"]}], "unsupported_outputs": []}


def test_unsupported_output_has_no_candidates():
    result = build({"a": capability("a")}, outputs=("pdf_x",))
    assert result["ready"] is False
    assert result["unsupported_outputs"] == ["pdf_x"]


def test_unknown_output_is_reported():
    result = build({"a": capability("a")}, outputs=("epub",))
    assert result["unsupported_outputs"] == ["epub"]


def test_missing_required_feature_excludes_engine():
    result = build({"a": capability("a", features=("text",))})
    assert result["ready"] is False
    assert result["jobs"] == []


def test_unconfirmed_license_excludes_engine():
    result = build({"a": capability("a", license_status="pending")})
    assert result["jobs"] == []


def test_duplicate_ids_and_lookup_exception():
    result = build({"a": capability("a")}, ids=["a", "a"])
    assert result["error"] == "DUPLICATE_RENDERER_ID"
    with pytest.raises(RuntimeError, match="broken"):
        build_render_plan({"publication_type": "x"}, ["pdf"], ["broken"], lambda _: 1 / 0)


def test_invalid_types_and_publication_type():
    with pytest.raises(TypeError):
        build_render_plan({}, "pdf", [], lambda _: None)
    with pytest.raises(ValueError):
        build_render_plan({"publication_type": ""}, [], [], lambda _: None)
