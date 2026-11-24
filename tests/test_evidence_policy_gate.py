import pytest

from scripts.evidence_policy_gate import evaluate_evidence_policy


def record(**changes):
    value = {"domain_id": "five_lines", "knowledge_id": "FL-K-001", "trust_level": "A", "status": "PASS", "source_refs": [{"source_id": "S1", "locator": "p.1"}], "limitations": []}
    value.update(changes)
    return value


def test_a_pass_with_source_is_allowed_offline():
    result = evaluate_evidence_policy("research_hypothesis", [record()])
    assert len(result["allowed"]) == 1
    assert result["allowed"][0]["use_decision"] == "ALLOW"


def test_b_partial_is_limited_with_caveat():
    result = evaluate_evidence_policy("research_hypothesis", [record(trust_level="B", status="PARTIAL")])
    assert result["limited"][0]["use_decision"] == "ALLOW_WITH_LIMITATION"
    assert result["limited"][0]["mandatory_caveat"]


def test_five_lines_trading_signal_is_blocked():
    result = evaluate_evidence_policy("trading_signal", [record()])
    assert result["blocked"][0]["use_decision"] == "BLOCK"


def test_dba_coursework_is_blocked():
    result = evaluate_evidence_policy("coursework_submission", [record(domain_id="dba")])
    assert result["blocked"][0]["use_decision"] == "BLOCK"


def test_not_formalized_explanation_only_limited():
    result = evaluate_evidence_policy("learning_explanation", [record(status="NOT_FORMALIZED")])
    assert result["limited"][0]["use_decision"] == "ALLOW_WITH_LIMITATION"


def test_unverified_and_empty_inputs():
    assert evaluate_evidence_policy("research_hypothesis", []) == {"allowed": [], "limited": [], "blocked": []}
    assert evaluate_evidence_policy("research_hypothesis", [record(status="UNVERIFIED")])["blocked"]


def test_invalid_use_and_missing_fields_raise():
    with pytest.raises(ValueError):
        evaluate_evidence_policy("unknown", [])
    with pytest.raises(ValueError):
        evaluate_evidence_policy("learning_explanation", [{"domain_id": "dba"}])
