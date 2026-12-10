"""ИИ-пересказ: без ключа выключен и честно об этом говорит; с ключом Gemini берёт текст ответа."""
from types import SimpleNamespace

from app import llm


def _no_keys(monkeypatch):
    for k in ("GEMINI_API_KEY", "GOOGLE_API_KEY", "ANTHROPIC_API_KEY"):
        monkeypatch.delenv(k, raising=False)


class _Resp:
    def __init__(self, status, data=None):
        self.status_code, self._data, self.text = status, data or {}, ""

    def json(self):
        return self._data


def _fake_session(responses, calls):
    def post(url, json=None, timeout=None, headers=None):
        calls.append({"url": url, "json": json, "headers": headers})
        return responses.pop(0)
    return SimpleNamespace(post=post)


def test_disabled_without_key(monkeypatch):
    _no_keys(monkeypatch)
    assert not llm.enabled()
    assert llm.rephrase("t", "", -3, {}, [], "шаблон") is None
    assert llm.explain_pending() == 0
    res = llm.explain_one("any-id")
    assert not res["ok"] and "GEMINI_API_KEY" in res["message"] and ".env" in res["message"]


def test_gemini_text_and_prompt(monkeypatch):
    _no_keys(monkeypatch)
    monkeypatch.setenv("GEMINI_API_KEY", "test-key")
    monkeypatch.setattr(llm, "_working_gemini_model", None)
    calls = []
    ok = _Resp(200, {"candidates": [{"content": {"parts": [{"text": "Перевал закрыт: поставки на рудник под угрозой."}]}}]})
    monkeypatch.setattr(llm.net, "session", lambda: _fake_session([ok], calls))
    out = llm.rephrase("Перевал Тоо-Ашуу закрыт", "", -4, {"tech": 4}, ["Закупки и логистика"], "Канал «Дороги»…")
    assert out == "Перевал закрыт: поставки на рудник под угрозой."
    assert calls[0]["headers"]["x-goog-api-key"] == "test-key"
    prompt = calls[0]["json"]["contents"][0]["parts"][0]["text"]
    assert "влияние -4" in prompt and "Закупки и логистика" in prompt


def test_gemini_falls_back_to_next_model_on_404(monkeypatch):
    _no_keys(monkeypatch)
    monkeypatch.setenv("GEMINI_API_KEY", "k")
    monkeypatch.setattr(llm, "_working_gemini_model", None)
    calls = []
    ok = _Resp(200, {"candidates": [{"content": {"parts": [{"text": "Ок"}]}}]})
    sess = _fake_session([_Resp(404), ok], calls)
    monkeypatch.setattr(llm.net, "session", lambda: sess)
    assert llm.rephrase("t", "", -1, {}, [], "шаблон") == "Ок"
    assert calls[0]["url"] != calls[1]["url"]


def test_gemini_rate_limit_returns_none(monkeypatch):
    _no_keys(monkeypatch)
    monkeypatch.setenv("GEMINI_API_KEY", "k")
    monkeypatch.setattr(llm, "_working_gemini_model", None)
    monkeypatch.setattr(llm.net, "session", lambda: _fake_session([_Resp(429)], []))
    assert llm.rephrase("t", "", -1, {}, [], "шаблон") is None
