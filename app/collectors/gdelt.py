"""GDELT DOC 2.0 API: мировые новости по запросу, архив ~3 месяца.

Отдаёт заголовок и ссылку; полный текст при необходимости достаёт trafilatura.
Лимит GDELT — примерно 1 запрос в 5 секунд, поэтому между запросами пауза.
"""
from __future__ import annotations

import logging
import time
from datetime import datetime, timedelta, timezone
from typing import Iterable

from .. import net
from ..models import NewsItem
from ..utils import to_iso, utcnow
from .base import Collector

log = logging.getLogger(__name__)
API = "https://api.gdeltproject.org/api/v2/doc/doc"
LANGS = {"Russian": "ru", "English": "en", "Kyrgyz": "ky"}


def _gdelt_dt(dt: datetime) -> str:
    return dt.astimezone(timezone.utc).strftime("%Y%m%d%H%M%S")


class GdeltCollector(Collector):
    kind = "gdelt"
    name = "gdelt"

    def __init__(self, queries: list[str], reliability: float = 0.5, default_window_days: int = 2,
                 pause_sec: float = 10.0, **_):
        self.queries = queries
        self.reliability = reliability
        self.default_window_days = default_window_days
        self.pause_sec = pause_sec

    def collect(self, since: datetime | None = None, backfill_days: int | None = None) -> Iterable[NewsItem]:
        end = utcnow()
        start = end - timedelta(days=backfill_days or self.default_window_days)
        for q in self.queries:
            params = {
                # только русско- и англоязычные СМИ: иначе много китайских перепечаток
                "query": f"{q} (sourcelang:russian OR sourcelang:english)", "mode": "artlist", "format": "json", "maxrecords": "250", "sort": "datedesc",
                "startdatetime": _gdelt_dt(start), "enddatetime": _gdelt_dt(end),
            }
            data = None
            for attempt in range(3 if backfill_days else 1):  # в частом плановом сборе не ждём долгих повторов
                try:
                    data = net.get(API, params=params, timeout=60).json()
                    break
                except Exception as e:  # 429 (лимит), таймаут или текст вместо JSON
                    log.warning("gdelt query %r attempt %d failed: %s", q, attempt + 1, str(e)[:120])
                    time.sleep(self.pause_sec * (attempt + 2))
            if data is None:
                continue
            for a in data.get("articles", []):
                try:
                    pub = datetime.strptime(a.get("seendate", ""), "%Y%m%dT%H%M%SZ").replace(tzinfo=timezone.utc)
                except ValueError:
                    pub = None
                if since and pub and pub < since:
                    continue
                yield NewsItem(
                    url=a.get("url", ""),
                    source=f"gdelt:{a.get('domain', '')}",
                    source_type="search",
                    title=a.get("title", "").strip(),
                    text="",
                    published_at=to_iso(pub),
                    found_by=f"gdelt:{q}",
                    source_reliability=self.reliability,
                    lang=LANGS.get(a.get("language", ""), ""),
                    text_is_full=False,
                )
            time.sleep(self.pause_sec)
