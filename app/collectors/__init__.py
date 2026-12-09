"""Адаптеры источников. Каждый адаптер приводит новости к единому формату NewsItem.

Добавить источник = написать класс с методом collect(since, backfill_days) и
зарегистрировать его в build_collectors().
"""
from __future__ import annotations

from ..config import sources_config
from .base import Collector
from .gdelt import GdeltCollector
from .google_news import GoogleNewsCollector
from .rss import RssCollector
from .telegram import TelegramCollector


def build_collectors(only: set[str] | None = None) -> list[Collector]:
    cfg = sources_config()
    out: list[Collector] = []
    for c in cfg.get("rss", []):
        out.append(RssCollector(**c))
    for c in cfg.get("telegram", []):
        out.append(TelegramCollector(**c))
    if cfg.get("google_news", {}).get("queries"):
        out.append(GoogleNewsCollector(**cfg["google_news"]))
    if cfg.get("gdelt", {}).get("queries"):
        out.append(GdeltCollector(**cfg["gdelt"]))
    if only:
        out = [c for c in out if c.name in only or c.kind in only]
    return out
