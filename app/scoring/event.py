"""Оценка события (Уровень 1): тон, 5 категорий 0–5, влияние −5…+5, подразделения, объяснение.

Работает поверх фильтра релевантности (relevance.py): берёт сработавшие каналы и уровень географии.
Все правила и слова — в config/scoring.yaml, профили каналов — в config/relevance.yaml.

Сила канала = база × география × стадия × фон (relevance = 1) + интенсивность.
Влияние = Σ знак × сила (главный канал полностью, остальные вполовину), обрезка −5…+5.
"""
from __future__ import annotations

import re
from dataclasses import dataclass, field
from functools import lru_cache

from ..config import load_yaml
from ..models import NewsItem, ScoredEvent
from .matcher import Doc, compile_pattern, has
from .rules import CATEGORY_KEYS, load_rules
from .types import GeoLevel, RelevanceResult

GEO_RU = {
    GeoLevel.COMPANY: "прямо про компанию", GeoLevel.MINE: "район рудника и маршрут к нему",
    GeoLevel.TALAS: "Таласская область", GeoLevel.KG: "Кыргызстан", GeoLevel.EAEU_CA: "ЕАЭС и Центральная Азия",
    GeoLevel.WORLD: "мир", GeoLevel.NONE: "мир",
}


@dataclass(frozen=True)
class ScoringConfig:
    up: tuple
    down: tuple
    negative: tuple
    positive: tuple
    planned: tuple
    factual: tuple
    strong: tuple
    mild: tuple
    stage_factor: float
    geo_factor: dict
    relevance_factor: dict
    secondary: float
    secondary_cap: float
    channels: dict
    meaning: dict
    company: dict
    foreign_factor: float


def _pats(words) -> tuple:
    return tuple(compile_pattern(w) for w in words or [])


@lru_cache(maxsize=1)
def load_scoring() -> ScoringConfig:
    c = load_yaml("scoring.yaml")
    chans = {}
    for cid, spec in (c.get("channels") or {}).items():
        spec = dict(spec)
        spec["rate_words"] = _pats(spec.get("rate_words"))
        spec["level_words"] = _pats(spec.get("level_words"))
        spec["negative_extra"] = _pats(spec.get("negative_extra"))
        spec["positive_extra"] = _pats(spec.get("positive_extra"))
        spec["soft_negative"] = {w.replace("*", "") for w in spec.get("soft_negative") or []}
        spec["soft_triggers"] = set(spec.get("soft_triggers") or [])
        spec["mitigation_words"] = _pats(spec.get("mitigation_words"))
        spec["damage_words"] = _pats(spec.get("damage_words"))
        chans[cid] = spec
    company = dict(c.get("company_mention") or {})
    if company:
        company["spec"] = dict(company.get("spec") or {"type": "event", "default": 0})
        company["spec"]["rate_words"] = ()
        company["spec"]["level_words"] = ()
    return ScoringConfig(
        up=_pats(c["direction"]["up"]), down=_pats(c["direction"]["down"]),
        negative=_pats(c["events"]["negative"]), positive=_pats(c["events"]["positive"]),
        planned=_pats(c.get("stage_planned")), factual=_pats(c.get("stage_factual")), strong=_pats(c.get("intensity_strong")),
        mild=_pats(c.get("intensity_mild")), stage_factor=float(c.get("stage_factor", 0.6)),
        geo_factor={k: float(v) for k, v in (c.get("geo_factor") or {}).items()},
        relevance_factor={int(k): float(v) for k, v in (c.get("relevance_factor") or {}).items()},
        secondary=float(c.get("secondary_channel_factor", 0.5)),
        secondary_cap=float(c.get("secondary_cap", 0.5)),
        channels=chans, meaning=c.get("meaning") or {}, company=company,
        foreign_factor=float(c.get("foreign_factor", 1.0)),
    )


def _found(doc: Doc, pats: tuple) -> list[str]:
    return [p.raw.replace("*", "") for p in pats if has(doc, p)]


