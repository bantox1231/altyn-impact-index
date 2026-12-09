"""Внешние показатели: курсы НБКР, золото и нефть, погода у рудника и на перевалах, землетрясения.

В фильтр новостей не идут — отдельный контур, сразу в индекс.
"""
from __future__ import annotations

import logging
from typing import Callable, Iterable

from ..models import Indicator
from . import market, nbkr, quakes, weather

log = logging.getLogger(__name__)

# имя -> функция(days) -> Iterable[Indicator]
FETCHERS: dict[str, Callable[[int], Iterable[Indicator]]] = {
    "nbkr": nbkr.fetch,
    "market": market.fetch,
    "weather": weather.fetch,
    "quakes": quakes.fetch,
}
