"""Форматы данных — договорённость между сбором (Партнёр 1) и оценкой (Партнёр 2).

NewsItem    — выход сбора, вход фильтра релевантности.
ScoredEvent — выход оценки, вход индекса и экрана.
Indicator   — точка временного ряда внешнего показателя.
"""
from __future__ import annotations

import json
from dataclasses import asdict, dataclass, field
from typing import Any

from .utils import short_hash

SOURCE_TYPES = ("narrow", "general", "search", "manual")


@dataclass
class NewsItem:
    url: str
    source: str  # имя источника: "24.kg", "tg:mchskr", "gnews:Kaktus"...
    source_type: str  # narrow | general | search | manual
    title: str
    text: str = ""
    published_at: str | None = None  # ISO-8601 UTC
    fetched_at: str | None = None
    found_by: str = ""  # лента или поисковый запрос — признак, а не вердикт
    source_reliability: float = 0.7
    lang: str = ""  # ru | en | ky | unknown
    text_is_full: bool = False  # False — только анонс/заголовок
    text_norm: str = ""  # лемматизированный заголовок + текст
    dup_group_id: str = ""  # id главной копии группы дублей
    is_primary: bool = True  # в оценку и индекс идёт только главная копия
    gdelt_tone: float | None = None
    id: str = ""

    def ensure_id(self) -> str:
        if not self.id:
            base = self.url or f"{self.source}|{self.title}|{self.text[:300]}"
            self.id = short_hash(base)
        return self.id

    def to_row(self) -> dict[str, Any]:
        d = asdict(self)
        d["text_is_full"] = int(self.text_is_full)
        d["is_primary"] = int(self.is_primary)
        return d

    @classmethod
    def from_row(cls, row: dict[str, Any]) -> "NewsItem":
        d = {k: row[k] for k in NEWS_COLUMNS if k in row}
        d["text_is_full"] = bool(d.get("text_is_full"))
        d["is_primary"] = bool(d.get("is_primary"))
        return cls(**d)


NEWS_COLUMNS = [f for f in NewsItem.__dataclass_fields__]


@dataclass
class ScoredEvent:
    news_id: str
    relevance: int = 0  # 0..3
    relevance_confidence: str = "high"  # high | low
    channels: list[str] = field(default_factory=list)
    tone: str = "neutral"  # positive | neutral | negative
    categories: dict[str, int] = field(
        default_factory=lambda: {"econ": 0, "polit": 0, "social": 0, "tech": 0, "nature": 0}
    )
    impact: int = 0  # -5..+5
    departments: list[str] = field(default_factory=list)
    reasons: list[dict[str, Any]] = field(default_factory=list)
    explanation_template: str = ""
    explanation_llm: str | None = None
    is_critical: bool = False
    # True, если новость несёт только то, что уже есть в сигналах из показателей
    # (цена золота, курс, нефть, прогноз погоды, сам факт землетрясения).
    # Индекс берёт такие новости с пониженным весом, чтобы не считать событие дважды.
    overlaps_signal: bool = False
    scored_at: str | None = None

    def to_row(self) -> dict[str, Any]:
        d = asdict(self)
        for k in ("channels", "categories", "departments", "reasons"):
            d[k] = json.dumps(d[k], ensure_ascii=False)
        d["is_critical"] = int(self.is_critical)
        d["overlaps_signal"] = int(self.overlaps_signal)
        return d


@dataclass
class Indicator:
    series: str  # например "gold_usd_oz", "fx_USD_KGS", "weather.mine.snowfall_sum", "quake"
    ts: str  # дата или дата-время ISO
    value: float
    unit: str = ""
    source: str = ""
    meta: dict[str, Any] = field(default_factory=dict)

    def to_row(self) -> dict[str, Any]:
        d = asdict(self)
        d["meta"] = json.dumps(self.meta, ensure_ascii=False) if self.meta else None
        return d
