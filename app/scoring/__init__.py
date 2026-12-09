"""Фильтр релевантности и оценка события — зона Партнёра 2.

Контракт: функция score(item: NewsItem) -> ScoredEvent | None.
Пайплайн вызывает её для каждой главной (is_primary) новости
и сохраняет результат в scored_events.
"""
from __future__ import annotations

from ..models import NewsItem, ScoredEvent
from .relevance import score_relevance


def score(item: NewsItem) -> ScoredEvent | None:
    rel = score_relevance(item)

    ev = ScoredEvent(
        news_id=rel.news_id,
        relevance=rel.relevance,
        relevance_confidence=rel.confidence,
        channels=list(rel.channels),
        reasons=[r.to_dict() for r in rel.reasons],
    )

    # Дальше будет оценка события (раздел 5 ТЗ): она берёт rel (geo_level,
    # similar_departments, channels) и заполняет tone, categories, impact, departments.
    # Для source_type == "manual" оценка запускается всегда, даже при relevance == 0.

    return ev