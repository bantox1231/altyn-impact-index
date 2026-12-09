"""Индекс влияния внешней среды на компанию (Уровень 2): −5…+5, живёт во времени.

Индекс = alpha * Новостная_часть + (1 − alpha) * Показатели.

- Событие = оценённая новость (scored_events, relevance > 0, impact != 0) или сигнал из показателей (signals).
- Вес события w = затухание × надёжность источника × |влияние| × (overlap_factor, если новость повторяет сигнал).
  Затухание = 0.5 ** (возраст / период_полураспада); период зависит от категории или вида сигнала.
- Новостная часть = Σ_c W_c · I_c, где подындекс категории
  I_c = Σ w·(cat_c/5)·impact / (Σ w·(cat_c/5) + prior_mass).
- Показатели = Σ w·impact / (Σ w + prior_mass).
- Вклад каждого события считается так, что сумма вкладов = значение индекса (до обрезки),
  поэтому экран честно показывает, что подняло и что опустило индекс.
"""
from __future__ import annotations

import json
import sqlite3
from dataclasses import dataclass, field
from datetime import datetime, timedelta, timezone

from .config import load_yaml
from .utils import parse_iso, to_iso, utcnow

CATS = ("econ", "polit", "social", "tech", "nature")
CAT_LABELS = {"econ": "Экономический", "polit": "Политический", "social": "Социальный",
              "tech": "Технологический", "nature": "Природный"}


@dataclass
class Event:
    id: str
    kind: str  # news | signal
    ts: datetime
    title: str
    impact: int
    categories: dict[str, int]
    reliability: float = 1.0
    overlap: bool = False
    half_life: float = 7.0
    url: str = ""
    source: str = ""
    extra: dict = field(default_factory=dict)


def _cfg() -> dict:
    return load_yaml("index.yaml")


def _signal_ts(ts: str) -> datetime:
    dt = parse_iso(ts if "T" in ts else f"{ts}T12:00:00+06:00")  # дневной показатель — середина дня по Бишкеку
    return dt or utcnow()


def load_events(conn: sqlite3.Connection, cfg: dict | None = None) -> list[Event]:
    cfg = cfg or _cfg()
    hl, shl = cfg["half_life_days"], cfg["signal_half_life_days"]
    since = to_iso(utcnow() - timedelta(days=cfg["window_days"] + 31))
    events: list[Event] = []
    rows = conn.execute(
        """SELECT s.*, n.title, n.url, n.source, n.published_at, n.source_reliability
           FROM scored_events s JOIN news n ON n.id = s.news_id
           WHERE n.is_primary = 1 AND s.impact != 0 AND (s.relevance > 0 OR n.source_type = 'manual')
             AND n.published_at >= ?""", (since,)).fetchall()
    for r in rows:
        cats = json.loads(r["categories"]) if r["categories"] else {}
        cats = {c: int(cats.get(c, 0) or 0) for c in CATS}
        main = max(CATS, key=lambda c: cats[c]) if any(cats.values()) else "econ"
        events.append(Event(
            id=r["news_id"], kind="news", ts=parse_iso(r["published_at"]) or utcnow(), title=r["title"] or "",
            impact=int(r["impact"]), categories=cats, reliability=float(r["source_reliability"] or 0.7),
            overlap=bool(r["overlaps_signal"]), half_life=float(hl.get(main, 7)), url=r["url"] or "",
            source=r["source"] or "",
        ))
    for r in conn.execute("SELECT * FROM signals WHERE forecast = 0 AND impact != 0 AND ts >= ?", (since[:10],)):
        events.append(Event(
            id=r["id"], kind="signal", ts=_signal_ts(r["ts"]), title=r["title"], impact=int(r["impact"]),
            categories={c: (5 if c == r["category"] else 0) for c in CATS},
            half_life=float(shl.get(r["kind"], 7)), source=r["kind"],
        ))
    return events


