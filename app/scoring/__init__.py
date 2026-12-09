"""Фильтр релевантности и оценка события — зона Партнёра 2.

Контракт: функция score(item: NewsItem) -> ScoredEvent | None.
Пайплайн вызывает её для каждой главной (is_primary) новости и сохраняет результат в scored_events.
Пока здесь заглушка: возвращает None, и в scored_events ничего не пишется.
"""
from __future__ import annotations

from ..models import NewsItem, ScoredEvent


def score(item: NewsItem) -> ScoredEvent | None:
    # TODO(Партнёр 2): фильтр релевантности (правила + e5-близость) и оценка по карте факторов.
    return None
