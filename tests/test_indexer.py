from datetime import timedelta

from app import indexer
from app.indexer import CATS, Event
from app.utils import utcnow

CFG = {
    "window_days": 30, "alpha_news": 0.7, "prior_mass": 1.0, "overlap_factor": 0.3,
    "category_weights": {"nature": 0.25, "polit": 0.25, "econ": 0.2, "tech": 0.15, "social": 0.15},
    "zones": [{"key": "good", "min": 1.0, "label": "Благоприятно"}, {"key": "calm", "min": -1.0, "label": "Спокойно"},
              {"key": "watch", "min": -3.0, "label": "Внимание"}, {"key": "critical", "min": -99, "label": "Критично"}],
}


NOW = utcnow()  # одно «сейчас» на все тесты: иначе событие может оказаться «в будущем» на микросекунды


def _news(i, impact, cat, days_ago=0, overlap=False):
    cats = {c: 0 for c in CATS}
    cats[cat] = 4
    return Event(id=f"n{i}", kind="news", ts=NOW - timedelta(days=days_ago), title=f"n{i}", impact=impact,
                 categories=cats, reliability=1.0, overlap=overlap, half_life=3)


def test_contributions_sum_to_index():
    now = NOW
    events = [_news(1, -4, "nature"), _news(2, 2, "econ", 1), _news(3, -1, "polit", 2),
              Event(id="s1", kind="signal", ts=now - timedelta(days=1), title="s", impact=-3,
                    categories={c: (5 if c == "tech" else 0) for c in CATS}, half_life=2.5)]
    r = indexer.compute(events, now, CFG, with_contrib=True)
    total = sum(i["contribution"] for i in r["raised"] + r["lowered"])
    assert abs(total - r["value"]) < 0.02
    assert r["value"] < 0


def test_old_events_fade_and_overlap_counts_less():
    now = NOW
    fresh = indexer.compute([_news(1, -4, "nature")], now, CFG)["value"]
    old = indexer.compute([_news(1, -4, "nature", days_ago=12)], now, CFG)["value"]
    dup = indexer.compute([_news(1, -4, "nature", overlap=True)], now, CFG)["value"]
    assert fresh < dup < 0 and fresh < old <= 0


def test_zone_labels():
    assert indexer.compute([], utcnow(), CFG)["zone"]["key"] == "calm"
