"""Evaluate publication QA results without accessing publication artifacts."""
from collections.abc import Callable, Mapping
from typing import Any


def evaluate_publication_qa(
    report: Mapping[str, Any],
    policy_lookup: Callable[[str], Mapping[str, Any] | None],
) -> dict[str, Any]:
    """Return a release decision from supplied checks, findings, and policy."""
    if not isinstance(report, Mapping) or not callable(policy_lookup):
        raise TypeError("report must be a Mapping and policy_lookup must be callable")
    required_fields = ("publication_id", "policy_id", "checks")
    missing_fields = [field for field in required_fields if field not in report]
    if missing_fields:
        return {"status": "MISSING_FIELD", "release_allowed": False,
                "blocking_findings": [], "warnings": [], "missing_checks": [],
                "missing_fields": missing_fields}

    policy_id = report["policy_id"]
    try:
        policy = policy_lookup(policy_id)
    except Exception as exc:
        raise RuntimeError(f"policy lookup failed for {policy_id!r}") from exc
    if policy is None:
        raise ValueError(f"unknown policy: {policy_id!r}")
    if not isinstance(policy, Mapping):
        raise TypeError("policy lookup must return a Mapping or None")

    checks = report["checks"]
    if not isinstance(checks, list):
        raise TypeError("checks must be a list")
    by_id = {item.get("check_id"): item.get("status") for item in checks
             if isinstance(item, Mapping) and isinstance(item.get("check_id"), str)}
    required = policy.get("required_checks", [])
    if not isinstance(required, (list, tuple, set)):
        raise TypeError("required_checks must be a sequence")
    missing_checks = sorted({check for check in required if by_id.get(check) != "PASS"})
    missing_checks.extend(sorted(check for check, status in by_id.items()
                                 if status in {"NOT_RUN", "NOT_VERIFIED"}
                                 and check not in missing_checks))

    blocking_levels = set(policy.get("blocking_severities", []))
    warning_levels = set(policy.get("warning_severities", []))
    findings = report.get("findings", [])
    blocking = sorted({item.get("severity") for item in findings
                       if isinstance(item, Mapping) and item.get("severity") in blocking_levels})
    warnings = sorted({item.get("severity") for item in findings
                       if isinstance(item, Mapping) and item.get("severity") in warning_levels})

    if blocking:
        status = "FAIL"
    elif missing_checks or not checks:
        status = "HOLD"
    elif warnings:
        status = "PARTIAL"
    else:
        status = "PASS"
    return {"status": status, "release_allowed": status == "PASS",
            "blocking_findings": blocking, "warnings": warnings,
            "missing_checks": missing_checks}