class _VirtualChannel:
    """Канал «Упоминание компании» из scoring.yaml в том же виде, что каналы relevance.yaml."""

    def __init__(self, cm: dict, rules):
        self.id, self.name, self.base = "company_mention", cm["name"], float(cm["base"])
        self.categories = {k: int((cm.get("categories") or {}).get(k, 0)) for k in CATEGORY_KEYS}
        self.department_ids = tuple(cm.get("departments") or [])
        self.signal_overlap, self.overlap_cancel = False, ()


@dataclass
class ChannelVerdict:
    id: str
    name: str
    sign: int
    strength: float
    why_sign: str
    words: list[str] = field(default_factory=list)


_MAG = re.compile(r"(?:магнитуд\w*|маг\.?|magnitude|M)\s*(\d+(?:[.,]\d+)?)", re.IGNORECASE)


def _magnitude(text: str) -> float | None:
    m = _MAG.search(text or "")
    if not m:
        return None
    try:
        v = float(m.group(1).replace(",", "."))
    except ValueError:
        return None
    return v if 1.0 <= v <= 9.9 else None


def _sign(doc: Doc, cid: str, spec: dict, cfg: ScoringConfig) -> tuple[int, str]:
    kind = spec.get("type", "event")
    if kind == "fixed":
        return int(spec.get("sign", -1)), "характер события"
    if kind == "level":
        up, down = _found(doc, cfg.up), _found(doc, cfg.down)
        if spec.get("rate_words") and any(has(doc, p) for p in spec["rate_words"]):
            rate_up = int(spec.get("rate_up", -1))
            if up and not down:
                return rate_up, f"ставка растёт: «{up[0]}»"
            if down and not up:
                return -rate_up, f"ставка снижается: «{down[0]}»"
        if up and not down:
            return int(spec.get("up", 0)), f"«{up[0]}»"
        if down and not up:
            return int(spec.get("down", 0)), f"«{down[0]}»"
        return int(spec.get("default", 0)), "направление не указано"
    if spec.get("level_words") and any(has(doc, p) for p in spec["level_words"]):
        up, down = _found(doc, cfg.up), _found(doc, cfg.down)
        if up and not down:
            return int(spec.get("up", -1)), f"level:«{up[0]}»"
        if down and not up:
            return int(spec.get("down", 1)), f"level:«{down[0]}»"
    neg = _found(doc, cfg.negative + spec.get("negative_extra", ()))
    pos = _found(doc, cfg.positive + spec.get("positive_extra", ()))
    if not spec.get("positive_counts", True):
        pos = []
    # «сняли ограничение»: слово «ограничение» внутри позитивной фразы не считается негативом
    phrases = [p for p in pos if " " in p]
    neg = [n for n in neg if not any(n in ph for ph in phrases)]
    if neg and (len(neg) > len(pos) or (len(neg) == len(pos) and not phrases)):
        soft = bool(spec.get("soft_negative")) and all(n in spec["soft_negative"] for n in neg)
        return -1, ("soft:" if soft else "") + f"«{neg[0]}»"
    if pos:
        return 1, f"«{pos[0]}»"
    return int(spec.get("default", 0)), "по умолчанию для канала"