def _zone(value: float, cfg: dict) -> dict:
    for z in cfg["zones"]:
        if value >= z["min"]:
            return {"key": z["key"], "label": z["label"]}
    return {"key": "critical", "label": cfg["zones"][-1]["label"]}


def compute(events: list[Event], at: datetime, cfg: dict | None = None, with_contrib: bool = False) -> dict:
    cfg = cfg or _cfg()
    alpha, k, ovf = cfg["alpha_news"], cfg["prior_mass"], cfg["overlap_factor"]
    W = cfg["category_weights"]
    window = cfg["window_days"]

    live: list[tuple[Event, float]] = []
    for e in events:
        age = (at - e.ts).total_seconds() / 86400
        if age < 0 or age > window:
            continue
        decay = 0.5 ** (age / e.half_life)
        w = decay * e.reliability * abs(e.impact) * (ovf if e.overlap else 1.0)
        if w > 1e-6:
            live.append((e, w))

    news = [(e, w) for e, w in live if e.kind == "news"]
    sigs = [(e, w) for e, w in live if e.kind == "signal"]

    den = {c: sum(w * e.categories[c] / 5 for e, w in news) + k for c in CATS}
    sub = {c: sum(w * e.categories[c] / 5 * e.impact for e, w in news) / den[c] for c in CATS}
    news_part = sum(W[c] * sub[c] for c in CATS)
    sig_den = sum(w for _, w in sigs) + k
    sig_part = sum(w * e.impact for e, w in sigs) / sig_den
    raw = alpha * news_part + (1 - alpha) * sig_part
    value = max(-5.0, min(5.0, raw))

    out = {
        "at": to_iso(at), "value": round(value, 2), "zone": _zone(value, cfg),
        "news_part": round(news_part, 2), "signals_part": round(sig_part, 2),
        "categories": {c: round(sub[c], 2) for c in CATS},
        "events_live": {"news": len(news), "signals": len(sigs)},
    }
    if with_contrib:
        contrib = []
        for e, w in news:
            v = alpha * sum(W[c] * w * e.categories[c] / 5 * e.impact / den[c] for c in CATS)
            contrib.append((e, v))
        for e, w in sigs:
            contrib.append((e, (1 - alpha) * w * e.impact / sig_den))
        items = [{
            "id": e.id, "kind": e.kind, "title": e.title, "impact": e.impact, "ts": to_iso(e.ts),
            "contribution": round(v, 3), "url": e.url, "source": e.source,
            "category": max(CATS, key=lambda c: e.categories[c]),
        } for e, v in contrib if abs(v) >= 0.005]
        out["raised"] = sorted([i for i in items if i["contribution"] > 0], key=lambda i: -i["contribution"])[:6]
        out["lowered"] = sorted([i for i in items if i["contribution"] < 0], key=lambda i: i["contribution"])[:6]
    return out


def index_report(conn: sqlite3.Connection, days: int = 30) -> dict:
    cfg = _cfg()
    events = load_events(conn, cfg)
    now = utcnow()
    current = compute(events, now, cfg, with_contrib=True)
    history = []
    for i in range(days, 0, -1):
        day_end = datetime.combine((now - timedelta(days=i)).date(), datetime.max.time(), tzinfo=timezone.utc)
        h = compute(events, day_end, cfg)
        history.append({"date": day_end.date().isoformat(), "value": h["value"], "categories": h["categories"]})
    history.append({"date": now.date().isoformat(), "value": current["value"], "categories": current["categories"]})
    week_ago = next((h["value"] for h in history if h["date"] == (now - timedelta(days=7)).date().isoformat()), None)
    current["change_7d"] = round(current["value"] - week_ago, 2) if week_ago is not None else None
    current["category_labels"] = CAT_LABELS
    current["category_weights"] = cfg["category_weights"]
    return {"current": current, "history": history, "params": {
        "alpha_news": cfg["alpha_news"], "window_days": cfg["window_days"],
        "critical_abs_impact": cfg["critical_abs_impact"], "attention_abs_impact": cfg["attention_abs_impact"],
    }}
