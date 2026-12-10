"""Разбор файлов с новостями для проверки (новости жюри): CSV, JSON, Excel.

Формат от организаторов не задан, поэтому разбор терпимый:
- CSV: разделитель «,», «;» или табуляция; кодировка UTF-8 (с BOM или без) или Windows-1251;
- JSON: список объектов, один объект или объект со списком в поле items / news / data;
- Excel (.xlsx): первая строка — заголовки, берётся первый лист;
- колонки по-русски или по-английски (см. ALIASES), лишние колонки игнорируются;
- дата: ISO (2026-12-10 или 2026-12-10T09:00), «10.12.2026», «10.12.2026 09:00» или ячейка-дата Excel;
- нет заголовка, но есть текст — заголовком станет первое предложение текста.
"""
from __future__ import annotations

import csv
import io
import json
import re
from datetime import date, datetime, timedelta, timezone

ALIASES = {
    "title": ["title", "заголовок", "headline", "название", "тема", "новость", "news"],
    "text": ["text", "текст", "body", "content", "содержание", "описание", "текст новости", "description"],
    "source": ["source", "источник", "сми", "издание", "media"],
    "published_at": ["published_at", "date", "дата", "datetime", "время", "дата публикации", "published", "pubdate"],
    "url": ["url", "link", "ссылка"],
}
_LOOKUP = {a: key for key, names in ALIASES.items() for a in names}
BISHKEK = timezone(timedelta(hours=6))


class UploadError(ValueError):
    pass


def _norm_key(k) -> str | None:
    return _LOOKUP.get(re.sub(r"\s+", " ", str(k or "")).strip().lower())


def _decode(raw: bytes) -> str:
    for enc in ("utf-8-sig", "cp1251"):
        try:
            return raw.decode(enc)
        except UnicodeDecodeError:
            continue
    raise UploadError("не удалось прочитать кодировку файла (нужна UTF-8 или Windows-1251)")


def parse_date(v) -> str | None:
    """Привести дату к ISO с часовым поясом Бишкека (если пояс не указан)."""
    if v is None or v == "":
        return None
    if isinstance(v, datetime):
        dt = v
    elif isinstance(v, date):
        dt = datetime(v.year, v.month, v.day, 12, 0)
    else:
        s = str(v).strip()
        dt = None
        for fmt in ("%d.%m.%Y %H:%M:%S", "%d.%m.%Y %H:%M", "%d.%m.%Y", "%d/%m/%Y %H:%M", "%d/%m/%Y"):
            try:
                dt = datetime.strptime(s, fmt)
                break
            except ValueError:
                pass
        if dt is None:
            try:
                dt = datetime.fromisoformat(s.replace("Z", "+00:00"))
            except ValueError:
                return None  # непонятная дата — будет «сейчас»
    if dt.tzinfo is None:
        dt = dt.replace(tzinfo=BISHKEK)
    return dt.isoformat(timespec="seconds")


def _rows_csv(text: str) -> list[dict]:
    sample = text[:4096]
    try:
        dialect = csv.Sniffer().sniff(sample, delimiters=",;\t")
    except csv.Error:
        dialect = csv.excel
    return list(csv.DictReader(io.StringIO(text), dialect=dialect))


def _rows_json(text: str) -> list[dict]:
    try:
        data = json.loads(text)
    except json.JSONDecodeError as e:
        raise UploadError(f"JSON с ошибкой: {e}")
    if isinstance(data, dict):
        for k in ("items", "news", "data", "новости"):
            if isinstance(data.get(k), list):
                return data[k]
        return [data]
    if isinstance(data, list):
        return data
    raise UploadError("в JSON нужен список новостей или объект")


def _rows_xlsx(raw: bytes) -> list[dict]:
    try:
        from openpyxl import load_workbook
    except ImportError:
        raise UploadError("для Excel нужна библиотека openpyxl")
    try:
        ws = load_workbook(io.BytesIO(raw), read_only=True, data_only=True).worksheets[0]
    except Exception as e:
        raise UploadError(f"не удалось открыть Excel: {e}")
    rows = list(ws.iter_rows(values_only=True))
    if not rows:
        return []
    head = [str(h or "").strip() for h in rows[0]]
    return [dict(zip(head, r)) for r in rows[1:] if any(c not in (None, "") for c in r)]


def parse(filename: str, raw: bytes) -> list[dict]:
    """Вернуть список новостей {title, text, source, published_at, url}."""
    name = (filename or "").lower()
    if name.endswith((".xlsx", ".xlsm")):
        rows = _rows_xlsx(raw)
    elif name.endswith(".xls"):
        raise UploadError("старый формат .xls не поддерживается — сохраните как .xlsx или CSV")
    else:
        text = _decode(raw)
        rows = _rows_json(text) if name.endswith(".json") or text.lstrip()[:1] in "[{" else _rows_csv(text)

    out = []
    for i, r in enumerate(rows, 1):
        if not isinstance(r, dict):
            raise UploadError(f"строка {i}: ожидался объект с полями новости")
        item = {}
        for k, v in r.items():
            key = _norm_key(k)
            if key and v not in (None, "") and key not in item:
                item[key] = v
        title, text = str(item.get("title") or "").strip(), str(item.get("text") or "").strip()
        if not title and text:
            title = re.split(r"(?<=[.!?])\s", text, maxsplit=1)[0][:250]
        if not title:
            continue  # пустая строка
        out.append({
            "title": title, "text": text,
            "source": str(item.get("source") or "загрузка").strip(),
            "published_at": parse_date(item.get("published_at")),
            "url": str(item.get("url") or "").strip(),
        })
    if not out:
        cols = ", ".join(ALIASES["title"][:2] + ALIASES["text"][:2])
        raise UploadError(f"в файле не найдено ни одной новости: нужна колонка заголовка или текста ({cols}…)")
    return out
