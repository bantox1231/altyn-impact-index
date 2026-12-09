"""Курсы валют к сому.

- Сегодня: официальный курс Нацбанка КР (XML), отдаёт только текущий день.
- История (для графика и индекса): открытый currency-api (fawazahmed0), рыночный курс за прошлые даты.
  Официальный курс НБКР за ту же дату перезаписывает рыночный.
"""
from __future__ import annotations

import logging
import re
import xml.etree.ElementTree as ET
from datetime import date, datetime, timedelta
from typing import Iterable

from .. import net
from ..models import Indicator

log = logging.getLogger(__name__)
NBKR_URL = "https://www.nbkr.kg/XML/daily.xml"
HISTORY_URLS = (
    "https://cdn.jsdelivr.net/npm/@fawazahmed0/currency-api@{day}/v1/currencies/usd.json",
    "https://{day}.currency-api.pages.dev/v1/currencies/usd.json",
)
CODES = ("USD", "EUR", "RUB", "KZT", "CNY")


def _official() -> list[Indicator]:
    raw = net.get(NBKR_URL).content.decode("cp1251", errors="replace")
    raw = re.sub(r"^\s*<\?xml[^>]*\?>", "", raw)
    root = ET.fromstring(raw)
    day = datetime.strptime(root.get("Date", ""), "%d.%m.%Y").date().isoformat()
    out = []
    for cur in root.findall("Currency"):
        code = cur.get("ISOCode")
        try:
            nominal = float((cur.findtext("Nominal") or "1").replace(",", "."))
            value = float((cur.findtext("Value") or "").replace(",", ".")) / nominal
        except ValueError:
            continue
        out.append(Indicator(series=f"fx_{code}_KGS", ts=day, value=round(value, 4), unit="KGS",
                             source="nbkr", meta={"official": True}))
    return out


def _history_day(day: str) -> list[Indicator]:
    for tpl in HISTORY_URLS:
        try:
            usd = net.get(tpl.format(day=day), timeout=15).json()["usd"]
            break
        except Exception:
            continue
    else:
        return []
    kgs = usd.get("kgs")
    if not kgs:
        return []
    out = []
    for code in CODES:
        per_usd = 1.0 if code == "USD" else usd.get(code.lower())
        if not per_usd:
            continue
        out.append(Indicator(series=f"fx_{code}_KGS", ts=day, value=round(kgs / per_usd, 4), unit="KGS",
                             source="currency-api", meta={"official": False}))
    return out


def fetch(days: int = 1) -> Iterable[Indicator]:
    # история: только если просят больше одного дня (бэкфилл), сегодняшний день даст НБКР
    if days > 1:
        today = date.today()
        for i in range(days, 0, -1):
            yield from _history_day((today - timedelta(days=i)).isoformat())
    try:
        yield from _official()
    except Exception as e:  # НБКР недоступен — история всё равно сохранится
        log.warning("nbkr official rates failed: %s", e)
