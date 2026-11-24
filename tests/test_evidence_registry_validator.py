import pytest

from scripts.evidence_registry_validator import validate_evidence_registry


def example():
    return {"sources": [{"source_id": "S1"}], "claims": [{"claim_id": "C1", "claim_type": "factual", "source_refs": ["S1"]}], "citations": [{"citation_id": "X1", "claim_id": "C1", "source_id": "S1"}]}


def test_valid_with_in_memory_lookup():
    assert validate_evidence_registry(example(), {"S1"}.__contains__) == {"valid": True, "errors": [], "stats": {"sources": 1, "claims": 1, "citations": 1, "sources_checked": 1}}


def test_nonfactual_without_refs_is_allowed():
    obj = {"sources": [], "claims": [{"claim_id": "C", "claim_type": "opinion"}], "citations": []}
    assert validate_evidence_registry(obj, lambda _: False)["valid"]


def test_wrong_list_type_is_structured_error():
    obj = example(); obj["sources"] = "bad"
    result = validate_evidence_registry(obj, lambda _: True)
    assert not result["valid"] and result["errors"][0]["code"] == "INVALID_FIELD"


def test_broken_citation_and_unsupported_fact():
    obj = example(); obj["citations"][0]["source_id"] = "MISSING"
    obj["claims"][0]["source_refs"] = []
    codes = {e["code"] for e in validate_evidence_registry(obj, lambda _: True)["errors"]}
    assert {"BROKEN_CITATION", "UNSUPPORTED_CLAIM"} <= codes


def test_lookup_exception_raises_runtime_error():
    with pytest.raises(RuntimeError):
        validate_evidence_registry(example(), lambda _: 1 / 0)
