from datetime import date, timedelta
from unittest.mock import patch
import pytest
from scripts.hsi_daily_briefing_runner import run_hsi_briefing
from scripts.hang_seng_client import HangSengQuote, HangSengError


def quotes(count=35):
    start = date(2026, 1, 1)
    return [HangSengQuote(date=start + timedelta(days=i), close=100.0 + i, high=101.0 + i, low=99.0 + i, change_pct=0.5) for i in range(count)]


def test_success_and_ma30():
    data = quotes()
    with patch("scripts.hsi_daily_briefing_runner.validate_publication_ir", return_value={"valid": True}), patch("scripts.hsi_daily_briefing_runner.validate_evidence_registry", return_value={"valid": True}), patch("scripts.hsi_daily_briefing_runner.validate_asset_manifest", return_value={"valid": True}), patch("scripts.hsi_daily_briefing_runner.build_render_plan", return_value={"ready": True}), patch("scripts.hsi_daily_briefing_runner.evaluate_publication_qa", return_value={"release_allowed": True, "status": "PASS"}):
        result = run_hsi_briefing(date(2026, 2, 4), history_provider=lambda a, b: data, notifier=lambda text: (True, "ok"))
    assert result["passed"] is True
    assert result["decision"] == "PASS"
    assert result["notified"] is True
    assert result["metrics"]["ma30"] == sum(range(105, 135)) / 30


def test_short_history_rejected():
    with pytest.raises(ValueError):
        run_hsi_briefing(date(2026, 2, 4), history_provider=lambda a, b: quotes(29), notifier=lambda text: (True, "ok"))


def test_provider_error_propagates():
    def fail(a, b):
        raise HangSengError("upstream")
    with pytest.raises(HangSengError):
        run_hsi_briefing(date(2026, 2, 4), history_provider=fail)


def test_argument_validation():
    with pytest.raises(TypeError):
        run_hsi_briefing("2026-02-04", history_provider=lambda a, b: quotes())
    with pytest.raises(ValueError):
        run_hsi_briefing(date(2026, 2, 4), lookback_days=10, history_provider=lambda a, b: quotes())


def test_no_trade_language_and_risk_notice():
    with patch("scripts.hsi_daily_briefing_runner.validate_publication_ir", return_value={"valid": True}), patch("scripts.hsi_daily_briefing_runner.validate_evidence_registry", return_value={"valid": True}), patch("scripts.hsi_daily_briefing_runner.validate_asset_manifest", return_value={"valid": True}), patch("scripts.hsi_daily_briefing_runner.build_render_plan", return_value={"ready": True}), patch("scripts.hsi_daily_briefing_runner.evaluate_publication_qa", return_value={"release_allowed": True, "status": "PASS"}):
        result = run_hsi_briefing(date(2026, 2, 4), history_provider=lambda a, b: quotes(), notifier=lambda text: (True, "ok"))
    text = result["briefing_text"].lower()
    assert "buy" not in text
    assert "sell" not in text
    assert "Risk notice:" in result["briefing_text"]