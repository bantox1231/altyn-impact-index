"""ИИ-пересказ объяснения для руководителя (необязательно).

Модель НЕ принимает решений: влияние, категории, подразделения и причины считает наш код
(app/scoring). Модель только переписывает готовое шаблонное объяснение в одну-две понятные фразы.
Нет ключа, нет интернета или ответ не пришёл за таймаут — остаётся шаблонное объяснение.

Ключ (в файле .env в корне проекта или в окружении; в репозиторий не коммитится):
  GEMINI_API_KEY    — Google Gemini (основной вариант, ключ в aistudio.google.com)
  ANTHROPIC_API_KEY — Anthropic Claude (запасной вариант)
"""
from __future__ import annotations

import logging
import os
import sqlite3

from . import db, net

log = logging.getLogger(__name__)

GEMINI_MODELS = [m.strip() for m in os.getenv("GEMINI_MODEL", "gemini-flash-latest,gemini-2.5-flash,gemini-2.0-flash").split(",") if m.strip()]
CLAUDE_MODEL = os.getenv("CLAUDE_MODEL", "claude-opus-5-5")
TIMEOUT_SEC = float(os.getenv("LLM_TIMEOUT", "20"))
MIN_ABS_IMPACT = int(os.getenv("LLM_MIN_ABS_IMPACT", "2"))  # в фоне пересказываем только заметные события
GEMINI_URL = "https://generativelanguage.googleapis.com/v1beta/models/{model}:generateContent"

NO_KEY_MESSAGE = (
    "Ключ ИИ не задан, поэтому показано объяснение, которое собрала система по своим правилам. "
    "Чтобы включить пересказ ИИ: создайте файл .env в корне проекта (можно скопировать .env.example), "
    "впишите строку GEMINI_API_KEY=ваш_ключ (ключ бесплатно выдаётся на aistudio.google.com → Get API key) "
    "и перезапустите: docker compose up -d."
)

SYSTEM = (
    "Ты помогаешь руководителю золотодобывающей компании «Альянс Алтын» (рудник Джеруй, Таласская область, "
    "Кыргызстан) быстро понять, почему новость важна. Тебе дают новость и уже готовую оценку, которую "
    "посчитала система: влияние от −5 до +5, категории риска, подразделения и техническое объяснение.\n"
    "Перепиши объяснение для руководителя: 1–2 коротких предложения на русском, деловым тоном, без markdown "
    "и списков. Скажи, что произошло и чем это важно для компании.\n"
    "Строго: не меняй оценку и не добавляй чисел, фактов и выводов, которых нет в новости или в оценке. "
    "Не пересчитывай влияние и не спорь с ним. Не используй эмодзи."
)

_working_gemini_model: str | None = None  # первая модель из списка, которая ответила


def provider() -> str | None:
    if os.getenv("LLM_ENABLED", "true").lower() in {"0", "false", "no"}:
        return None
    if os.getenv("GEMINI_API_KEY") or os.getenv("GOOGLE_API_KEY"):
        return "gemini"
    if os.getenv("ANTHROPIC_API_KEY"):
        return "claude"
    return None


def enabled() -> bool:
    return provider() is not None


def model_name() -> str:
    p = provider()
    if p == "gemini":
        return _working_gemini_model or GEMINI_MODELS[0]
    if p == "claude":
        return CLAUDE_MODEL
    return "—"


def _prompt(title: str, text: str, impact: int, categories: dict, departments: list, template: str) -> str:
    cats = ", ".join(f"{k} {v}" for k, v in (categories or {}).items() if v) or "нет"
    return (
        f"Новость: {title}\n{(text or '')[:800]}\n\n"
        f"Оценка системы: влияние {impact:+d}; категории (0–5): {cats}; "
        f"подразделения: {', '.join(departments or []) or 'нет'}.\n"
        f"Техническое объяснение: {template}"
    )


