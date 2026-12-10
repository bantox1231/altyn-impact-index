"""Предразметка тестового набора через Gemini (инструмент разработки, в систему не входит).

Читает data/testset/to_label.csv (200 новостей из архива), просит модель поставить по шкале кейса
релевантность 0–3 и влияние −5…+5 и пишет data/testset/llm_labels.csv. Люди затем выборочно
проверяют разметку; метрики считает scripts/eval_vs_labels.py.

Запуск: python -m scripts.llm_label   (нужен GEMINI_API_KEY в .env)
"""
from __future__ import annotations

import csv
import json
import os
import sys
import time
from pathlib import Path

from app import net
from app.config import ROOT  # noqa: F401  — загружает .env

SRC = Path("data/testset/to_label.csv")
OUT = Path("data/testset/llm_labels.csv")
MODEL = os.getenv("LABEL_MODEL", "gemini-flash-latest")
URL = f"https://generativelanguage.googleapis.com/v1beta/models/{MODEL}:generateContent"
BATCH = 10

INSTRUCTIONS = """Ты эксперт-аналитик золотодобывающей компании «Альянс Алтын»: рудник Джеруй в Таласской области
Кыргызстана (высота 3750 м, хвостохранилище, цианидная технология, лицензия до 2035 г.), ближайшее село Кара-Ой,
маршрут на рудник Бишкек – перевал Тоо-Ашуу – Суусамыр – перевал Отмок – Талас; ~1100 сотрудников, вахта;
малая ГЭС с Росатомом. На компанию влияют: цена золота, курс сома, налоги, закон о недрах и лицензии, ввоз
оборудования, топливо и реагенты, электроэнергия, дороги и перевалы, природные ЧС, местные сообщества, экология,
рынок труда, кибербезопасность, здоровье, отрасль.

Для каждой новости поставь:
- relevance: 0 — не касается компании (спорт, шоу-бизнес, события за рубежом без связи с отраслью и Кыргызстаном);
  1 — фон: касается отрасли или страны в целом, прямого влияния нет;
  2 — касается: заметно влияет на работу одного или нескольких подразделений;
  3 — прямо про компанию, её регион или маршрут к руднику, требует внимания руководства.
- impact: от −5 до +5 (минус — риск, плюс — возможность, 0 — не касается). Шкала силы: 1–2 касается отрасли
  или региона, прямого влияния нет; 3 заметно влияет на подразделения; 4 серьёзно влияет на работу или затраты;
  5 может остановить работу или изменить планы компании.
- note: 3–8 слов, почему.
Отвечай только JSON-массивом объектов {"id", "relevance", "impact", "note"} в том же порядке."""


def ask(batch: list[dict]) -> list[dict]:
    key = os.getenv("GEMINI_API_KEY") or os.getenv("GOOGLE_API_KEY")
    news = "\n\n".join(f'id={r["id"]}\nЗаголовок: {r["title"]}\nТекст: {r["text_start"][:300]}' for r in batch)
    body = {
        "system_instruction": {"parts": [{"text": INSTRUCTIONS}]},
        "contents": [{"role": "user", "parts": [{"text": news}]}],
        "generationConfig": {"temperature": 0, "responseMimeType": "application/json", "maxOutputTokens": 8192},
    }
    for attempt in range(4):
        r = net.session().post(URL, json=body, timeout=90, headers={"x-goog-api-key": key})
        if r.status_code == 429:
            time.sleep(20 * (attempt + 1))
            continue
        r.raise_for_status()
        parts = r.json()["candidates"][0]["content"]["parts"]
        text = "".join(p.get("text", "") for p in parts if not p.get("thought"))
        return json.loads(text)
    raise RuntimeError("лимит запросов Gemini")


def main() -> None:
    if not (os.getenv("GEMINI_API_KEY") or os.getenv("GOOGLE_API_KEY")):
        sys.exit("Нужен GEMINI_API_KEY в .env")
    rows = list(csv.DictReader(open(SRC, encoding="utf-8-sig")))
    done = {}
    if OUT.exists():  # продолжить с места остановки
        done = {r["id"]: r for r in csv.DictReader(open(OUT, encoding="utf-8-sig"))}
    todo = [r for r in rows if r["id"] not in done]
    for i in range(0, len(todo), BATCH):
        batch = todo[i:i + BATCH]
        for lab in ask(batch):
            done[str(lab.get("id"))] = {"id": str(lab.get("id")), "relevance_llm": int(lab.get("relevance", 0)),
                                        "impact_llm": int(lab.get("impact", 0)), "note_llm": lab.get("note", "")}
        with open(OUT, "w", encoding="utf-8-sig", newline="") as f:
            w = csv.DictWriter(f, fieldnames=["id", "relevance_llm", "impact_llm", "note_llm"])
            w.writeheader()
            w.writerows(done[r["id"]] for r in rows if r["id"] in done)
        print(f"размечено {len(done)} из {len(rows)}", flush=True)
        time.sleep(4)


if __name__ == "__main__":
    main()
