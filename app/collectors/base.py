from __future__ import annotations

from abc import ABC, abstractmethod
from datetime import datetime
from typing import Iterable

from ..models import NewsItem


class Collector(ABC):
    kind: str = "base"  # rss | telegram | gnews | gdelt
    name: str = "base"

    @abstractmethod
    def collect(self, since: datetime | None = None, backfill_days: int | None = None) -> Iterable[NewsItem]:
        """Вернуть новости.

        since          — отбрасывать новости старше этой даты (если известна дата).
        backfill_days  — режим догрузки архива: листать назад на N дней, если источник умеет.
        """

    def __repr__(self) -> str:
        return f"<{self.kind}:{self.name}>"
