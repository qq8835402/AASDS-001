from datetime import date, datetime, timedelta, timezone
import pytest
from scripts.hang_seng import HangSengError, HangSengQuote
from scripts.hsi_daily_briefing_runner import run_hsi_briefing


def _make_quotes(count: int = 35) -> list[HangSengQuote]:
    base = datetime(2026, 10, 1, tzinfo=timezone.utc)
    return [
        HangSengQuote(
            timestamp=base + timedelta(days=i),
            open=20000.0 + i * 10,
            high=20100.0 + i * 10,
            low=19900.0 + i * 10,
            close=20000.0 + i * 10,
            volume=1000000,
        )
        for i in range(count)
    ]


def test_pass_and_notify():
    sent = []
    res = run_hsi_briefing(
        date(2026, 11, 24),
        history_provider=lambda s, e: _make_quotes(35),
        notifier=lambda msg: (sent.append(msg) or True, "ok"),
    )
    assert res["passed"] is True
    assert res["decision"] == "PASS"
    assert res["notified"] is True
    assert res["metrics"]["ma30"] == round(sum(20000.0 + i * 10 for i in range(5, 35)) / 30, 2)
    assert len(sent) == 1


def test_insufficient_bars():
    with pytest.raises(ValueError):
        run_hsi_briefing(date(2026, 11, 24), history_provider=lambda s, e: _make_quotes(10), notifier=lambda m: (True, "ok"))


def test_upstream_error():
    def broken(s, e):
        raise HangSengError("network down")
    with pytest.raises(HangSengError):
        run_hsi_briefing(date(2026, 11, 24), history_provider=broken, notifier=lambda m: (True, "ok"))


def test_invalid_inputs():
    with pytest.raises(TypeError):
        run_hsi_briefing("2026-11-24")  # type: ignore[arg-type]
    with pytest.raises(ValueError):
        run_hsi_briefing(date(2026, 11, 24), lookback_days=10)


def test_no_trade_signals_and_risk_notice():
    res = run_hsi_briefing(date(2026, 11, 24), history_provider=lambda s, e: _make_quotes(35), notifier=lambda m: (True, "ok"))
    text = res["briefing_text"]
    assert "buy" not in text.lower()
    assert "sell" not in text.lower()
    assert "Risk notice:" in text
