"""SQLite: схема и простые помощники. Один файл БД — ничего не надо поднимать отдельно."""
from __future__ import annotations

import sqlite3
from contextlib import contextmanager
from typing import Iterable, Iterator

from .config import settings
from .models import NEWS_COLUMNS, Indicator, NewsItem, ScoredEvent

SCHEMA = """
CREATE TABLE IF NOT EXISTS news (
    id                 TEXT PRIMARY KEY,
    url                TEXT,
    source             TEXT NOT NULL,
    source_type        TEXT NOT NULL,
    source_reliability REAL,
    found_by           TEXT,
    published_at       TEXT,
    fetched_at         TEXT,
    lang               TEXT,
    title              TEXT,
    text               TEXT,
    text_is_full       INTEGER DEFAULT 0,
    text_norm          TEXT,
    dup_group_id       TEXT,
    is_primary         INTEGER DEFAULT 1,
    gdelt_tone         REAL
);
CREATE INDEX IF NOT EXISTS idx_news_published ON news(published_at);
CREATE INDEX IF NOT EXISTS idx_news_source ON news(source);
CREATE INDEX IF NOT EXISTS idx_news_dup ON news(dup_group_id);

CREATE TABLE IF NOT EXISTS indicators (
    series TEXT NOT NULL,
    ts     TEXT NOT NULL,
    value  REAL,
    unit   TEXT,
    source TEXT,
    meta   TEXT,
    PRIMARY KEY (series, ts)
);

-- Заполняет оценка (Партнёр 2). Формат — ScoredEvent в app/models.py
CREATE TABLE IF NOT EXISTS scored_events (
    news_id              TEXT PRIMARY KEY REFERENCES news(id),
    relevance            INTEGER,
    relevance_confidence TEXT,
    channels             TEXT,
    tone                 TEXT,
    categories           TEXT,
    impact               INTEGER,
    departments          TEXT,
    reasons              TEXT,
    explanation_template TEXT,
    explanation_llm      TEXT,
    is_critical          INTEGER,
    overlaps_signal      INTEGER DEFAULT 0,
    scored_at            TEXT
);

-- События из показателей по порогам (config/signals.yaml); пересчитываются целиком
CREATE TABLE IF NOT EXISTS signals (
    id          TEXT PRIMARY KEY,
    ts          TEXT NOT NULL,
    series      TEXT,
    kind        TEXT,
    value       REAL,
    impact      INTEGER,
    category    TEXT,
    title       TEXT,
    explanation TEXT,
    departments TEXT,
    forecast    INTEGER DEFAULT 0,
    meta        TEXT
);
CREATE INDEX IF NOT EXISTS idx_signals_ts ON signals(ts);

CREATE TABLE IF NOT EXISTS collector_runs (
    id          INTEGER PRIMARY KEY AUTOINCREMENT,
    collector   TEXT,
    started_at  TEXT,
    finished_at TEXT,
    items_seen  INTEGER,
    items_new   INTEGER,
    error       TEXT
);
"""


def connect() -> sqlite3.Connection:
    settings.db_path.parent.mkdir(parents=True, exist_ok=True)
    conn = sqlite3.connect(settings.db_path, timeout=30, check_same_thread=False)
    conn.row_factory = sqlite3.Row
    return conn


@contextmanager
def get_conn() -> Iterator[sqlite3.Connection]:
    conn = connect()
    try:
        yield conn
        conn.commit()
    finally:
        conn.close()


# Колонки, добавленные после первой версии схемы: для уже созданных БД добавляем через ALTER TABLE
MIGRATIONS = [
    ("scored_events", "overlaps_signal", "INTEGER DEFAULT 0"),
]


def init_db() -> None:
    with get_conn() as conn:
        conn.executescript(SCHEMA)
        for table, column, decl in MIGRATIONS:
            cols = {r["name"] for r in conn.execute(f"PRAGMA table_info({table})")}
            if column not in cols:
                conn.execute(f"ALTER TABLE {table} ADD COLUMN {column} {decl}")


def news_exists(conn: sqlite3.Connection, news_id: str) -> bool:
    return conn.execute("SELECT 1 FROM news WHERE id = ?", (news_id,)).fetchone() is not None


def insert_news(conn: sqlite3.Connection, item: NewsItem) -> bool:
    row = item.to_row()
    cols = ", ".join(NEWS_COLUMNS)
    marks = ", ".join(f":{c}" for c in NEWS_COLUMNS)
    cur = conn.execute(f"INSERT OR IGNORE INTO news ({cols}) VALUES ({marks})", row)
    return cur.rowcount > 0


def upsert_indicators(conn: sqlite3.Connection, items: Iterable[Indicator]) -> int:
    n = 0
    for ind in items:
        conn.execute(
            """INSERT INTO indicators (series, ts, value, unit, source, meta)
               VALUES (:series, :ts, :value, :unit, :source, :meta)
               ON CONFLICT(series, ts) DO UPDATE SET
                 value = excluded.value, unit = excluded.unit,
                 source = excluded.source, meta = excluded.meta""",
            ind.to_row(),
        )
        n += 1
    return n


def upsert_scored(conn: sqlite3.Connection, ev: ScoredEvent) -> None:
    row = ev.to_row()
    cols = list(row.keys())
    conn.execute(
        f"INSERT OR REPLACE INTO scored_events ({', '.join(cols)}) "
        f"VALUES ({', '.join(':' + c for c in cols)})",
        row,
    )


def count(conn: sqlite3.Connection, table: str) -> int:
    return conn.execute(f"SELECT COUNT(*) FROM {table}").fetchone()[0]
