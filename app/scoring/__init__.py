"""Фильтр релевантности и оценка события — зона Партнёра 2.

Контракт: функция score(item: NewsItem) -> ScoredEvent | None.
Пайплайн вызывает её для каждой главной (is_primary) новости
и сохраняет результат в scored_events.
"""
from __future__ import annotations

from ..models import NewsItem, ScoredEvent
from .event import evaluate
from .relevance import score_relevance


def score(item: NewsItem) -> ScoredEvent | None:
    rel = score_relevance(item)
    # Оценка события (раздел 5 ТЗ): тон, категории, влияние, подразделения, overlaps_signal, объяснение.
    # Новости ручного ввода (source_type == "manual") оцениваются всегда: при relevance == 0
    # они получают нули и объяснение «не касается компании».
    return evaluate(item, rel)