"""Small client for retrieving Hang Seng Index chart data."""

from __future__ import annotations

from dataclasses import dataclass
from datetime import date, datetime, timezone
from typing import Any, Callable
from urllib.parse import urlencode
from urllib.request import urlopen


YAHOO_CHART_URL = "https://query1.finance.yahoo.com/v8/finance/chart/%5EHSI"


@dataclass(frozen=True)
class HangSengQuote:
    """One daily Hang Seng Index candle."""

    timestamp: datetime
    open: float | None
    high: float | None
    low: float | None
    close: float
    volume: int | None


class HangSengError(RuntimeError):
    """Raised when the upstream response cannot provide index data."""


def _default_fetch(url: str, timeout: float) -> dict[str, Any]:
    from urllib.request import Request
    req = Request(url, headers={"User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64)"})
    with urlopen(req, timeout=timeout) as response:
        import json

        return json.loads(response.read().decode("utf-8"))


class HangSengClient:
    """Fetch daily index history via Yahoo Finance's chart endpoint.

    The fetcher injection point makes callers and tests independent of network
    access. Dates are interpreted as UTC calendar dates and end_date is inclusive.
    """

    def __init__(
        self,
        fetcher: Callable[[str, float], dict[str, Any]] | None = None,
        timeout: float = 10.0,
    ) -> None:
        if timeout <= 0:
            raise ValueError("timeout must be positive")
        self._fetcher = fetcher or _default_fetch
        self._timeout = timeout

    def history(self, start_date: date, end_date: date) -> list[HangSengQuote]:
        """Return daily quotes between the supplied dates, inclusive."""
        if start_date > end_date:
            raise ValueError("start_date must be on or before end_date")
        params = urlencode({
            "period1": int(datetime.combine(start_date, datetime.min.time(), timezone.utc).timestamp()),
            "period2": int(datetime.combine(end_date, datetime.min.time(), timezone.utc).timestamp()) + 86400,
            "interval": "1d",
            "events": "history",
        })
        try:
            payload = self._fetcher(f"{YAHOO_CHART_URL}?{params}", self._timeout)
            result = payload["chart"]["result"][0]
            timestamps = result["timestamp"]
            quote = result["indicators"]["quote"][0]
            quotes: list[HangSengQuote] = []
            for index, raw_timestamp in enumerate(timestamps):
                close = quote["close"][index]
                if close is None:
                    continue
                ts = datetime.fromtimestamp(raw_timestamp, tz=timezone.utc)
                quotes.append(HangSengQuote(
                    timestamp=ts,
                    open=quote["open"][index],
                    high=quote["high"][index],
                    low=quote["low"][index],
                    close=float(close),
                    volume=quote["volume"][index],
                ))
            return quotes
        except HangSengError:
            raise
        except Exception as exc:
            raise HangSengError("unable to retrieve Hang Seng Index history") from exc