def evaluate(item: NewsItem, rel: RelevanceResult, doc: Doc | None = None) -> ScoredEvent:
    """Заполнить ScoredEvent по результату фильтра."""
    ev = ScoredEvent(
        news_id=rel.news_id, relevance=rel.relevance, relevance_confidence=rel.confidence,
        channels=list(rel.channels), reasons=[r.to_dict() for r in rel.reasons],
    )
    company_only = (rel.relevance > 0 and not rel.channels and rel.geo_level == GeoLevel.COMPANY)
    if rel.relevance == 0 or (not rel.channels and not company_only):
        ev.explanation_template = _explain_zero(rel)
        return ev

    rules, cfg = load_rules(), load_scoring()
    by_id = {c.id: c for c in rules.channels}
    doc = doc or Doc(f"{item.title or ''}. {(item.text or '')[:1500]}")
    matched = {r.rule_id.split(".", 1)[1]: r.matched for r in rel.reasons
               if r.kind == "channel" and r.points > 0 and r.rule_id.startswith("channel.")}

    planned = [] if _found(doc, cfg.factual) else _found(doc, cfg.planned)
    strong, mild = _found(doc, cfg.strong), _found(doc, cfg.mild)
    stage = cfg.stage_factor if planned else 1.0
    intensity = (1 if strong else 0) - (1 if mild else 0)
    geo_key = rel.geo_level.value if isinstance(rel.geo_level, GeoLevel) else str(rel.geo_level)
    background = cfg.relevance_factor.get(rel.relevance, 1.0)
    # Событие за рубежом: упомянута другая страна, а Талас/район рудника/компания — нет
    abroad = [p.raw.replace("*", "") for p in rules.foreign if has(doc, p)]         if geo_key not in ("company", "mine", "talas") else []

    verdicts: list[ChannelVerdict] = []
    for cid in rel.channels[:3]:
        ch, spec = by_id.get(cid), cfg.channels.get(cid)
        if ch is None or spec is None:
            continue
        sign, why = _sign(doc, cid, spec, cfg)
        geo = 1.0 if spec.get("geo_neutral") else (spec.get("geo_override") or {}).get(geo_key, cfg.geo_factor.get(geo_key, 1.0))
        strength = max(0.0, ch.base * geo * stage * background + intensity) if sign else 0.0
        if sign > 0:
            strength *= float(spec.get("positive_factor", 1.0))
        if why.startswith("soft:"):  # только погода, без закрытия/аварии
            strength *= float(spec.get("soft_factor", 1.0))
            why = why[5:] + ", без закрытия"
        words = matched.get(cid, [])
        if spec.get("soft_triggers") and words and all(w in spec["soft_triggers"] for w in words):
            strength *= float(spec.get("soft_factor", 1.0))
        if spec.get("mitigation_words") and _found(doc, spec["mitigation_words"])                 and not _found(doc, spec.get("damage_words", ())):
            strength *= float(spec.get("mitigation_factor", 1.0))
            why = "профилактика, без ущерба"
        if spec.get("magnitude"):
            mag = _magnitude(f"{item.title} {item.text}")
            if mag is not None:
                for lvl in spec["magnitude"]:
                    if mag < float(lvl["below"]):
                        strength *= float(lvl["factor"])
                        why = f"магнитуда {mag:g}"
                        break
        if why == "по умолчанию для канала" and spec.get("default_factor"):
            strength *= float(spec["default_factor"])
        if abroad and not spec.get("geo_neutral"):
            strength *= cfg.foreign_factor
            why += f", событие за рубежом ({abroad[0]})"
        if spec.get("max_strength"):
            strength = min(strength, float(spec["max_strength"]) + max(0, intensity))
        verdicts.append(ChannelVerdict(cid, ch.name, sign, strength, why, words))

    # Новость прямо про компанию: если каналов нет или они не дали знака — оцениваем как упоминание компании
    if cfg.company and geo_key == "company" and (not verdicts or verdicts[0].sign == 0):
        cm = cfg.company
        sign, why = _sign(doc, "company_mention", cm["spec"], cfg)
        strength = max(0.0, cm["base"] * cfg.geo_factor.get("company", 1.5) * stage + intensity) if sign else 0.0
        if why == "по умолчанию для канала":
            strength *= float(cm["spec"].get("default_factor", 1.0))
            why = "компания в новостях без негатива"
        wl = next((r.matched for r in rel.reasons if r.kind == "whitelist"), [])
        verdicts.insert(0, ChannelVerdict("company_mention", cm["name"], sign, strength, why, list(wl)))
        by_id["company_mention"] = _VirtualChannel(cm, rules)

    if not verdicts:
        ev.explanation_template = _explain_zero(rel)
        return ev

    # Влияние
    raw = 0.0
    for i, v in enumerate(verdicts):
        raw += v.sign * v.strength * (1.0 if i == 0 else cfg.secondary)
    cap = verdicts[0].strength + cfg.secondary_cap  # другие каналы не раздувают оценку сверх главного
    raw = max(-cap, min(cap, raw)) if verdicts[0].sign else raw
    impact = int(max(-5, min(5, round(raw))))
    if impact == 0 and raw != 0:  # слабое, но определённое влияние не теряем
        impact = 1 if raw > 0 else -1

    # Категории: профиль канала, масштабированный силой; при нескольких каналах — максимум
    cats = {k: 0 for k in CATEGORY_KEYS}
    for v in verdicts:
        ch = by_id[v.id]
        scale = max(v.strength, ch.base * background) / ch.base if ch.base else 1.0
        for k, base_val in ch.categories.items():
            if base_val:
                cats[k] = max(cats[k], int(max(1, min(5, round(base_val * min(scale, 1.25))))))

    # Подразделения: из каналов, по порядку, без повторов
    deps: list[str] = []
    for v in verdicts:
        for d in by_id[v.id].department_ids:
            name = rules.departments.get(d)
            if name and name not in deps:
                deps.append(name)

    # Повтор сигнала из показателей (против двойного счёта в индексе)
    main = by_id[verdicts[0].id]
    overlaps = bool(main.signal_overlap) and not any(has(doc, p) for p in main.overlap_cancel)

    ev.impact = impact
    ev.tone = "positive" if impact > 0 else "negative" if impact < 0 else "neutral"
    ev.categories = cats
    ev.departments = deps[:5]
    ev.is_critical = abs(impact) >= 4
    ev.overlaps_signal = overlaps
    ev.explanation_template = _explain(verdicts, impact, geo_key, planned, strong, deps, cfg, overlaps)
    ev.reasons.append({
        "rule_id": "event", "kind": "event", "matched": [v.id for v in verdicts], "points": float(impact),
        "note": "; ".join(f"{v.name}: знак {v.sign:+d} ({v.why_sign}), сила {v.strength:.1f}" for v in verdicts)
                + f"; география ×{cfg.geo_factor.get(geo_key, 1.0)}, стадия ×{stage}, фон ×{background}",
    })
    return ev


