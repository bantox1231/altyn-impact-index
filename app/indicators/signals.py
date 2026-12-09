"""Сигналы: числовые показатели -> события по порогам из config/signals.yaml.

Сигнал = событие для ленты и индекса (влияние -5..+5, категория, подразделения, объяснение).
Пересчитываются целиком из таблицы indicators — детерминированно и быстро.
"""
from __future__ import annotations

import json
import math
import sqlite3
from dataclasses import asdict, dataclass, field
from datetime import date, timedelta

from ..config import load_yaml, points_config

CATEGORY_RU = {"econ": "экономический", "polit": "политический", "social": "социальный",
               "tech": "технологический", "nature": "природный"}


@dataclass
class Signal:
    id: str
    ts: str  # дата (или дата-время для землетрясений)
    series: str
    kind: str  # market | weather | quake
    value: float
    impact: int
    category: str
    title: str
    explanation: str
    departments: list[str] = field(default_factory=list)
    forecast: bool = False
    meta: dict = field(default_factory=dict)

    def to_row(self) -> dict:
        d = asdict(self)
        d["departments"] = json.dumps(self.departments, ensure_ascii=False)
        d["meta"] = json.dumps(self.meta, ensure_ascii=False)
        d["forecast"] = int(self.forecast)
        return d


def _series(conn: sqlite3.Connection, name: str) -> list[tuple[str, float, dict]]:
    rows = conn.execute("SELECT ts, value, meta FROM indicators WHERE series = ? ORDER BY ts", (name,)).fetchall()
    return [(r["ts"], r["value"], json.loads(r["meta"]) if r["meta"] else {}) for r in rows]


def _num(x: float) -> str:
    return f"{round(x, 1):g}".replace(".", ",").replace("-", "−")


def _fmt(x: float, digits: int = 1) -> str:
    return f"{x:+.{digits}f}".replace(".", ",").replace("-", "−")


def market_signals(conn: sqlite3.Connection, rules: list[dict]) -> list[Signal]:
    out = []
    for r in rules:
        pts = _series(conn, r["series"])
        by_day = {ts[:10]: v for ts, v, _ in pts}
        prev_band = 0
        for ts, v, _ in pts:
            d = date.fromisoformat(ts[:10])
            # ближайшее значение не позже, чем window_days назад (биржи не торгуют в выходные)
            base = None
            for k in range(r["window_days"], r["window_days"] + 5):
                base = by_day.get((d - timedelta(days=k)).isoformat())
                if base:
                    break
            if not base:
                continue
            pct = (v - base) / base * 100
            band = int(math.copysign(min(r["cap"], int(abs(pct) // r["step_pct"])), pct))
            if band != 0 and band != prev_band:
                impact = band * r["sign"]
                verb = "вырос" if pct > 0 else "снизился"
                out.append(Signal(
                    id=f"{r['series']}:{ts[:10]}", ts=ts[:10], series=r["series"], kind="market", value=v,
                    impact=impact, category=r["category"], departments=r["departments"],
                    title=f"{r['name']}: {_fmt(pct)}% за {r['window_days']} дней",
                    explanation=(f"{r['name']} {verb} на {_num(abs(pct))}% за {r['window_days']} дней "
                                 f"(каждые {_num(r['step_pct'])}% — один балл). Влияние {_num(impact) if impact < 0 else '+' + str(impact)}: "
                                 f"{'возможность' if impact > 0 else 'риск'} для компании."),
                    meta={"change_pct": round(pct, 2), "base": base},
                ))
            prev_band = band
    return out


def weather_signals(conn: sqlite3.Connection, rules: list[dict]) -> list[Signal]:
    names = {p["id"]: p["name"] for p in points_config().get("points", [])}
    out = []
    for r in rules:
        for point in r["points"]:
            series = f"weather.{point}.{r['var']}"
            for ts, v, meta in _series(conn, series):
                hit = None
                for lvl in r["levels"]:
                    if (r["direction"] == "above" and v >= lvl["at"]) or (r["direction"] == "below" and v <= lvl["at"]):
                        hit = lvl
                if not hit:
                    continue
                fc = bool(meta.get("forecast"))
                place = names.get(point, point)
                out.append(Signal(
                    id=f"{series}:{ts}", ts=ts, series=series, kind="weather", value=v, impact=hit["impact"],
                    category=r["category"], departments=r["departments"], forecast=fc,
                    title=f"{'Прогноз: ' if fc else ''}{r['name']} — {_num(v)} {r['unit']} ({place})",
                    explanation=(f"{'По прогнозу' if fc else 'Зафиксировано'}: {r['name'].lower()}, {_num(v)} {r['unit']} "
                                 f"в точке «{place}» (порог {hit['at']} {r['unit']}). Влияние {hit['impact']:+d}."),
                    meta={"point": point, "threshold": hit["at"]},
                ))
    return out


def quake_signals(conn: sqlite3.Connection, levels: list[dict], departments: list[str]) -> list[Signal]:
    out = []
    for ts, mag, meta in _series(conn, "quake"):
        dist = meta.get("distance_km", 1e9)
        hit = None
        for lvl in levels:
            if mag >= lvl["min_mag"] and dist <= lvl["max_km"]:
                hit = lvl if hit is None or lvl["impact"] < hit["impact"] else hit
        if not hit:
            continue
        out.append(Signal(
            id=f"quake:{meta.get('usgs_id', ts)}", ts=ts, series="quake", kind="quake", value=mag,
            impact=hit["impact"], category="nature", departments=departments,
            title=f"Землетрясение M{mag:.1f} в {dist:.0f} км от рудника",
            explanation=(f"USGS: магнитуда {mag:.1f}, {meta.get('place', '')}, {dist:.0f} км от рудника. "
                         f"Возможна проверка бортов карьера и хвостохранилища. Влияние {hit['impact']:+d}."),
            meta=meta,
        ))
    return out


def compute_all(conn: sqlite3.Connection) -> list[Signal]:
    cfg = load_yaml("signals.yaml")
    return (market_signals(conn, cfg.get("market", []))
            + weather_signals(conn, cfg.get("weather", []))
            + quake_signals(conn, cfg.get("quakes", []), cfg.get("quake_departments", [])))


def rebuild(conn: sqlite3.Connection) -> int:
    sigs = compute_all(conn)
    conn.execute("DELETE FROM signals")
    for s in sigs:
        row = s.to_row()
        conn.execute(f"INSERT OR REPLACE INTO signals ({', '.join(row)}) VALUES ({', '.join(':' + k for k in row)})", row)
    return len(sigs)
