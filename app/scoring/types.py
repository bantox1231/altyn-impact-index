from __future__ import annotations

from dataclasses import asdict, dataclass, field
from enum import Enum
from typing import Any


class GeoLevel(str, Enum):
    NONE = "none"
    WORLD = "world"
    EAEU_CA = "eaeu_ca"   # ЕАЭС и Центральная Азия
    KG = "kg"
    TALAS = "talas"       # Таласская область
    MINE = "mine"         # район рудника, Кара-Ой, перевалы
    COMPANY = "company"   # прямо про компанию


@dataclass
class Reason:
    rule_id: str          # "combo.earthquake_x_talas"
    kind: str             # whitelist | geo | channel | combo | blacklist | source | similarity
    matched: list[str]    # что нашли в тексте
    points: float         # вклад в score, может быть отрицательным
    note: str = ""

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


@dataclass
class RelevanceResult:
    news_id: str
    relevance: int = 0                 # 0..3
    confidence: str = "high"           # high | low (серая зона)
    score: float = 0.0                 # score_rules + k * max_similarity
    channels: list[str] = field(default_factory=list)
    geo_level: GeoLevel = GeoLevel.NONE
    similar_departments: list[tuple[str, float]] = field(default_factory=list)
    reasons: list[Reason] = field(default_factory=list)