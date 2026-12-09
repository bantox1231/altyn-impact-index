"""RSS-ленты (feedparser). Архива у RSS нет: отдаёт последние 20–100 новостей."""
from __future__ import annotations

from datetime import datetime
from typing import Iterable

import feedparser

from .. import net
from ..models import NewsItem
from ..processing.clean import strip_html
from ..utils import from_struct_time, to_iso
from .base import Collector

FULL_TEXT_MIN_LEN = 600


class RssCollector(Collector):
    kind = "rss"

    def __init__(self, name: str, url: str, source_type: str = "general", reliability: float = 0.8, **_):
        self.name = name
        self.url = url
        self.source_type = source_type
        self.reliability = reliability

    def collect(self, since: datetime | None = None, backfill_days: int | None = None) -> Iterable[NewsItem]:
        feed = feedparser.parse(net.get(self.url).content)
        for e in feed.entries:
            pub = from_struct_time(e.get("published_parsed") or e.get("updated_parsed"))
            if since and pub and pub < since:
                continue
            content = ""
            if e.get("content"):
                content = max((c.get("value", "") for c in e.content), key=len)
            summary = e.get("summary", "")
            text = strip_html(content if len(content) > len(summary) else summary)
            title = strip_html(e.get("title", ""))
            if not title and not text:
                continue
            yield NewsItem(
                url=e.get("link", ""),
                source=self.name,
                source_type=self.source_type,
                title=title,
                text=text,
                published_at=to_iso(pub),
                found_by=f"rss:{self.name}",
                source_reliability=self.reliability,
                text_is_full=len(text) >= FULL_TEXT_MIN_LEN,
            )
