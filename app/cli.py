"""Команды обслуживания.

  python -m app.cli init                     создать таблицы
  python -m app.cli collect [--only 24.kg]   один проход сбора новостей
  python -m app.cli indicators [--days 7]    обновить показатели
  python -m app.cli backfill --days 30       догрузить архив новостей и показателей
  python -m app.cli export-seed              сохранить БД в снимок data/seed (для репозитория)
  python -m app.cli load-seed                загрузить снимок в БД
  python -m app.cli rescore                  пересчитать оценки всех новостей
  python -m app.cli stats                    статистика по БД
"""
from __future__ import annotations

import argparse
import logging
import sys

from . import db, pipeline, seed


def _only(v: str | None) -> set[str] | None:
    return {s.strip() for s in v.split(",") if s.strip()} if v else None


def main() -> None:
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8")  # кириллица в консоли Windows
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s: %(message)s")
    p = argparse.ArgumentParser(prog="app.cli")
    sub = p.add_subparsers(dest="cmd", required=True)
    sub.add_parser("init")
    c = sub.add_parser("collect")
    c.add_argument("--only", help="имена источников или типы через запятую: 24.kg,telegram,gnews")
    c.add_argument("--no-fulltext", action="store_true")
    i = sub.add_parser("indicators")
    i.add_argument("--days", type=int, default=7)
    i.add_argument("--only", help="nbkr,market,weather,quakes")
    b = sub.add_parser("backfill")
    b.add_argument("--days", type=int, default=30)
    b.add_argument("--only")
    b.add_argument("--no-fulltext", action="store_true")
    sub.add_parser("export-seed")
    sub.add_parser("load-seed")
    sub.add_parser("rescore")
    sub.add_parser("signals")
    sub.add_parser("relang")
    e = sub.add_parser("explain")
    e.add_argument("--limit", type=int, default=50)
    sub.add_parser("stats")
    a = p.parse_args()

    db.init_db()
    if a.cmd == "init":
        print("БД готова:", db.settings.db_path)
    elif a.cmd == "collect":
        print("новых новостей:", pipeline.collect_news(only=_only(a.only), fetch_full=False if a.no_fulltext else None))
    elif a.cmd == "indicators":
        print("точек показателей:", pipeline.collect_indicators(days=a.days, only=_only(a.only)))
    elif a.cmd == "backfill":
        n = pipeline.collect_news(backfill_days=a.days, only=_only(a.only),
                                  fetch_full=False if a.no_fulltext else None)
        m = pipeline.collect_indicators(days=a.days)
        print(f"архив: новостей {n}, точек показателей {m}")
    elif a.cmd == "export-seed":
        n, m = seed.export_seed()
        print(f"снимок сохранён: новостей {n}, точек показателей {m}")
    elif a.cmd == "load-seed":
        n, m = seed.load_seed()
        print(f"снимок загружен: новостей {n}, точек показателей {m}")
    elif a.cmd == "rescore":
        print("переоценено новостей:", pipeline.rescore_all())
    elif a.cmd == "signals":
        print("сигналов из показателей:", pipeline.rebuild_signals())
        with db.get_conn() as conn:
            for r in conn.execute("SELECT ts, impact, title FROM signals ORDER BY ts DESC LIMIT 25"):
                print(f"  {r['ts'][:10]}  {r['impact']:+d}  {r['title']}")
    elif a.cmd == "explain":
        from . import llm
        if not llm.enabled():
            print("ИИ выключен: задайте ANTHROPIC_API_KEY (в окружении или .env)")
        else:
            print("пересказано объяснений:", llm.explain_pending(limit=a.limit))
    elif a.cmd == "relang":
        _relang()
    elif a.cmd == "stats":
        _stats()


def _relang() -> None:
    """Пересчитать язык новостей текущим detect_lang (после его изменения)."""
    from .processing.clean import detect_lang

    changed = {}
    with db.get_conn() as conn:
        for r in conn.execute("SELECT id, title, text, lang FROM news").fetchall():
            new = detect_lang(f"{r['title'] or ''} {r['text'] or ''}")
            if new != r["lang"] and new != "other":
                conn.execute("UPDATE news SET lang = ? WHERE id = ?", (new, r["id"]))
                key = f"{r['lang']} -> {new}"
                changed[key] = changed.get(key, 0) + 1
    print("изменено:", changed or "ничего")


def _stats() -> None:
    with db.get_conn() as conn:
        print("новостей:", db.count(conn, "news"),
              "| главных:", conn.execute("SELECT COUNT(*) FROM news WHERE is_primary=1").fetchone()[0],
              "| оценено:", db.count(conn, "scored_events"),
              "| точек показателей:", db.count(conn, "indicators"))
        print("\nпо источникам:")
        for r in conn.execute(
            "SELECT source_type, source, COUNT(*) n, SUM(text_is_full) nfull, MIN(published_at) mn, MAX(published_at) mx "
            "FROM news GROUP BY source_type, source ORDER BY n DESC LIMIT 40"
        ):
            print(f"  {r['source_type']:<8} {r['source'][:40]:<40} {r['n']:>5}  полных {r['nfull'] or 0:>5}  "
                  f"{(r['mn'] or '')[:10]} … {(r['mx'] or '')[:10]}")
        print("\nпоказатели:")
        for r in conn.execute("SELECT series, COUNT(*) n, MIN(ts) mn, MAX(ts) mx FROM indicators GROUP BY series"):
            print(f"  {r['series']:<45} {r['n']:>4}  {r['mn'][:10]} … {r['mx'][:10]}")


if __name__ == "__main__":
    main()
