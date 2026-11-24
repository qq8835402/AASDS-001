import pytest

from scripts.knowledge_contract import validate_knowledge_records


def record(domain="five_lines", knowledge_id="FL-K-001"):
    return {
        "domain_id": domain, "knowledge_id": knowledge_id, "title": "30均线法则",
        "content": "原始知识内容", "source_refs": [{"source_id": "FL-BOOK-04", "locator": "PDF p051 / 书内31", "evidence_id": "EV-054R"}],
        "trust_level": "A", "status": "PASS", "limitations": [],
    }


def test_valid_record_preserved():
    item = record()
    assert validate_knowledge_records([item]) == [item]


def test_same_id_allowed_in_separate_domains():
    assert len(validate_knowledge_records([record("dba", "K-1"), record("five_lines", "K-1")])) == 2


def test_missing_source_refs_rejected():
    item = record()
    del item["source_refs"]
    with pytest.raises(ValueError):
        validate_knowledge_records([item])


def test_in_memory_batch_offline():
    assert validate_knowledge_records([record()])[0]["status"] == "PASS"


def test_duplicate_id_within_domain_rejects_batch():
    with pytest.raises(ValueError):
        validate_knowledge_records([record(), record()])


def test_empty_batch():
    assert validate_knowledge_records([]) == []
