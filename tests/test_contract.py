import sqlite3

from app import db
from app.models import ScoredEvent


def test_scored_event_roundtrip_with_overlap_flag():
    c = sqlite3.connect(":memory:")
    c.row_factory = sqlite3.Row
    c.executescript(db.SCHEMA)
    db.upsert_scored(c, ScoredEvent(news_id="n1", impact=-3, overlaps_signal=True))
    row = c.execute("SELECT impact, overlaps_signal FROM scored_events WHERE news_id='n1'").fetchone()
    assert row["impact"] == -3 and row["overlaps_signal"] == 1


def test_migration_adds_column_to_old_db(tmp_path, monkeypatch):
    path = tmp_path / "old.db"
    old = sqlite3.connect(path)
    old.execute("CREATE TABLE scored_events (news_id TEXT PRIMARY KEY, impact INTEGER)")
    old.commit()
    old.close()
    monkeypatch.setattr(db.settings, "db_dir", tmp_path)
    monkeypatch.setattr(db.settings, "db_name", "old.db")
    db.init_db()
    with db.get_conn() as conn:
        cols = {r["name"] for r in conn.execute("PRAGMA table_info(scored_events)")}
    assert "overlaps_signal" in cols
