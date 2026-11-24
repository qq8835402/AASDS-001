from __future__ import annotations

from datetime import date, timedelta
from typing import Any, Callable, Sequence

from scripts.hang_seng_client import HangSengClient, HangSengError, HangSengQuote
from scripts.publication_ir import validate_publication_ir
from scripts.evidence_registry import validate_evidence_registry
from scripts.asset_manifest import validate_asset_manifest
from scripts.render_plan import build_render_plan
from scripts.publication_qa import evaluate_publication_qa
from scripts.feishu_notifier import send_feishu_text


def run_hsi_briefing(end_date: date, *, history_provider: Callable[[date, date], Sequence[HangSengQuote]] | None = None, notifier: Callable[[str], tuple[bool, str]] | None = None, lookback_days: int = 60) -> dict[str, Any]:
    if type(end_date) is not date:
        raise TypeError("end_date must be a date")
    if lookback_days < 30:
        raise ValueError("lookback_days must be at least 30")
    if history_provider is not None and not callable(history_provider):
        raise TypeError("history_provider must be callable")
    if notifier is not None and not callable(notifier):
        raise TypeError("notifier must be callable")
    quotes = (history_provider or HangSengClient().history)(end_date - timedelta(days=lookback_days), end_date)
    if len(quotes) < 30:
        raise ValueError("at least 30 quotes are required")
    closes = [float(q.close) for q in quotes]
    latest = quotes[-1]
    close = closes[-1]
    change_pct = float(latest.change_pct)
    last20 = quotes[-20:]
    high_20d = max(float(q.high) for q in last20)
    low_20d = min(float(q.low) for q in last20)
    averages = {f"ma{n}": sum(closes[-n:]) / n for n in (5, 10, 20, 30)}
    metrics = {"close": close, "change_pct": change_pct, "high_20d": high_20d, "low_20d": low_20d, **averages, "relative_position": "ABOVE_MA30" if close >= averages["ma30"] else "BELOW_MA30"}
    overview = f"HSI closed at {close:.2f}, changing {change_pct:.2f}% for the session."
    levels = f"The 20-session range was {low_20d:.2f} to {high_20d:.2f}. Moving averages: MA5 {averages['ma5']:.2f}, MA10 {averages['ma10']:.2f}, MA20 {averages['ma20']:.2f}, MA30 {averages['ma30']:.2f}. Close is {metrics['relative_position']} ."
    risk = "Risk notice: Descriptive market summary only, not investment advice."
    briefing_text = "\\n\\n".join((overview, levels, risk))
    publication = {"publication_id": f"hsi-{end_date.isoformat()}", "title": "HSI Daily Briefing", "publication_type": "business_analysis", "language": "en", "sections": [{"section_id": "sec-overview", "blocks": [{"block_id": "blk-overview", "type": "text", "content": overview, "source_refs": ["yahoo_hsi"], "asset_refs": []}]}, {"section_id": "sec-levels", "blocks": [{"block_id": "blk-levels", "type": "text", "content": levels, "source_refs": ["yahoo_hsi"], "asset_refs": []}]}, {"section_id": "sec-risk", "blocks": [{"block_id": "blk-risk", "type": "text", "content": risk, "source_refs": ["yahoo_hsi"], "asset_refs": []}]}]}
    ir_res = validate_publication_ir(publication, lambda kind, ref: ref == "yahoo_hsi" if kind == "source" else False)
    registry = {"sources": [{"source_id": "yahoo_hsi"}], "claims": [{"claim_id": "clm-1", "claim_type": "factual", "source_refs": ["yahoo_hsi"]}], "citations": [{"citation_id": "cit-1", "claim_id": "clm-1", "source_id": "yahoo_hsi"}]}
    ev_res = validate_evidence_registry(registry, lambda sid: sid == "yahoo_hsi")
    as_res = validate_asset_manifest({"assets": []}, lambda loc: None)
    rp_res = build_render_plan(publication, ["html"], ["default_html"], lambda rid: {"renderer_id": "default_html", "enabled": True, "license_status": "confirmed", "supported_publication_types": ["business_analysis"], "supported_outputs": ["html"], "supported_features": []})
    report = {"publication_id": publication["publication_id"], "policy_id": "strict", "checks": [{"check_id": "ir", "status": "PASS" if ir_res["valid"] else "FAIL"}, {"check_id": "ev", "status": "PASS" if ev_res["valid"] else "FAIL"}, {"check_id": "as", "status": "PASS" if as_res["valid"] else "FAIL"}, {"check_id": "rp", "status": "PASS" if rp_res["ready"] else "FAIL"}], "findings": [] if (ir_res["valid"] and ev_res["valid"] and as_res["valid"] and rp_res["ready"]) else [{"severity": "ERROR"}]}
    qa_res = evaluate_publication_qa(report, lambda pid: {"required_checks": ["ir", "ev", "as", "rp"], "blocking_severities": ["ERROR"]})
    ok, _ = (notifier or send_feishu_text)(briefing_text)
    return {"passed": bool(qa_res["release_allowed"]), "decision": qa_res["status"], "metrics": metrics, "briefing_text": briefing_text, "notified": bool(ok)}