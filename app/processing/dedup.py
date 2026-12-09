"""Поиск дублей: одну новость перепечатывают несколько сайтов и Telegram-каналов.

Дубли НЕ удаляем: помечаем dup_group_id (id главной копии) и is_primary=False.
Похожесть — коэффициент Жаккара по леммам заголовка за последние N дней.
"""
from __future__ import annotations

import sqlite3
from collections import defaultdict
from datetime import timedelta

from ..utils import to_iso, utcnow
from .normalize import normalize_text

STOP = {
    "в", "на", "и", "с", "по", "о", "об", "за", "из", "к", "у", "от", "до", "для", "не", "что",
    "как", "это", "а", "но", "или", "при", "под", "над", "the", "a", "of", "in", "on", "to",
    "and", "for", "is", "be", "быть", "год", "кыргызстан", "кр",
}
THRESHOLD = 0.6
MIN_TOKENS = 4


def title_tokens(title: str) -> set[str]:
    return {t for t in normalize_text(title).split() if t not in STOP and len(t) > 1}


class Deduper:
    def __init__(self, conn: sqlite3.Connection, days: int = 5):
        self._tokens: dict[str, set[str]] = {}
        self._index: dict[str, set[str]] = defaultdict(set)
        since = to_iso(utcnow() - timedelta(days=days + 30))  # с запасом для архива
        rows = conn.execute(
            "SELECT id, title FROM news WHERE is_primary = 1 AND (published_at >= ? OR published_at IS NULL)",
            (since,),
        ).fetchall()
        for r in rows:
            self._add(r["id"], title_tokens(r["title"] or ""))

    def _add(self, news_id: str, toks: set[str]) -> None:
        self._tokens[news_id] = toks
        for t in toks:
            self._index[t].add(news_id)

    def check(self, news_id: str, title: str) -> tuple[str, bool]:
        """Вернёт (dup_group_id, is_primary) и запомнит новость, если она главная."""
        toks = title_tokens(title)
        if len(toks) >= MIN_TOKENS:
            hits: dict[str, int] = defaultdict(int)
            for t in toks:
                for cand in self._index.get(t, ()):
                    hits[cand] += 1
            best, best_j = None, 0.0
            for cand, inter in hits.items():
                if inter < 2:
                    continue
                union = len(toks | self._tokens[cand])
                j = inter / union if union else 0.0
                if j > best_j:
                    best, best_j = cand, j
            if best is not None and best_j >= THRESHOLD:
                return best, False
        self._add(news_id, toks)
        return news_id, True
