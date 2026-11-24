"""Build a validated, domain-isolated manual agent handoff record."""
from collections.abc import Mapping
from typing import Any

_DOMAINS = {"dba", "five_lines"}
_RISKS = {"low", "medium", "high"}


def create_handoff(task: dict[str, Any]) -> dict[str, Any]:
    """Validate input and return a normalized handoff; no agent is invoked."""
    if not isinstance(task, Mapping):
        raise ValueError("task must be a mapping")
    task_id, goal = task.get("task_id"), task.get("goal")
    if not isinstance(task_id, str) or not task_id.strip():
        raise ValueError("task_id is required")
    if not isinstance(goal, str) or not goal.strip():
        raise ValueError("goal is required")
    domain = task.get("domain_id")
    if domain not in _DOMAINS:
        raise ValueError("domain_id is invalid")
    sender, receiver = task.get("from_agent"), task.get("to_agent")
    if not isinstance(sender, str) or not sender.strip() or not isinstance(receiver, str) or not receiver.strip():
        raise ValueError("from_agent and to_agent are required")
    if sender == receiver:
        raise ValueError("from_agent and to_agent must differ")
    agents = task.get("agent_domains")
    if not isinstance(agents, Mapping) or sender not in agents or receiver not in agents:
        raise ValueError("both agents must exist in agent_domains")
    if agents[sender] != domain or agents[receiver] != domain:
        raise ValueError("both agents must belong to the task domain")
    risk = task.get("risk_level")
    if not isinstance(risk, str) or risk.lower() not in _RISKS:
        raise ValueError("risk_level must be low, medium, or high")
    inputs = task.get("inputs", {})
    outputs = task.get("expected_outputs")
    refs = task.get("source_refs", [])
    constraints = task.get("constraints", [])
    if not isinstance(inputs, Mapping):
        raise ValueError("inputs must be a mapping")
    if not isinstance(outputs, list) or any(not isinstance(x, str) for x in outputs):
        raise ValueError("expected_outputs must be a list of strings")
    if not isinstance(refs, list):
        raise ValueError("source_refs must be a list")
    if not isinstance(constraints, list) or any(not isinstance(x, str) for x in constraints):
        raise ValueError("constraints must be a list of strings")
    return {
        "schema_version": "1.0", "task_id": task_id, "domain_id": domain,
        "from_agent": sender, "to_agent": receiver, "goal": goal,
        "inputs": dict(inputs), "expected_outputs": list(outputs),
        "source_refs": list(refs), "constraints": list(constraints),
        "risk_level": risk.lower(), "human_approval_required": risk.lower() == "high",
        "evidence_status": "MISSING" if not refs else "PROVIDED",
        "status": "PENDING_MANUAL_HANDOFF",
    }
