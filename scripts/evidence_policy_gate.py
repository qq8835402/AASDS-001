"""Offline policy gate for deciding permitted uses of injected knowledge."""
from collections.abc import Mapping
from typing import Any

_USES = {
    "learning_explanation", "theory_comparison", "research_hypothesis",
    "literature_review_support", "research_method_support", "coursework_submission",
    "trading_signal", "trade_execution", "mechanical_trade_rule",
}
_TRADING_USES = {"trading_signal", "trade_execution", "mechanical_trade_rule"}


def evaluate_evidence_policy(intended_use: str, records: list[dict[str, Any]]) -> dict[str, list[dict[str, Any]]]:
    """Classify records without fetching sources or altering their evidence metadata."""
    if intended_use not in _USES:
        raise ValueError(f"unsupported intended_use: {intended_use!r}")
    if not isinstance(records, list):
        raise ValueError("records must be a list")
    result: dict[str, list[dict[str, Any]]] = {"allowed": [], "limited": [], "blocked": []}
    for index, record in enumerate(records):
        if not isinstance(record, Mapping):
            raise ValueError(f"records[{index}] must be a mapping")
        missing = {"domain_id", "trust_level", "status", "source_refs"} - record.keys()
        if missing:
            raise ValueError(f"records[{index}] missing required fields: {', '.join(sorted(missing))}")
        domain, trust, status = record["domain_id"], record["trust_level"], record["status"]
        refs = record["source_refs"]
        if not isinstance(domain, str) or not domain.strip() or trust not in {"A", "B", "C", "D", "UNKNOWN"} or status not in {"PASS", "PARTIAL", "UNVERIFIED", "UNKNOWN", "NOT_FORMALIZED"} or not isinstance(refs, list):
            raise ValueError(f"records[{index}] has invalid domain, trust_level, status, or source_refs")
        bucket, decision, reason, caveat = "blocked", "BLOCK", "Evidence or intended use does not permit this use.", "Do not treat this record as verified evidence."
        if intended_use in _TRADING_USES:
            reason = "Trading signals, mechanical trade rules, and trade execution are prohibited."
        elif domain == "dba" and intended_use == "coursework_submission":
            reason = "DBA course AI policy prohibits generating directly submittable coursework."
        elif status == "NOT_FORMALIZED" and intended_use in {"learning_explanation", "theory_comparison"}:
            bucket, decision = "limited", "ALLOW_WITH_LIMITATION"
            reason = "Theory is not formalized; use only for qualified theoretical explanation or comparison."
            caveat = "Present as an unformalized theoretical account, not an established or independently validated result."
        elif status == "PASS" and trust == "A" and refs:
            bucket, decision = "allowed", "ALLOW"
            reason, caveat = "A-level record has PASS status and source references.", "Keep claims within the cited sources and stated limitations."
        elif status == "PARTIAL" or trust == "B":
            bucket, decision = "limited", "ALLOW_WITH_LIMITATION"
            reason, caveat = "Partial verification or B-level trust permits restricted use only.", "State the verification limits and do not present as conclusive evidence."
        item = dict(record)
        item.update(use_decision=decision, use_reason=reason, mandatory_caveat=caveat)
        result[bucket].append(item)
    return result