def _gemini(prompt: str) -> str | None:
    global _working_gemini_model
    key = os.getenv("GEMINI_API_KEY") or os.getenv("GOOGLE_API_KEY")
    body = {
        "system_instruction": {"parts": [{"text": SYSTEM}]},
        "contents": [{"role": "user", "parts": [{"text": prompt}]}],
        "generationConfig": {"temperature": 0.3, "maxOutputTokens": 2048},
    }
    models = [_working_gemini_model] if _working_gemini_model else GEMINI_MODELS
    for model in models:
        try:
            r = net.session().post(GEMINI_URL.format(model=model), json=body, timeout=TIMEOUT_SEC,
                                   headers={"x-goog-api-key": key, "Content-Type": "application/json"})
        except Exception as e:
            log.warning("Gemini: нет связи (%s) — объяснения остаются шаблонными", type(e).__name__)
            return None
        if r.status_code == 404:  # модель недоступна этому ключу — пробуем следующую
            continue
        if r.status_code in (400, 401, 403):
            log.warning("Gemini: ключ не принят (%s): %s", r.status_code, r.text[:200])
            return None
        if r.status_code == 429:
            log.warning("Gemini: лимит запросов бесплатного уровня — попробуем позже")
            return None
        if r.status_code >= 300:
            log.warning("Gemini: ошибка %s", r.status_code)
            return None
        data = r.json()
        cands = data.get("candidates") or []
        if not cands:  # ответ заблокирован фильтрами
            return None
        parts = (cands[0].get("content") or {}).get("parts") or []
        text = " ".join(p.get("text", "") for p in parts if not p.get("thought")).strip()
        if text:
            _working_gemini_model = model
            return text
        return None
    log.warning("Gemini: ни одна модель из %s не доступна этому ключу", GEMINI_MODELS)
    return None


def _claude(prompt: str) -> str | None:
    try:
        import anthropic
    except ImportError:
        return None
    try:
        resp = anthropic.Anthropic(timeout=TIMEOUT_SEC, max_retries=1).beta.messages.create(
            model=CLAUDE_MODEL, max_tokens=2000, system=SYSTEM,
            output_config={"effort": "low"},
            betas=["server-side-fallback-2026-07-01"], fallbacks="default",
            messages=[{"role": "user", "content": prompt}],
        )
    except anthropic.APIStatusError as e:
        log.warning("Claude: ошибка API %s", e.status_code)
        return None
    except anthropic.APIConnectionError:
        log.warning("Claude: нет связи с API")
        return None
    if resp.stop_reason == "refusal":
        return None
    return " ".join(b.text for b in resp.content if b.type == "text").strip() or None


def rephrase(title: str, text: str, impact: int, categories: dict, departments: list, template: str) -> str | None:
    """Вернуть пересказ или None (нет ключа, ошибка, отказ, таймаут)."""
    p = provider()
    if p is None:
        return None
    prompt = _prompt(title, text, impact, categories, departments, template)
    return _gemini(prompt) if p == "gemini" else _claude(prompt)


def explain_one(news_id: str) -> dict:
    """Пересказ по кнопке в карточке события. Возвращает {"ok", "text" | "message"}."""
    import json

    if not enabled():
        return {"ok": False, "message": NO_KEY_MESSAGE}
    with db.get_conn() as conn:
        r = conn.execute(
            """SELECT s.impact, s.categories, s.departments, s.explanation_template, n.title, n.text
               FROM scored_events s JOIN news n ON n.id = s.news_id WHERE s.news_id = ?""", (news_id,)).fetchone()
    if r is None:
        return {"ok": False, "message": "Событие не найдено или ещё не оценено."}
    text = rephrase(r["title"], r["text"], r["impact"], json.loads(r["categories"] or "{}"),
                    json.loads(r["departments"] or "[]"), r["explanation_template"] or "")
    if not text:
        return {"ok": False, "message": "ИИ сейчас не ответил (нет связи, лимит запросов или ключ не принят). "
                                        "Объяснение системы выше остаётся в силе."}
    with db.get_conn() as conn:
        conn.execute("UPDATE scored_events SET explanation_llm = ? WHERE news_id = ?", (text, news_id))
    return {"ok": True, "text": text, "model": model_name()}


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
            break  # нет связи, лимит или ключа — не долбим API дальше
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
