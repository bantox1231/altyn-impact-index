"""FastAPI-приложение: API для экрана руководителя и для загрузки новостей жюри + фоновый сбор."""
from __future__ import annotations

import json
import logging
import threading
from contextlib import asynccontextmanager
from datetime import datetime, timedelta
from pathlib import Path

from apscheduler.schedulers.background import BackgroundScheduler
from fastapi import FastAPI, HTTPException, UploadFile
from fastapi.responses import FileResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel

from . import db, indexer, llm, pipeline, seed, upload
from .config import load_yaml, settings
from .models import NewsItem
from .utils import parse_iso, to_iso, utcnow

logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s: %(message)s")
log = logging.getLogger("app")
STATIC = Path(__file__).parent / "static"
scheduler = BackgroundScheduler(timezone="UTC")
_collect_lock = threading.Lock()
COLLECT_STATE: dict = {"running": False, "started_at": None, "finished_at": None, "new_news": None, "error": None}


def run_collect() -> None:
    """Один проход сбора (новости + показатели) с учётом состояния — для расписания и кнопки на экране."""
    if not _collect_lock.acquire(blocking=False):
        return  # сбор уже идёт
    COLLECT_STATE.update(running=True, started_at=to_iso(utcnow()), error=None)
    try:
        n = pipeline.collect_news()
        pipeline.collect_indicators(days=7)
        COLLECT_STATE["new_news"] = n
    except Exception as e:  # сбор не должен ронять приложение
        COLLECT_STATE["error"] = f"{type(e).__name__}: {e}"
        log.exception("collect failed")
    finally:
        COLLECT_STATE.update(running=False, finished_at=to_iso(utcnow()))
        _collect_lock.release()


@asynccontextmanager
async def lifespan(_: FastAPI):
    db.init_db()
    if settings.auto_seed:
        seed.auto_seed_if_empty()
    if settings.collect_enabled:
        first = datetime.now() + timedelta(seconds=15)
        scheduler.add_job(run_collect, "interval", minutes=settings.collect_interval_min,
                          next_run_time=first, id="collect", max_instances=1, coalesce=True)
    if llm.enabled():
        # ИИ-пересказ объяснений заметных событий; без ключа задача не ставится
        scheduler.add_job(llm.explain_pending, "interval", minutes=10, kwargs={"limit": 10},
                          next_run_time=datetime.now() + timedelta(seconds=30), id="llm", max_instances=1,
                          coalesce=True)
        log.info("LLM explanations enabled: %s (%s)", llm.provider(), llm.model_name())
    if scheduler.get_jobs():
        scheduler.start()
        log.info("background jobs: %s", [j.id for j in scheduler.get_jobs()])
    yield
    if scheduler.running:
        scheduler.shutdown(wait=False)


app = FastAPI(title="Индекс влияния внешней среды — Альянс Алтын", lifespan=lifespan)
app.mount("/static", StaticFiles(directory=STATIC), name="static")


def _rows(sql: str, params: tuple = ()) -> list[dict]:
    with db.get_conn() as conn:
        return [dict(r) for r in conn.execute(sql, params).fetchall()]


@app.get("/", include_in_schema=False)
def index():
    """Экран руководителя (без кэша, чтобы после обновления сразу видна новая версия)."""
    return FileResponse(STATIC / "index.html", headers={"Cache-Control": "no-cache"})


@app.get("/debug", include_in_schema=False)
def debug_page():
    """Служебная страница: сырые новости и показатели."""
    return FileResponse(STATIC / "debug.html")


@app.get("/api/departments")
def departments():
    """Справочник подразделений и категорий (config/departments.yaml)."""
    return load_yaml("departments.yaml")


@app.get("/api/health")
def health():
    return {"status": "ok", "time": to_iso(utcnow()), "collect_enabled": settings.collect_enabled,
            "llm_enabled": llm.enabled(), "llm_provider": llm.provider(), "llm_model": llm.model_name()}


@app.get("/api/stats")
def stats():
    with db.get_conn() as conn:
        return {
            "news": db.count(conn, "news"),
            "primary": conn.execute("SELECT COUNT(*) FROM news WHERE is_primary=1").fetchone()[0],
            "scored": db.count(conn, "scored_events"),
            "indicator_points": db.count(conn, "indicators"),
            "by_source_type": {r[0]: r[1] for r in conn.execute(
                "SELECT source_type, COUNT(*) FROM news GROUP BY source_type")},
            "last_runs": [dict(r) for r in conn.execute(
                "SELECT collector, finished_at, items_seen, items_new, error FROM collector_runs "
                "ORDER BY id DESC LIMIT 20")],
        }


