"""ИИ-пересказ объяснения для руководителя (необязательно).

Модель НЕ принимает решений: влияние, категории, подразделения и причины считает наш код
(app/scoring). Модель только переписывает готовое шаблонное объяснение в одну-две понятные фразы.
Нет ключа, нет интернета или ответ не пришёл за таймаут — остаётся шаблонное объяснение.

Ключ: переменная окружения ANTHROPIC_API_KEY (в .env или в окружении, в репозиторий не коммитится).
"""
from __future__ import annotations

import logging
import os
import sqlite3

from . import db

log = logging.getLogger(__name__)

MODEL = os.getenv("LLM_MODEL", "claude-opus-5-5")
TIMEOUT_SEC = float(os.getenv("LLM_TIMEOUT", "20"))
MIN_ABS_IMPACT = int(os.getenv("LLM_MIN_ABS_IMPACT", "2"))  # пересказываем только заметные события

SYSTEM = (
    "Ты помогаешь руководителю золотодобывающей компании «Альянс Алтын» (рудник Джеруй, Таласская область, "
    "Кыргызстан) быстро понять, почему новость важна. Тебе дают новость и уже готовую оценку, которую "
    "посчитала система: влияние от −5 до +5, категории риска, подразделения и техническое объяснение.\n"
    "Перепиши объяснение для руководителя: 1–2 коротких предложения на русском, деловым тоном, без markdown "
    "и списков. Скажи, что произошло и чем это важно для компании.\n"
    "Строго: не меняй оценку и не добавляй чисел, фактов и выводов, которых нет в новости или в оценке. "
    "Не пересчитывай влияние и не спорь с ним. Не используй эмодзи."
)

_client = None


def enabled() -> bool:
    return bool(os.getenv("ANTHROPIC_API_KEY")) and os.getenv("LLM_ENABLED", "true").lower() not in {"0", "false", "no"}


def _get_client():
    global _client
    if _client is None:
        import anthropic  # импорт здесь: без ключа библиотека не нужна

        _client = anthropic.Anthropic(timeout=TIMEOUT_SEC, max_retries=1)
    return _client


def _prompt(title: str, text: str, impact: int, categories: dict, departments: list, template: str) -> str:
    cats = ", ".join(f"{k} {v}" for k, v in (categories or {}).items() if v) or "нет"
    return (
        f"Новость: {title}\n{(text or '')[:800]}\n\n"
        f"Оценка системы: влияние {impact:+d}; категории (0–5): {cats}; "
        f"подразделения: {', '.join(departments or []) or 'нет'}.\n"
        f"Техническое объяснение: {template}"
    )


def rephrase(title: str, text: str, impact: int, categories: dict, departments: list, template: str) -> str | None:
    """Вернуть пересказ или None (нет ключа, ошибка, отказ, таймаут)."""
    if not enabled():
        return None
    try:
        import anthropic

        resp = _get_client().beta.messages.create(
            model=MODEL,
            max_tokens=2000,
            system=SYSTEM,
            output_config={"effort": "low"},  # короткий пересказ — глубокое размышление не нужно
            betas=["server-side-fallback-2026-07-01"],
            fallbacks="default",  # при отказе модели API сам повторит запрос на запасной модели
            messages=[{"role": "user", "content": _prompt(title, text, impact, categories, departments, template)}],
        )
    except anthropic.AuthenticationError:
        log.warning("LLM: неверный ключ ANTHROPIC_API_KEY — объяснения остаются шаблонными")
        return None
    except anthropic.RateLimitError:
        log.warning("LLM: лимит запросов — попробуем позже")
        return None
    except anthropic.APIStatusError as e:
        log.warning("LLM: ошибка API %s", e.status_code)
        return None
    except anthropic.APIConnectionError:
        log.warning("LLM: нет связи с API — объяснения остаются шаблонными")
        return None
    if resp.stop_reason == "refusal":
        return None
    out = " ".join(b.text for b in resp.content if b.type == "text").strip()
    return out or None


def explain_pending(limit: int = 30) -> int:
    """Пересказать заметные события без ИИ-объяснения (фоновая задача и cli explain)."""
    if not enabled():
        return 0
    import json

    done = 0
    with db.get_conn() as conn:
        rows = conn.execute(
            """SELECT s.news_id, s.impact, s.categories, s.departments, s.explanation_template, n.title, n.text
               FROM scored_events s JOIN news n ON n.id = s.news_id
               WHERE s.explanation_llm IS NULL AND ABS(s.impact) >= ? AND s.relevance > 0
               ORDER BY n.published_at DESC LIMIT ?""", (MIN_ABS_IMPACT, limit)).fetchall()
    for r in rows:
        text = rephrase(r["title"], r["text"], r["impact"], json.loads(r["categories"] or "{}"),
                        json.loads(r["departments"] or "[]"), r["explanation_template"] or "")
        if text is None:
            break  # нет связи или ключа — не долбим API дальше
        with db.get_conn() as conn:
            conn.execute("UPDATE scored_events SET explanation_llm = ? WHERE news_id = ?", (text, r["news_id"]))
        done += 1
    if done:
        log.info("LLM: пересказано объяснений: %d", done)
    return done


def keep_llm_text(conn: sqlite3.Connection, news_id: str, template: str) -> str | None:
    """При переоценке сохраняем пересказ, если шаблонное объяснение не изменилось."""
    row = conn.execute("SELECT explanation_template, explanation_llm FROM scored_events WHERE news_id = ?",
                       (news_id,)).fetchone()
    if row and row["explanation_llm"] and row["explanation_template"] == template:
        return row["explanation_llm"]
    return None