def _meaning(cfg: ScoringConfig, cid: str, sign: int, why: str = "") -> str:
    m = cfg.meaning.get(cid) or {}
    key = "pos" if sign > 0 else "neg" if sign < 0 else "neu"
    if why.startswith("level:") and m.get(f"level_{key}"):
        return m[f"level_{key}"]
    return m.get(key) or (m.get("neg") if sign < 0 else m.get("pos") if sign > 0 else "") or ""


def _explain(verdicts, impact, geo_key, planned, strong, deps, cfg, overlaps) -> str:
    main = verdicts[0]
    words = ", ".join(f"«{w.replace('*', '')}»" for w in dict.fromkeys(main.words)) or "ключевые слова канала"
    parts = [f"Канал «{main.name}»: найдено {words}."]
    meaning = _meaning(cfg, main.id, main.sign, main.why_sign)
    why = main.why_sign.replace("level:", "")
    if main.sign and meaning:
        parts.append(f"{meaning[0].upper()}{meaning[1:]} ({why}).")
    elif not main.sign:
        parts.append("Направление влияния из текста не определено.")
    if len(verdicts) > 1:
        parts.append("Также затронуто: " + ", ".join(f"«{v.name}»" for v in verdicts[1:]) + ".")
    geo = GEO_RU.get(GeoLevel(geo_key) if geo_key in GeoLevel._value2member_map_ else GeoLevel.WORLD, geo_key)
    parts.append(f"География: {geo}.")
    if planned:
        parts.append("Пока это план или обсуждение, поэтому влияние ослаблено.")
    if strong:
        parts.append(f"Усиливает оценку: «{strong[0]}».")
    if overlaps:
        parts.append("Повторяет данные показателей, в индексе учитывается с пониженным весом.")
    parts.append(f"Влияние {impact:+d}." if impact else "Влияние 0.")
    if deps:
        parts.append("Затрагивает: " + ", ".join(deps[:4]) + ".")
    return " ".join(parts)


def _explain_zero(rel: RelevanceResult) -> str:
    notes = {r.kind: r for r in rel.reasons}
    if "blacklist" in notes:
        return "Не касается компании: посторонняя тема (" + ", ".join(m.rstrip("*") for m in notes["blacklist"].matched[:3]) + ")."
    if any(r.rule_id == "geo.foreign" for r in rel.reasons):
        return "Не касается компании: событие за рубежом, связи с Кыргызстаном и отраслью нет."
    if rel.relevance > 0:
        return "Касается региона или отрасли, но прямого канала влияния на компанию не найдено. Влияние 0."
    return "Не касается компании: ни один фактор влияния не затронут."
