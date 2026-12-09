"""Публичные Telegram-каналы через веб-версию t.me/s/<канал>.

Без аккаунта и API. Пагинация назад: ?before=<id сообщения>.
У поста нет заголовка — договорились, что заголовок это первая строка.
"""
from __future__ import annotations

import time
from datetime import datetime, timedelta
from typing import Iterable

from bs4 import BeautifulSoup

from .. import net
from ..models import NewsItem
from ..utils import parse_iso, to_iso, utcnow
from .base import Collector

MAX_TITLE = 250


class TelegramCollector(Collector):
    kind = "telegram"

    def __init__(self, name: str, channel: str, source_type: str = "general", reliability: float = 0.8,
                 max_pages: int = 80, **_):
        self.name = name
        self.channel = channel
        self.source_type = source_type
        self.reliability = reliability
        self.max_pages = max_pages

    def _page(self, before: int | None) -> list[tuple[int, datetime | None, str]]:
        url = f"https://t.me/s/{self.channel}"
        html = net.get(url, params={"before": before} if before else None).text
        soup = BeautifulSoup(html, "lxml")
        out = []
        for w in soup.select("div.tgme_widget_message"):
            post = w.get("data-post") or ""
            if "/" not in post:
                continue
            try:
                mid = int(post.rsplit("/", 1)[1])
            except ValueError:
                continue
            node = w.select_one(".tgme_widget_message_text")
            if node is None:  # фото/видео без подписи
                continue
            for br in node.find_all("br"):
                br.replace_with("\n")
            text = node.get_text().strip()
            tm = w.select_one(".tgme_widget_message_date time")
            dt = parse_iso(tm.get("datetime")) if tm is not None else None
            out.append((mid, dt, text))
        return out

    def collect(self, since: datetime | None = None, backfill_days: int | None = None) -> Iterable[NewsItem]:
        if backfill_days:
            since = utcnow() - timedelta(days=backfill_days)
            max_pages = self.max_pages
        else:
            max_pages = 1
        before = None
        for _ in range(max_pages):
            msgs = self._page(before)
            if not msgs:
                break
            for mid, dt, text in msgs:
                if since and dt and dt < since:
                    continue
                lines = [ln.strip() for ln in text.split("\n") if ln.strip()]
                if not lines:
                    continue
                title = lines[0][:MAX_TITLE]
                body = "\n".join(lines[1:]) if len(lines) > 1 else ""
                yield NewsItem(
                    url=f"https://t.me/{self.channel}/{mid}",
                    source=f"tg:{self.channel}",
                    source_type=self.source_type,
                    title=title,
                    text=body,
                    published_at=to_iso(dt),
                    found_by=f"tg:{self.channel}",
                    source_reliability=self.reliability,
                    text_is_full=len(text) >= 300,
                )
            oldest_id = min(m[0] for m in msgs)
            oldest_dt = min((m[1] for m in msgs if m[1]), default=None)
            if since is None or (oldest_dt and oldest_dt < since) or oldest_id <= 1:
                break
            before = oldest_id
            time.sleep(1.0)  # вежливо к t.me
