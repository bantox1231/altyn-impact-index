"""Пайплайн сбора: источники -> очистка -> язык -> дубли -> полный текст -> лемматизация -> БД -> оценка."""
from __future__ import annotations

import logging
import sqlite3
from datetime import timedelta
from typing import Iterable

from . import db, llm, scoring
from .collectors import build_collectors
from .config import settings
from .indicators import FETCHERS, signals
from .models import NewsItem
from .processing import fulltext
from .processing.clean import detect_lang, strip_html
from .processing.dedup import Deduper
from .processing.normalize import normalize_text
from .utils import to_iso, utcnow

log = logging.getLogger(__name__)


def process_items(conn: sqlite3.Connection, raw: Iterable[NewsItem], fetch_full: bool | None = None,
                  deduper: Deduper | None = None) -> list[NewsItem]:
    """Обработать и сохранить новые новости. Возвращает список реально добавленных."""
    fetch_full = settings.fetch_fulltext if fetch_full is None else fetch_full
    deduper = deduper or Deduper(conn)
    now = to_iso(utcnow())
    batch: list[NewsItem] = []
    seen: set[str] = set()
    for it in raw:
        it.ensure_id()
        if it.id in seen or db.news_exists(conn, it.id):
            continue
        seen.add(it.id)
        it.title = strip_html(it.title)
        it.text = strip_html(it.text)
        if not it.title and not it.text:
            continue
        it.fetched_at = it.fetched_at or now
        it.published_at = it.published_at or now
        if it.source_type == "manual":
            # новость жюри всегда оценивается, даже если похожая уже есть в архиве
            it.dup_group_id, it.is_primary = it.id, True
        else:
            it.dup_group_id, it.is_primary = deduper.check(it.id, it.title or it.text[:200])
        batch.append(it)

    if fetch_full and batch:
        n = fulltext.enrich(batch)
        log.info("full text fetched for %d items", n)

    added: list[NewsItem] = []
    for it in batch:
        it.lang = it.lang or detect_lang(f"{it.title} {it.text}")
        if it.lang == "other":  # не русский/английский/кыргызский — не храним
            continue
        it.text_norm = normalize_text(f"{it.title}\n{it.text}")
        if db.insert_news(conn, it):
            added.append(it)
            if it.is_primary:
                score_and_store(conn, it)
    return added


def score_and_store(conn: sqlite3.Connection, item: NewsItem) -> None:
    try:
        ev = scoring.score(item)
    except Exception:  # ошибка оценки не должна ронять сбор
        log.exception("scoring failed for %s", item.id)
        return
    if ev is not None:
        ev.scored_at = ev.scored_at or to_iso(utcnow())
        # ИИ-пересказ: сохраняем прежний при переоценке; для новости, введённой вручную, — сразу
        ev.explanation_llm = ev.explanation_llm or llm.keep_llm_text(conn, ev.news_id, ev.explanation_template)
        if ev.explanation_llm is None and item.source_type == "manual" and ev.relevance > 0:
            ev.explanation_llm = llm.rephrase(item.title, item.text, ev.impact, ev.categories,
                                              ev.departments, ev.explanation_template)
        db.upsert_scored(conn, ev)


def collect_news(backfill_days: int | None = None, only: set[str] | None = None,
                 fetch_full: bool | None = None) -> int:
    since = utcnow() - timedelta(days=backfill_days) if backfill_days else None
    total = 0
    for c in build_collectors(only):
        started = to_iso(utcnow())
        seen, new, err = 0, 0, None
        try:
            raw = list(c.collect(since=since, backfill_days=backfill_days))
            seen = len(raw)
            with db.get_conn() as conn:
                new = len(process_items(conn, raw, fetch_full=fetch_full))
        except Exception as e:  # источник недоступен — идём дальше
            err = f"{type(e).__name__}: {e}"
            log.warning("collector %r failed: %s", c, err)
        with db.get_conn() as conn:
            conn.execute(
                "INSERT INTO collector_runs (collector, started_at, finished_at, items_seen, items_new, error) "
                "VALUES (?, ?, ?, ?, ?, ?)",
                (repr(c), started, to_iso(utcnow()), seen, new, err),
            )
        log.info("%r: seen=%d new=%d%s", c, seen, new, f" error={err}" if err else "")
        total += new
    return total


def collect_indicators(days: int = 7, only: set[str] | None = None) -> int:
    total = 0
    for name, fn in FETCHERS.items():
        if only and name not in only:
            continue
        try:
            items = list(fn(days))
            with db.get_conn() as conn:
                total += db.upsert_indicators(conn, items)
            log.info("indicators %s: %d points", name, len(items))
        except Exception as e:
            log.warning("indicators %s failed: %s: %s", name, type(e).__name__, e)
    rebuild_signals()
    return total


def rebuild_signals() -> int:
    """Пересчитать события из показателей по порогам config/signals.yaml."""
    try:
        with db.get_conn() as conn:
            n = signals.rebuild(conn)
        log.info("signals rebuilt: %d", n)
        return n
    except Exception:
        log.exception("signals rebuild failed")
        return 0


def rescore_all() -> int:
    """Пересчитать оценки для всех главных новостей (после изменения правил)."""
    n = 0
    with db.get_conn() as conn:
        rows = conn.execute("SELECT * FROM news WHERE is_primary = 1").fetchall()
        for r in rows:
            score_and_store(conn, NewsItem.from_row(dict(r)))
            n += 1
    return n