LIST_COLS = ("id, url, source, source_type, found_by, published_at, lang, title, "
             "substr(text, 1, 400) AS text_preview, text_is_full, dup_group_id, is_primary")


@app.get("/api/news")
def list_news(limit: int = 50, offset: int = 0, source_type: str | None = None, source: str | None = None,
              since: str | None = None, primary_only: bool = True, q: str | None = None):
    where, params = [], []
    if primary_only:
        where.append("is_primary = 1")
    if source_type:
        where.append("source_type = ?"); params.append(source_type)
    if source:
        where.append("source = ?"); params.append(source)
    if since:
        where.append("published_at >= ?"); params.append(since)
    if q:
        where.append("(title LIKE ? OR text LIKE ?)"); params += [f"%{q}%", f"%{q}%"]
    sql = f"SELECT {LIST_COLS} FROM news"
    if where:
        sql += " WHERE " + " AND ".join(where)
    sql += " ORDER BY published_at DESC LIMIT ? OFFSET ?"
    return _rows(sql, tuple(params) + (min(limit, 500), offset))


@app.get("/api/news/{news_id}")
def get_news(news_id: str):
    rows = _rows("SELECT * FROM news WHERE id = ?", (news_id,))
    if not rows:
        raise HTTPException(404, "news not found")
    item = rows[0]
    item["duplicates"] = _rows("SELECT id, source, url FROM news WHERE dup_group_id = ? AND id != ?",
                               (item["dup_group_id"], news_id))
    scored = _rows("SELECT * FROM scored_events WHERE news_id = ?", (news_id,))
    item["score"] = _decode_scored(scored[0]) if scored else None
    return item


@app.post("/api/news/{news_id}/explain")
def explain_news(news_id: str):
    """Пересказ объяснения ИИ по кнопке. Без ключа — честное сообщение, где его задать."""
    return llm.explain_one(news_id)


def _decode_scored(r: dict) -> dict:
    for k in ("channels", "categories", "departments", "reasons"):
        if r.get(k):
            r[k] = json.loads(r[k])
    for k in ("is_critical", "overlaps_signal"):
        r[k] = bool(r.get(k))
    return r


class ManualNews(BaseModel):
    title: str
    text: str = ""
    source: str = "manual"
    published_at: str | None = None
    url: str = ""


def _ingest_manual(items: list[ManualNews]) -> list[dict]:
    raw = [
        NewsItem(url=m.url, source=m.source or "manual", source_type="manual", title=m.title, text=m.text,
                 published_at=to_iso(parse_iso(upload.parse_date(m.published_at))) if m.published_at else None,
                 found_by="manual", source_reliability=1.0,
                 text_is_full=bool(m.text))
        for m in items
    ]
    with db.get_conn() as conn:
        added = pipeline.process_items(conn, raw, fetch_full=False)
    out = []
    for it in raw:
        it.ensure_id()
        out.append(get_news(it.id) | {"is_new": it in added})
    return out


@app.post("/api/news")
def add_news(item: ManualNews):
    """Ручной ввод одной новости (например, новость от жюри). Проходит весь пайплайн и оценку."""
    return _ingest_manual([item])[0]


@app.post("/api/news/upload")
async def upload_news(file: UploadFile):
    """Загрузка новостей файлом: CSV (, ; или табуляция; UTF-8 или Windows-1251), JSON или Excel (.xlsx).
    Колонки по-русски или по-английски: заголовок/title, текст/text, источник/source, дата/date, ссылка/url.
    Подробности и образцы — в README и на экране в окне «Проверить новость»."""
    raw = await file.read()
    try:
        rows = upload.parse(file.filename or "", raw)
    except upload.UploadError as e:
        raise HTTPException(400, f"Не удалось разобрать файл: {e}")
    items = [ManualNews(**r) for r in rows]
    return {"count": len(items), "items": _ingest_manual(items)}


@app.get("/api/indicators/series")
def indicator_series():
    return _rows("SELECT series, unit, COUNT(*) AS points, MIN(ts) AS first, MAX(ts) AS last "
                 "FROM indicators GROUP BY series ORDER BY series")


