import pytest

from scripts.publication_qa_gate import evaluate_publication_qa


POLICY = {"required_checks": ["font_embedding", "page_rendering"],
          "blocking_severities": ["P0"], "warning_severities": ["P1", "P2"]}


def report(**updates):
    data = {"publication_id": "PUB-001", "policy_id": "professional_pdf",
            "checks": [{"check_id": "font_embedding", "status": "PASS"},
                       {"check_id": "page_rendering", "status": "PASS"}],
            "findings": [], "artifacts": [{"type": "pdf", "verified": True}]}
    data.update(updates)
    return data


def lookup(policy_id):
    return POLICY if policy_id == "professional_pdf" else None


def test_all_required_checks_pass_allows_release():
    result = evaluate_publication_qa(report(), lookup)
    assert result["status"] == "PASS" and result["release_allowed"]


def test_missing_required_check_holds():
    result = evaluate_publication_qa(report(checks=[{"check_id": "font_embedding", "status": "PASS"}]), lookup)
    assert result["status"] == "HOLD" and result["missing_checks"] == ["page_rendering"]


def test_unknown_policy_raises_value_error():
    with pytest.raises(ValueError):
        evaluate_publication_qa(report(policy_id="unknown"), lookup)


def test_injected_memory_lookup_is_sufficient():
    calls = []
    result = evaluate_publication_qa(report(), lambda key: calls.append(key) or POLICY)
    assert result["status"] == "PASS" and calls == ["professional_pdf"]


def test_blocking_finding_fails():
    result = evaluate_publication_qa(report(findings=[{"severity": "P0"}]), lookup)
    assert result["status"] == "FAIL" and not result["release_allowed"]


def test_warning_finding_is_partial():
    result = evaluate_publication_qa(report(findings=[{"severity": "P1"}]), lookup)
    assert result["status"] == "PARTIAL" and result["warnings"] == ["P1"]


def test_unverified_check_holds_even_without_findings():
    result = evaluate_publication_qa(report(checks=[{"check_id": "font_embedding", "status": "NOT_VERIFIED"}]), lookup)
    assert result["status"] == "HOLD"


def test_missing_fields_and_bad_inputs():
    assert evaluate_publication_qa({}, lookup)["status"] == "MISSING_FIELD"
    with pytest.raises(TypeError):
        evaluate_publication_qa(None, lookup)
