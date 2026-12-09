"""Загрузка и проверка словарей фильтра (config/relevance.yaml)."""
from __future__ import annotations

from dataclasses import dataclass
from functools import lru_cache

from ..config import load_yaml
from .matcher import Doc, Pattern, compile_pattern, find
from .types import GeoLevel

CATEGORY_KEYS = ("econ", "polit", "social", "tech", "nature")

GEO_RANK = {
    GeoLevel.NONE: 0, GeoLevel.WORLD: 1, GeoLevel.EAEU_CA: 2, GeoLevel.KG: 3,
    GeoLevel.TALAS: 4, GeoLevel.MINE: 5, GeoLevel.COMPANY: 6,
}
GEO_SECTION_LEVELS = {GeoLevel.WORLD, GeoLevel.EAEU_CA, GeoLevel.KG, GeoLevel.TALAS, GeoLevel.MINE}


@dataclass(frozen=True)
class Entry:
    pat: Pattern
    pts: float
    level: GeoLevel | None = None
    note: str = ""
    needs: tuple = ()      # второй сигнал: запись считается, только если найден один из них
    channel: str = ""      # для ky_emergency: к какому каналу относится


@dataclass(frozen=True)
class Trigger:
    pat: Pattern
    pts: float
    solo: bool


@dataclass(frozen=True)
class Channel:
    id: str
    name: str
    triggers: tuple
    context: tuple
    window: int
    min_geo: GeoLevel
    categories: dict
    department_ids: tuple
    sign: str
    base: float
    signal_overlap: bool
    overlap_cancel: tuple


@dataclass(frozen=True)
class Rules:
    whitelist: tuple
    geo: tuple
    blacklist: tuple
    ky_emergency: tuple
    foreign: tuple
    channels: tuple
    departments: dict  # id -> name


def _geo_level(value: str, where: str) -> GeoLevel:
    try:
        return GeoLevel(value)
    except ValueError:
        raise ValueError(f"{where}: неизвестный уровень географии {value!r}")


def _number(value, where: str) -> float:
    if not isinstance(value, (int, float)) or isinstance(value, bool):
        raise ValueError(f"{where}: pts должен быть числом, а не {value!r}")
    return float(value)


def _entries(cfg: dict, section: str, with_level: bool = False) -> tuple:
    out = []
    for i, e in enumerate(cfg.get(section) or []):
        where = f"{section}[{i}]"
        if "p" not in e or "pts" not in e:
            raise ValueError(f"{where}: нужны поля p и pts")
        level = None
        if with_level:
            level = _geo_level(e.get("level", ""), where)
            if level not in GEO_SECTION_LEVELS:
                raise ValueError(f"{where}: уровень {level.value!r} здесь не допускается")
        out.append(Entry(
            pat=compile_pattern(e["p"]),
            pts=_number(e["pts"], where),
            level=level,
            note=e.get("note", ""),
            needs=tuple(compile_pattern(n) for n in e.get("needs") or []),
            channel=e.get("channel", ""),
        ))
    return tuple(out)


def _channel(raw: dict, dept_ids: set) -> Channel:
    cid = raw.get("id", "?")
    where = f"channel {cid}"
    if not raw.get("triggers"):
        raise ValueError(f"{where}: нет триггеров")

    cats = {k: 0 for k in CATEGORY_KEYS}
    for k, v in (raw.get("categories") or {}).items():
        if k not in cats:
            raise ValueError(f"{where}: неизвестная категория {k!r}")
        cats[k] = int(v)

    deps = tuple(raw.get("departments") or [])
    for d in deps:
        if d not in dept_ids:
            raise ValueError(f"{where}: подразделения {d!r} нет в departments.yaml")

    context = tuple(compile_pattern(p) for p in raw.get("context") or [])
    triggers = []
    for t in raw["triggers"]:
        solo = bool(t.get("solo", not context))
        triggers.append(Trigger(compile_pattern(t["p"]), _number(t["pts"], where), solo))

    return Channel(
        id=cid,
        name=raw["name"],
        triggers=tuple(triggers),
        context=context,
        window=int(raw.get("window", 10)),
        min_geo=_geo_level(raw.get("min_geo", "none"), where),
        categories=cats,
        department_ids=deps,
        sign=raw.get("sign", ""),
        base=float(raw.get("base", 1)),
        signal_overlap=bool(raw.get("signal_overlap", False)),
        overlap_cancel=tuple(compile_pattern(p) for p in raw.get("overlap_cancel") or []),
    )


@lru_cache(maxsize=1)
def load_rules() -> Rules:
    cfg = load_yaml("relevance.yaml")
    departments = {d["id"]: d["name"] for d in load_yaml("departments.yaml")["departments"]}

    channels = tuple(_channel(c, set(departments)) for c in cfg.get("channels") or [])
    ids = [c.id for c in channels]
    if len(set(ids)) != len(ids):
        raise ValueError("relevance.yaml: повторяющиеся id каналов")

    ky = _entries(cfg, "ky_emergency")
    for e in ky:
        if e.channel and e.channel not in ids:
            raise ValueError(f"ky_emergency: канала {e.channel!r} нет в channels")

    return Rules(
        whitelist=_entries(cfg, "whitelist"),
        geo=_entries(cfg, "geo", with_level=True),
        blacklist=_entries(cfg, "blacklist"),
        ky_emergency=ky,
        foreign=tuple(compile_pattern(p) for p in cfg.get("foreign") or []),
        channels=channels,
        departments=departments,
    )


def match_channel(ch: Channel, doc: Doc) -> list[Trigger]:
    """Сработавшие триггеры канала: сами по себе (solo) или рядом с контекстом."""
    ctx_pos = [i for c in ch.context for i in find(doc, c)]
    hits = []
    for t in ch.triggers:
        pos = find(doc, t.pat)
        if not pos:
            continue
        if t.solo or any(p != c and abs(p - c) <= ch.window for p in pos for c in ctx_pos):
            hits.append(t)
    return hits