@app.get("/api/indicators")
def indicators(series: str, since: str | None = None):
    sql, params = "SELECT ts, value, unit, source, meta FROM indicators WHERE series = ?", [series]
    if since:
        sql += " AND ts >= ?"; params.append(since)
    rows = _rows(sql + " ORDER BY ts", tuple(params))
    for r in rows:
        r["meta"] = json.loads(r["meta"]) if r["meta"] else None
    return rows


@app.get("/api/signals")
def list_signals(since: str | None = None, kind: str | None = None, min_abs_impact: int = 1,
                 include_forecast: bool = True):
    """События из показателей (золото, курс, Brent, погода, землетрясения) по порогам config/signals.yaml."""
    sql, params = "SELECT * FROM signals WHERE ABS(impact) >= ?", [min_abs_impact]
    if since:
        sql += " AND ts >= ?"; params.append(since)
    if kind:
        sql += " AND kind = ?"; params.append(kind)
    if not include_forecast:
        sql += " AND forecast = 0"
    rows = _rows(sql + " ORDER BY ts DESC, ABS(impact) DESC", tuple(params))
    for r in rows:
        r["departments"] = json.loads(r["departments"]) if r["departments"] else []
        r["meta"] = json.loads(r["meta"]) if r["meta"] else {}
        r["forecast"] = bool(r["forecast"])
    return rows


@app.get("/api/index")
def get_index(days: int = 30):
    """Текущий индекс, зона, подындексы по категориям, что подняло/опустило, история за N дней."""
    with db.get_conn() as conn:
        return indexer.index_report(conn, days=min(max(days, 7), 90))


@app.get("/api/feed")
def feed(days: int = 7, limit: int = 100, min_abs_impact: int = 1):
    """Лента событий за период: оценённые новости + сигналы из показателей, по силе влияния."""
    since = to_iso(utcnow() - timedelta(days=days))
    out = []
    news_rows = _rows(
        """SELECT s.*, n.title, n.url, n.source, n.source_type, n.published_at
           FROM scored_events s JOIN news n ON n.id = s.news_id
           WHERE n.is_primary = 1 AND ABS(s.impact) >= ? AND n.published_at >= ?
             AND (s.relevance > 0 OR n.source_type = 'manual')""", (min_abs_impact, since))
    for r in news_rows:
        r = _decode_scored(r)
        out.append({
            "id": r["news_id"], "kind": "news", "ts": r["published_at"], "title": r["title"],
            "impact": r["impact"], "tone": r["tone"], "categories": r.get("categories") or {},
            "departments": r.get("departments") or [], "explanation": r.get("explanation_llm") or r.get("explanation_template") or "",
            "source": r["source"], "source_type": r["source_type"], "url": r["url"],
            "relevance": r["relevance"], "confidence": r["relevance_confidence"],
            "overlaps_signal": r["overlaps_signal"], "forecast": False,
        })
    for r in list_signals(since=since[:10], min_abs_impact=min_abs_impact):
        out.append({
            "id": r["id"], "kind": "signal", "ts": r["ts"], "title": r["title"], "impact": r["impact"],
            "tone": "positive" if r["impact"] > 0 else "negative",
            "categories": {r["category"]: min(5, abs(r["impact"]) + 1)}, "departments": r["departments"],
            "explanation": r["explanation"], "source": r["kind"], "source_type": "indicator", "url": "",
            "relevance": 3, "confidence": "high", "overlaps_signal": False, "forecast": r["forecast"],
        })
    out.sort(key=lambda e: e["ts"] or "", reverse=True)
    out.sort(key=lambda e: abs(e["impact"]), reverse=True)  # сортировка стабильная: при равной силе свежие выше
    return out[:limit]


@app.post("/api/collect")
def trigger_collect():
    """Кнопка «Собрать новости»: запустить сбор сейчас (в фоне). Повторное нажатие во время сбора ничего не ломает."""
    if COLLECT_STATE["running"]:
        return collect_status()
    threading.Thread(target=run_collect, daemon=True).start()
    COLLECT_STATE["running"] = True
    return collect_status()


@app.get("/api/collect/status")
def collect_status():
    """Идёт ли сбор, когда закончился последний, сколько новых новостей и через сколько следующий плановый."""
    job = scheduler.get_job("collect") if scheduler.running else None
    return COLLECT_STATE | {
        "interval_min": settings.collect_interval_min if settings.collect_enabled else None,
        "next_run_at": to_iso(job.next_run_time) if job and job.next_run_time else None,
    }
