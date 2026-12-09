import sqlite3

from app import db
from app.indicators import signals
from app.models import Indicator


def _conn():
    c = sqlite3.connect(":memory:")
    c.row_factory = sqlite3.Row
    c.executescript(db.SCHEMA)
    return c


GOLD_RULE = {"series": "gold_usd_oz", "name": "Золото", "window_days": 7, "step_pct": 2.0, "cap": 4,
             "sign": 1, "category": "econ", "departments": ["Финансы и экономика"]}


def test_gold_rise_gives_positive_signal():
    c = _conn()
    db.upsert_indicators(c, [Indicator("gold_usd_oz", "2026-12-01", 2000.0),
                             Indicator("gold_usd_oz", "2026-12-08", 2100.0)])  # +5%
    sigs = signals.market_signals(c, [GOLD_RULE])
    assert len(sigs) == 1 and sigs[0].impact == 2


def test_brent_rise_is_a_risk():
    c = _conn()
    rule = dict(GOLD_RULE, series="brent_usd_bbl", name="Brent", step_pct=5.0, cap=3, sign=-1)
    db.upsert_indicators(c, [Indicator("brent_usd_bbl", "2026-12-01", 70.0),
                             Indicator("brent_usd_bbl", "2026-12-08", 77.0)])  # +10%
    sigs = signals.market_signals(c, [rule])
    assert sigs[0].impact == -2


def test_quake_near_mine():
    c = _conn()
    db.upsert_indicators(c, [Indicator("quake", "2026-12-05T03:00:00+00:00", 5.2,
                                       meta={"distance_km": 80, "usgs_id": "x1", "place": "Kyrgyzstan"}),
                             Indicator("quake", "2026-12-06T03:00:00+00:00", 4.5,
                                       meta={"distance_km": 250, "usgs_id": "x2", "place": "far"})])
    levels = [{"min_mag": 4.0, "max_km": 150, "impact": -2}, {"min_mag": 5.0, "max_km": 150, "impact": -4}]
    sigs = signals.quake_signals(c, levels, [])
    assert [s.impact for s in sigs] == [-4]
