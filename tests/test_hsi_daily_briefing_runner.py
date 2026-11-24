from datetime import date, datetime, timedelta, timezone
import pytest
from scripts.hang_seng import HangSengError, HangSengQuote
from scripts.hsi_daily_briefing_runner import run_hsi_briefing


def _make_quotes(count: int = 65) -> list[HangSengQuote]:
    base = datetime(2026, 8, 1, tzinfo=timezone.utc)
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


def test_pass_and_notify_wuxian():
    sent = []
    res = run_hsi_briefing(
        date(2026, 11, 24),
        history_provider=lambda s, e: _make_quotes(65),
        notifier=lambda msg: (sent.append(msg) or True, "ok"),
    )
    assert res["passed"] is True
    assert res["decision"] == "PASS"
    assert res["notified"] is True
    assert res["metrics"]["ma60"] == round(sum(20000.0 + i * 10 for i in range(5, 65)) / 60, 2)
    assert "ma_spread_pct" in res["metrics"]
    assert res["metrics"]["alignment_state"] == "\u591a\u5934\u987a\u5411\u6392\u5217"
    assert len(sent) == 1


def test_insufficient_bars_for_ma60():
    with pytest.raises(ValueError):
        run_hsi_briefing(date(2026, 11, 24), history_provider=lambda s, e: _make_quotes(40), notifier=lambda m: (True, "ok"))


def test_upstream_error():
    def broken(s, e):
        raise HangSengError("network down")
    with pytest.raises(HangSengError):
        run_hsi_briefing(date(2026, 11, 24), history_provider=broken, notifier=lambda m: (True, "ok"))


def test_invalid_inputs():
    with pytest.raises(TypeError):
        run_hsi_briefing("2026-11-24")  # type: ignore[arg-type]
    with pytest.raises(ValueError):
        run_hsi_briefing(date(2026, 11, 24), lookback_days=30)


def test_no_trade_signals_and_chinese_risk_notice():
    res = run_hsi_briefing(date(2026, 11, 24), history_provider=lambda s, e: _make_quotes(65), notifier=lambda m: (True, "ok"))
    text = res["briefing_text"]
    for forbidden in ("buy", "sell", "\u4e70\u5165", "\u5356\u51fa", "\u505a\u591a", "\u505a\u7a7a"):
        assert forbidden not in text.lower()
    assert "\u98ce\u9669\u63d0\u793a\uff1a" in text
