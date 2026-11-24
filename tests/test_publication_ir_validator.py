from copy import deepcopy

import pytest

from scripts.publication_ir_validator import validate_publication_ir


def publication(blocks=None, sections=None):
    return {"publication_id": "PUB-1", "title": "Title", "publication_type": "research_report", "language": "en",
            "sections": sections if sections is not None else [{"section_id": "SEC-1", "blocks": blocks if blocks is not None else [
                {"block_id": "BLK-1", "type": "text", "content": "Body", "source_refs": [], "asset_refs": []}]}]}


def no_refs(_kind, _ref):
    return True


def test_image_without_content_is_valid():
    obj = publication(blocks=[{"block_id": "BLK-002", "type": "image", "asset_refs": ["IMG-001"], "source_refs": []}])
    assert validate_publication_ir(obj, no_refs)["valid"]


def test_empty_refs_valid_but_empty_sections_invalid():
    assert validate_publication_ir(publication(), no_refs)["valid"]
    assert not validate_publication_ir(publication(sections=[]), no_refs)["valid"]


def test_type_error_and_single_missing_publication_field():
    with pytest.raises(TypeError):
        validate_publication_ir(None, no_refs)
    obj = publication(); del obj["publication_type"]
    result = validate_publication_ir(obj, no_refs)
    assert not result["valid"] and [e["code"] for e in result["errors"]] == ["MISSING_FIELD"]


def test_injected_source_and_asset_lookup():
    available = {("source", "SRC"), ("asset", "IMG")}
    obj = publication(blocks=[{"block_id": "B", "type": "image", "source_refs": ["SRC"], "asset_refs": ["IMG"]}])
    assert validate_publication_ir(obj, lambda kind, ref: (kind, ref) in available)["valid"]


def test_global_id_collisions():
    obj = publication(sections=[{"section_id": "PUB-1", "blocks": [
        {"block_id": "X", "type": "text", "content": "a", "source_refs": [], "asset_refs": []},
        {"block_id": "X", "type": "text", "content": "b", "source_refs": [], "asset_refs": []}]}])
    result = validate_publication_ir(obj, no_refs)
    assert not result["valid"] and any(e["code"] == "DUPLICATE_ID" for e in result["errors"])


def test_missing_reference_has_indexed_path():
    obj = publication(blocks=[{"block_id": "B", "type": "text", "content": "x", "source_refs": ["missing"], "asset_refs": []}])
    result = validate_publication_ir(obj, lambda *_: False)
    assert {"code": "SOURCE_NOT_FOUND", "path": "sections[0].blocks[0].source_refs[0]"} in result["errors"]


def test_callback_exception_preserves_cause():
    def broken(*_):
        raise ConnectionError("offline")
    obj = publication(blocks=[{"block_id": "B", "type": "text", "content": "x", "source_refs": ["S"], "asset_refs": []}])
    with pytest.raises(RuntimeError) as caught:
        validate_publication_ir(obj, broken)
    assert isinstance(caught.value.__cause__, ConnectionError)


def test_immutable_input_and_missing_content_or_image_asset():
    obj = publication(blocks=[{"block_id": "B", "type": "text", "source_refs": [], "asset_refs": []}])
    before = deepcopy(obj)
    result = validate_publication_ir(obj, no_refs)
    assert obj == before and {"code": "MISSING_FIELD", "path": "sections[0].blocks[0].content"} in result["errors"]
    obj = publication(blocks=[{"block_id": "B", "type": "image", "source_refs": [], "asset_refs": []}])
    obj["sections"][0]["blocks"][0].pop("asset_refs")
    result = validate_publication_ir(obj, no_refs)
    assert any(e["code"] == "MISSING_FIELD" for e in result["errors"])
    obj["sections"][0]["blocks"][0]["asset_refs"] = []
    result = validate_publication_ir(obj, no_refs)
    assert any(e["code"] == "MISSING_ASSET_REFERENCE" for e in result["errors"])
