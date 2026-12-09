"""Полный текст статьи по ссылке (trafilatura) — для новостей, где из RSS/поиска пришёл только анонс."""
from __future__ import annotations

import logging
from concurrent.futures import ThreadPoolExecutor

import trafilatura

from .. import net
from ..models import NewsItem
from .clean import strip_html

log = logging.getLogger(__name__)

# Ссылки Google News закодированы (редирект через JS), Telegram-пост и так целиком
SKIP_DOMAINS = ("news.google.com", "t.me/")
FULL_TEXT_MIN_LEN = 600


def fetch_fulltext(url: str) -> str | None:
    try:
        r = net.get(url, timeout=15)
        text = trafilatura.extract(r.text, include_comments=False, include_tables=False, favor_precision=True)
        return strip_html(text) if text else None
    except Exception as e:  # сеть, 403, кривой HTML — не критично
        log.debug("fulltext failed %s: %s", url, e)
        return None


def enrich(items: list[NewsItem], workers: int = 8) -> int:
    targets = [
        it for it in items
        if it.is_primary and not it.text_is_full and it.url and not any(d in it.url for d in SKIP_DOMAINS)
    ]
    if not targets:
        return 0
    done = 0
    with ThreadPoolExecutor(max_workers=workers) as ex:
        for it, text in zip(targets, ex.map(lambda i: fetch_fulltext(i.url), targets)):
            if text and len(text) > len(it.text):
                it.text = text
                it.text_is_full = len(text) >= 300
                done += 1
    return done
