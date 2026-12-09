# Индекс влияния внешней среды — «Альянс Алтын»

Кейс-чемпионат «Альянс Алтын», направление «Дата-аналитика».
Система собирает новости Кыргызстана и мира и внешние показатели (курсы, золото, нефть, погода у рудника и на перевалах, землетрясения), оценивает влияние событий на компанию и сводит их в единый индекс от −5 до +5.

## Быстрый запуск (Docker)

Нужен только Docker Desktop.

```bash
git clone <ссылка на репозиторий>
cd altyn_hackaton
docker compose up --build
```

Откройте http://localhost:8000. Документация API: http://localhost:8000/docs.

**Данные появятся сразу.** В репозитории лежит снимок реального архива новостей и показателей за ~30 дней (`data/seed/`). При первом запуске с пустой БД он загружается автоматически, поэтому система работает даже без интернета. Если интернет есть, фоновый сбор каждые 30 минут добавляет свежие новости.

Остановить: `Ctrl+C` или `docker compose down`. Удалить и БД тоже: `docker compose down -v`.

### Настройки (переменные окружения)

| Переменная | По умолчанию | Что делает |
|---|---|---|
| `PORT` | `8000` | порт на компьютере |
| `COLLECT_ENABLED` | `true` | фоновый сбор; `false` — работа только на архиве (офлайн-демо) |
| `COLLECT_INTERVAL_MIN` | `30` | период сбора новостей, минут |
| `FETCH_FULLTEXT` | `true` | скачивать полный текст статей по ссылке |
| `AUTO_SEED` | `true` | загружать снимок архива в пустую БД |

Пример офлайн-запуска: `COLLECT_ENABLED=false docker compose up --build` (в PowerShell: `$env:COLLECT_ENABLED="false"; docker compose up --build`).

## Проверка на своих новостях (для жюри)

- Одна новость: `POST /api/news` с JSON `{"title": "...", "text": "...", "source": "...", "published_at": "2026-12-10T09:00:00"}` — удобно через http://localhost:8000/docs.
- Файл: `POST /api/news/upload` — CSV с колонками `title,text,source,published_at,url` или JSON-список таких объектов.

Новости ручного ввода не отсеиваются фильтром: всегда проходят оценку, а результат показывается вместе с причинами.

## Служебные команды

В Docker (контейнер должен быть запущен):

```bash
docker compose exec app python -m app.cli stats              # что лежит в БД
docker compose exec app python -m app.cli collect            # собрать новости сейчас
docker compose exec app python -m app.cli indicators         # обновить показатели
docker compose exec app python -m app.cli backfill --days 30 # догрузить архив за 30 дней
docker compose exec app python -m app.cli rescore            # переоценить все новости
```

## Запуск без Docker (для разработки)

```bash
python -m venv .venv
.venv\Scripts\activate          # Windows;  source .venv/bin/activate — Linux/macOS
pip install -r requirements.txt
uvicorn app.main:app --reload
```

Обновить снимок архива в репозитории (нужен интернет, 10–20 минут):

```bash
python -m app.cli backfill --days 30
python -m app.cli export-seed      # перезапишет data/seed/*.jsonl.gz
```

Тесты: `pytest -q`.

## Как устроено

```
Источники → сбор (адаптеры) → очистка → язык → дубли → полный текст → лемматизация → SQLite
                                                                                    ↓
                                            фильтр релевантности → оценка события → индекс → экран
Показатели (НБКР, Yahoo, Open-Meteo, USGS) ───────────────────────────────────────────↗
```

| Папка | Что внутри |
|---|---|
| `app/collectors/` | адаптеры источников: RSS, Telegram (`t.me/s/`), Google News RSS, GDELT |
| `app/indicators/` | курсы НБКР, золото и Brent (Yahoo), погода Open-Meteo, землетрясения USGS |
| `app/processing/` | очистка HTML, язык, дубли, полный текст (trafilatura), лемматизация (pymorphy3) |
| `app/scoring/` | фильтр релевантности и оценка события (Уровень 1) |
| `app/pipeline.py` | весь конвейер сбора и вызов оценки |
| `app/seed.py` | снимок архива: экспорт и автозагрузка |
| `app/main.py` | API (FastAPI) и фоновый планировщик |
| `config/sources.yaml` | список источников, поисковые запросы, надёжность |
| `config/points.yaml` | точки погоды (рудник, ЗИФ, Кара-Ой, перевалы) и центр поиска землетрясений |
| `data/seed/` | снимок архива для первого запуска |

### Источники

- **RSS:** 24.kg, Tazabek, Kaktus, Kabar, Sputnik Кыргызстан, Азаттык, Mining.com.
- **Telegram:** МЧС КР (`mchskr`), AKIpress (у сайта нет RSS).
- **Поиск:** Google News RSS по 18 запросам (Альянс Алтын, Джеруй, Кара-Ой, перевалы, закон о недрах, цианид, Кумтор…), GDELT.
- **Показатели:** курсы НБКР, золото (GC=F) и нефть Brent (BZ=F), погода в 6 точках, землетрясения в радиусе 300 км от рудника.

Все источники бесплатные и без ключей.

### Формат данных

Контракт между сбором и оценкой описан в `app/models.py`:

- `NewsItem` — новость после сбора: `source_type` (narrow / general / search / manual), `found_by`, `text_is_full`, `text_norm` (леммы), `dup_group_id` / `is_primary` (дубли помечаются, а не удаляются) и др.
- `ScoredEvent` — результат оценки: релевантность 0–3, каналы влияния, тон, 5 категорий 0–5, влияние −5…+5, подразделения, причины, объяснение.

**Для оценки:** реализовать `app/scoring/__init__.py::score(item) -> ScoredEvent | None`. Пайплайн сам вызывает её для каждой главной новости и сохраняет результат в таблицу `scored_events`. После изменения правил: `python -m app.cli rescore`.

## Известные ограничения

- Координаты рудника, ЗИФ и Кара-Ой в `config/points.yaml` приблизительные.
- У Google News ссылки закодированы, поэтому полного текста нет, только заголовок.
- GDELT ограничивает частоту запросов; при ответе 429 запрос повторяется с паузой.
- Telegram-канал МЧС публикует редко; сайт economist.kg отдаёт программам антибот-страницу, поэтому отключён.
