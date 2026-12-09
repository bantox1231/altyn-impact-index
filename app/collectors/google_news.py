"""Google News RSS по поисковым запросам (Кыргызстан и мир).

Ссылки закодированы Google, полный текст по ним не достать — text_is_full=False.
Оператор `when:Nd` ограничивает период — используем его для догрузки архива.
"""
from __future__ import annotations

import time
from datetime import datetime
from typing import Iterable

import feedparser

from .. import net
from ..models import NewsItem
from ..processing.clean import strip_html
from ..utils import from_struct_time, to_iso
from .base import Collector

URL = "https://news.google.com/rss/search"


class GoogleNewsCollector(Collector):
    kind = "gnews"
    name = "google_news"

    def __init__(self, queries: list[str], hl: str = "ru", gl: str = "KG", reliability: float = 0.6,
                 default_window_days: int = 2, **_):
        self.queries = queries
        self.hl, self.gl = hl, gl
        self.reliability = reliability
        self.default_window_days = default_window_days

    def collect(self, since: datetime | None = None, backfill_days: int | None = None) -> Iterable[NewsItem]:
        days = backfill_days or self.default_window_days
        for q in self.queries:
            params = {"q": f"{q} when:{days}d", "hl": self.hl, "gl": self.gl, "ceid": f"{self.gl}:{self.hl}"}
            try:
                feed = feedparser.parse(net.get(URL, params=params).content)
            except Exception:
                continue
            for e in feed.entries:
                pub = from_struct_time(e.get("published_parsed"))
                if since and pub and pub < since:
                    continue
                src = (e.get("source") or {}).get("title", "") or "unknown"
                title = strip_html(e.get("title", ""))
                suffix = f" - {src}"
                if title.endswith(suffix):
                    title = title[: -len(suffix)]
                yield NewsItem(
                    url=e.get("link", ""),
                    source=f"gnews:{src}",
                    source_type="search",
                    title=title,
                    text="",
                    published_at=to_iso(pub),
                    found_by=f"gnews:{q}",
                    source_reliability=self.reliability,
                    text_is_full=False,
                )
            time.sleep(1.0)
