"""Загрузка новостей жюри: разные форматы, кодировки, разделители и названия колонок."""
import io
from datetime import datetime
from pathlib import Path

import pytest

from app import upload

SAMPLES = Path(__file__).resolve().parent.parent / "app" / "static" / "samples"


def test_sample_files_parse():
    csv_items = upload.parse("news_sample.csv", (SAMPLES / "news_sample.csv").read_bytes())
    json_items = upload.parse("news_sample.json", (SAMPLES / "news_sample.json").read_bytes())
    assert len(csv_items) == 3 and len(json_items) == 2
    assert csv_items[0]["title"].startswith("Перевал Тоо-Ашуу") and csv_items[0]["published_at"].startswith("2026-12-10T09:00")
    assert csv_items[2]["published_at"].startswith("2026-12-10")  # формат 10.12.2026


def test_russian_columns_semicolon_cp1251():
    raw = "Заголовок;Текст;Источник;Дата\nНа Тоо-Ашуу сошла лавина;Трасса закрыта;МЧС;10.12.2026 08:15\n".encode("cp1251")
    items = upload.parse("жюри.csv", raw)
    assert items == [{"title": "На Тоо-Ашуу сошла лавина", "text": "Трасса закрыта", "source": "МЧС",
                      "published_at": "2026-12-10T08:15:00+06:00", "url": ""}]


def test_text_only_gets_title_from_first_sentence():
    items = upload.parse("a.json", '[{"текст": "Перевал закрыт. Подробности позже."}]'.encode())
    assert items[0]["title"] == "Перевал закрыт."


def test_json_object_with_items_list():
    items = upload.parse("a.json", '{"news": [{"title": "A"}, {"title": "B"}]}'.encode())
    assert [i["title"] for i in items] == ["A", "B"]


def test_xlsx():
    from openpyxl import Workbook
    wb = Workbook()
    ws = wb.active
    ws.append(["Заголовок", "Текст", "Дата"])
    ws.append(["Нацбанк повысил ставку", "До 10%", datetime(2026, 12, 10, 9, 0)])
    buf = io.BytesIO()
    wb.save(buf)
    items = upload.parse("news.xlsx", buf.getvalue())
    assert items[0]["title"] == "Нацбанк повысил ставку" and items[0]["published_at"].startswith("2026-12-10T09:00")


def test_no_news_columns_is_clear_error():
    with pytest.raises(upload.UploadError):
        upload.parse("a.csv", b"foo,bar\n1,2\n")
