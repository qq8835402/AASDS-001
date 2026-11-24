from datetime import date, datetime, timezone
from urllib.parse import parse_qs, urlparse

import pytest

from scripts.hang_seng import HangSengClient, HangSengError


def sample_payload():
    return {
        "chart": {
            "result": [{
                "timestamp": [1704067200, 1704153600],
                "indicators": {"quote": [{
                    "open": [17000, 17100], "high": [17200, 17300],
                    "low": [16900, 17050], "close": [17150, 17250],
                    "volume": [1000, 1200],
                }]},
            }],
            "error": None,
        }
    }


def test_history_parses_quotes_and_builds_inclusive_date_query():
    calls = []

    def fetcher(url, timeout):
        calls.append((url, timeout))
        return sample_payload()

    quotes = HangSengClient(fetcher, timeout=3).history(date(2024, 1, 1), date(2024, 1, 2))

    assert len(quotes) == 2
    assert quotes[0].timestamp == datetime(2024, 1, 1, tzinfo=timezone.utc)
    assert quotes[0].close == 17150.0
    assert quotes[1].volume == 1200
    query = parse_qs(urlparse(calls[0][0]).query)
    assert query["interval"] == ["1d"]
    assert int(query["period2"][0]) - int(query["period1"][0]) == 2 * 86400
    assert calls[0][1] == 3


def test_history_skips_rows_without_close():
    payload = sample_payload()
    payload["chart"]["result"][0]["indicators"]["quote"][0]["close"][0] = None
    quotes = HangSengClient(lambda *_: payload).history(date(2024, 1, 1), date(2024, 1, 2))
    assert len(quotes) == 1
    assert quotes[0].close == 17250


def test_invalid_date_range_rejected_without_fetch():
    fetcher = lambda *_: pytest.fail("fetcher must not be called")
    with pytest.raises(ValueError, match="start_date"):
        HangSengClient(fetcher).history(date(2024, 1, 2), date(2024, 1, 1))


def test_upstream_failure_is_wrapped():
    def fetcher(*_):
        raise OSError("offline")

    with pytest.raises(HangSengError) as exc:
        HangSengClient(fetcher).history(date(2024, 1, 1), date(2024, 1, 2))
    assert isinstance(exc.value.__cause__, OSError)


def test_empty_upstream_result_is_wrapped():
    with pytest.raises(HangSengError):
        HangSengClient(lambda *_: {"chart": {"result": None, "error": None}}).history(
            date(2024, 1, 1), date(2024, 1, 2)
        )


def test_timeout_must_be_positive():
    with pytest.raises(ValueError, match="timeout"):
        HangSengClient(timeout=0)
