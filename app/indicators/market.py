"""Биржевые цены через публичный chart-API Yahoo Finance (без ключа, есть история)."""
from __future__ import annotations

from datetime import datetime, timezone
from typing import Iterable

from .. import net
from ..config import sources_config
from ..models import Indicator

URL = "https://query1.finance.yahoo.com/v8/finance/chart/{ticker}"


def _range(days: int) -> str:
    for limit, r in ((5, "5d"), (30, "1mo"), (90, "3mo"), (180, "6mo"), (365, "1y")):
        if days <= limit:
            return r
    return "2y"


def fetch(days: int = 7) -> Iterable[Indicator]:
    for item in sources_config().get("market", []):
        data = net.get(URL.format(ticker=item["ticker"]), params={"range": _range(days), "interval": "1d"}).json()
        res = (data.get("chart", {}).get("result") or [None])[0]
        if not res:
            continue
        closes = res["indicators"]["quote"][0].get("close") or []
        for ts, close in zip(res.get("timestamp") or [], closes):
            if close is None:
                continue
            day = datetime.fromtimestamp(ts, tz=timezone.utc).date().isoformat()
            yield Indicator(series=item["series"], ts=day, value=round(float(close), 4),
                            unit=item.get("unit", ""), source=f"yahoo:{item['ticker']}")
