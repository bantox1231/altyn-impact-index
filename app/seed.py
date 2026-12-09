"""Снимок архива (seed): реальные собранные новости и показатели, лежат в репозитории.

При первом запуске с пустой БД снимок загружается автоматически — прототип сразу
показывает данные за прошлый период, даже без интернета.
"""
from __future__ import annotations

import gzip
import json
import logging
from pathlib import Path

from . import db
from .config import settings
from .models import NEWS_COLUMNS, Indicator, NewsItem

log = logging.getLogger(__name__)

NEWS_FILE = "news.jsonl.gz"
IND_FILE = "indicators.jsonl.gz"


def export_seed(seed_dir: Path | None = None) -> tuple[int, int]:
    seed_dir = seed_dir or settings.seed_dir
    seed_dir.mkdir(parents=True, exist_ok=True)
    with db.get_conn() as conn:
        # ручной ввод (проверочные новости) в снимок архива не кладём
        news = conn.execute(f"SELECT {', '.join(NEWS_COLUMNS)} FROM news WHERE source_type != 'manual' "
                            "ORDER BY published_at").fetchall()
        inds = conn.execute("SELECT series, ts, value, unit, source, meta FROM indicators ORDER BY series, ts").fetchall()
    with gzip.open(seed_dir / NEWS_FILE, "wt", encoding="utf-8") as f:
        for r in news:
            f.write(json.dumps(dict(r), ensure_ascii=False) + "\n")
    with gzip.open(seed_dir / IND_FILE, "wt", encoding="utf-8") as f:
        for r in inds:
            f.write(json.dumps(dict(r), ensure_ascii=False) + "\n")
    return len(news), len(inds)


def load_seed(seed_dir: Path | None = None) -> tuple[int, int]:
    from .pipeline import score_and_store  # локальный импорт: избегаем цикла

    seed_dir = seed_dir or settings.seed_dir
    n_news = n_ind = 0
    news_path, ind_path = seed_dir / NEWS_FILE, seed_dir / IND_FILE
    with db.get_conn() as conn:
        if news_path.exists():
            with gzip.open(news_path, "rt", encoding="utf-8") as f:
                for line in f:
                    item = NewsItem.from_row(json.loads(line))
                    if db.insert_news(conn, item):
                        n_news += 1
                        if item.is_primary:
                            score_and_store(conn, item)
        if ind_path.exists():
            with gzip.open(ind_path, "rt", encoding="utf-8") as f:
                inds = []
                for line in f:
                    d = json.loads(line)
                    d["meta"] = json.loads(d["meta"]) if d.get("meta") else {}
                    inds.append(Indicator(**d))
                n_ind = db.upsert_indicators(conn, inds)
    from .pipeline import rebuild_signals

    rebuild_signals()
    return n_news, n_ind


def auto_seed_if_empty() -> None:
    with db.get_conn() as conn:
        empty = db.count(conn, "news") == 0
    if empty and (settings.seed_dir / NEWS_FILE).exists():
        n, m = load_seed()
        log.info("auto-seed: loaded %d news, %d indicator points", n, m)
