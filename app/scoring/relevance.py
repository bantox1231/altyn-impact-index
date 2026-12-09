from __future__ import annotations

from ..models import NewsItem
from .types import Reason, RelevanceResult


def score_relevance(item: NewsItem) -> RelevanceResult:
    """Слой A (правила) + слой B (близость). Пока заглушка."""
    return RelevanceResult(
        news_id=item.ensure_id(),
        reasons=[Reason("stub", "source", [], 0.0, "фильтр ещё не реализован")],
    )