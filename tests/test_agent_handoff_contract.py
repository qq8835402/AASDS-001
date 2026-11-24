import pytest

from scripts.agent_handoff_contract import create_handoff


def task(**changes):
    value = {
        "task_id": "TASK-001", "domain_id": "dba", "from_agent": "lead",
        "to_agent": "researcher", "agent_domains": {"lead": "dba", "researcher": "dba"},
        "goal": "研究某理论的核心文献", "inputs": {"research_topic": "旅游消费者行为"},
        "expected_outputs": ["文献清单", "文献评价矩阵"], "source_refs": [],
        "constraints": ["保留原始文献出处"], "risk_level": "low",
    }
    value.update(changes)
    return value


def test_dba_handoff_normalized_and_missing_evidence():
    result = create_handoff(task())
    assert result["task_id"] == "TASK-001"
    assert result["status"] == "PENDING_MANUAL_HANDOFF"
    assert result["evidence_status"] == "MISSING"
    assert result["human_approval_required"] is False


def test_five_lines_same_domain_and_high_risk():
    result = create_handoff(task(domain_id="five_lines", agent_domains={"lead": "five_lines", "researcher": "five_lines"}, risk_level="HIGH"))
    assert result["human_approval_required"] is True
    assert result["domain_id"] == "five_lines"


def test_cross_domain_rejected():
    with pytest.raises(ValueError):
        create_handoff(task(agent_domains={"lead": "dba", "researcher": "five_lines"}))


def test_injected_mapping_needs_no_external_service():
    assert create_handoff(task(source_refs=[{"uri": "local://paper"}]))["evidence_status"] == "PROVIDED"


@pytest.mark.parametrize("changes", [
    {"task_id": " "}, {"goal": ""}, {"from_agent": "unknown"},
    {"to_agent": "lead"}, {"risk_level": "urgent"},
])
def test_invalid_boundaries_raise_value_error(changes):
    with pytest.raises(ValueError):
        create_handoff(task(**changes))
