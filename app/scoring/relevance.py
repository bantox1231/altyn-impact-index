"""Фильтр релевантности, слой A (правила). Слой B (близость) добавим позже."""
from __future__ import annotations

from functools import lru_cache

from ..config import load_yaml
from ..models import NewsItem
from .matcher import Doc, has
from .rules import GEO_RANK, load_rules, match_channel
from .types import GeoLevel, Reason, RelevanceResult

TEXT_LIMIT = 1500       # символов текста после заголовка
CHANNEL_CAP = 6.0       # потолок баллов одного канала
BLACKLIST_CAP = -6.0    # потолок штрафа чёрного списка
COMBO_BONUS = 2.0       # событие + место в регионе компании


@lru_cache(maxsize=1)
def _settings() -> dict:
    cfg = load_yaml("relevance.yaml")
    return {
        "thresholds": cfg["thresholds"],
        "levels": cfg["levels"],
        "implicit_kg_sources": [s.lower() for s in cfg.get("implicit_kg_sources") or []],
        "found_by": cfg.get("found_by") or [],
    }


def score_relevance(item: NewsItem) -> RelevanceResult:
    rules = load_rules()
    cfg = _settings()
    doc = Doc(f"{item.title or ''}. {(item.text or '')[:TEXT_LIMIT]}")
    reasons: list[Reason] = []
    score = 0.0
    geo_level = GeoLevel.NONE

    # 1. Прямое упоминание компании
    wl_hits = [e for e in rules.whitelist if has(doc, e.pat)]
    if wl_hits:
        pts = max(e.pts for e in wl_hits)
        score += pts
        geo_level = GeoLevel.COMPANY
        reasons.append(Reason("whitelist", "whitelist", [e.pat.raw for e in wl_hits], pts,
                              "прямое упоминание компании или месторождения"))

    # 2. География
    geo_hits = [e for e in rules.geo
                if has(doc, e.pat) and (not e.needs or any(has(doc, n) for n in e.needs))]
    if geo_hits:
        pts = max(e.pts for e in geo_hits)
        level = max((e.level for e in geo_hits), key=lambda l: GEO_RANK[l])
        score += pts
        if GEO_RANK[level] > GEO_RANK[geo_level]:
            geo_level = level
        reasons.append(Reason("geo", "geo", [e.pat.raw for e in geo_hits], pts,
                              f"география: {level.value}"))

    # 3. География по умолчанию: источник из КР, если нет ни КР-места, ни зарубежного
    implicit_pts = 0.0
    if geo_level == GeoLevel.NONE:
        foreign = [p.raw for p in rules.foreign if has(doc, p)]
        source = (item.source or "").lower()
        if foreign:
            reasons.append(Reason("geo.foreign", "geo", foreign, 0.0,
                                  "упомянуто зарубежное место, Кыргызстан не упомянут"))
        elif any(s in source for s in cfg["implicit_kg_sources"]):
            geo_level = GeoLevel.KG
            implicit_pts = 1.0
            reasons.append(Reason("geo.implicit_kg", "source", [item.source], 1.0,
                                  "источник из Кыргызстана: география КР по умолчанию"))

    # 4. Каналы влияния
    by_id = {c.id: c for c in rules.channels}
    chan: dict[str, float] = {}
    matched: dict[str, list[str]] = {}

    def add(ch, pts: float, raw: list[str]) -> None:
        if GEO_RANK[geo_level] < GEO_RANK[ch.min_geo]:
            reasons.append(Reason(
                f"channel.{ch.id}", "channel", raw, 0.0,
                f"канал «{ch.name}» не засчитан: нужна география не ниже "
                f"«{ch.min_geo.value}», найдена «{geo_level.value}»"))
            return
        chan[ch.id] = min(chan.get(ch.id, 0.0) + pts, CHANNEL_CAP)
        matched.setdefault(ch.id, []).extend(raw)

    for ch in rules.channels:
        hits = match_channel(ch, doc)
        if hits:
            add(ch, sum(t.pts for t in hits), [t.pat.raw for t in hits])

    if item.lang == "ky":
        for e in rules.ky_emergency:
            if e.channel and has(doc, e.pat):
                add(by_id[e.channel], e.pts, [e.pat.raw])

    ordered = sorted(chan.items(), key=lambda kv: -kv[1])
    for rank, (cid, s) in enumerate(ordered):
        contrib = s if rank == 0 else 0.5 * s     # главный канал полностью, остальные вполовину
        score += contrib
        reasons.append(Reason(f"channel.{cid}", "channel", matched[cid], contrib,
                              f"канал «{by_id[cid].name}»"))

    # 5. Сочетание «событие × место»
    if ordered and GEO_RANK[geo_level] >= GEO_RANK[GeoLevel.TALAS]:
        score += COMBO_BONUS
        reasons.append(Reason("combo.event_x_place", "combo", [ordered[0][0], geo_level.value],
                              COMBO_BONUS, "событие в регионе компании"))

    # 6. Чёрный список (не действует, если назвали компанию)
    if not wl_hits:
        bl_hits = [e for e in rules.blacklist if has(doc, e.pat)]
        if bl_hits:
            penalty = max(sum(e.pts for e in bl_hits), BLACKLIST_CAP)
            score += penalty
            reasons.append(Reason("blacklist", "blacklist", [e.pat.raw for e in bl_hits],
                                  penalty, "нерелевантная тема (спорт, шоу-бизнес и т. п.)"))

    # 7. Запрос, которым найдена новость: слабый признак
    found_by = (item.found_by or "").lower()
    text_score = score
    for rule in cfg["found_by"]:
        if rule["contains"] in found_by and (text_score > 0 or not rule.get("needs_other", True)):
            score += rule["pts"]
            reasons.append(Reason("found_by." + rule["contains"], "source", [item.found_by],
                                  float(rule["pts"]), "бонус за поисковый запрос"))
    score += implicit_pts

    # 8. Решение
    thr = cfg["thresholds"].get(item.source_type) or cfg["thresholds"]["general"]
    lv = cfg["levels"]
    if wl_hits:
        relevance = 3
    elif score < thr["low"]:
        relevance = 0
    elif score >= lv["r3"]:
        relevance = 3
    elif score >= lv["r2"]:
        relevance = 2
    else:
        relevance = 1
        if not wl_hits and not chan:
            relevance = min(relevance, 1)

    confidence = "high" if (relevance == 0 or wl_hits or score >= thr["high"]) else "low"

    reasons.append(Reason(
        "decision", "decision", [], 0.0,
        f"сумма баллов {score:.1f}; пороги для «{item.source_type}»: "
        f"{thr['low']} / {thr['high']}; relevance = {relevance}, уверенность {confidence}"))

    return RelevanceResult(
        news_id=item.ensure_id(),
        relevance=relevance,
        confidence=confidence,
        score=round(score, 2),
        channels=[cid for cid, _ in ordered],
        geo_level=geo_level if geo_level != GeoLevel.NONE else GeoLevel.WORLD,
        similar_departments=[],
        reasons=reasons,
    )