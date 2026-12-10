"""ИИ-пересказ: без ключа выключен, с ключом берёт текст ответа и не падает на отказе."""
from types import SimpleNamespace

from app import llm


def _fake_client(text="Перевал закрыт: поставки на рудник под угрозой.", stop="end_turn"):
    calls = {}

    def create(**kw):
        calls.update(kw)
        return SimpleNamespace(stop_reason=stop, content=[SimpleNamespace(type="thinking", thinking=""),
                                                          SimpleNamespace(type="text", text=text)])

    return SimpleNamespace(beta=SimpleNamespace(messages=SimpleNamespace(create=create))), calls


def test_disabled_without_key(monkeypatch):
    monkeypatch.delenv("ANTHROPIC_API_KEY", raising=False)
    assert not llm.enabled()
    assert llm.rephrase("t", "", -3, {}, [], "шаблон") is None
    assert llm.explain_pending() == 0


def test_rephrase_uses_model_text_and_keeps_numbers_in_prompt(monkeypatch):
    monkeypatch.setenv("ANTHROPIC_API_KEY", "test-key")
    client, calls = _fake_client()
    monkeypatch.setattr(llm, "_get_client", lambda: client)
    out = llm.rephrase("Перевал Тоо-Ашуу закрыт", "", -4, {"tech": 4}, ["Закупки и логистика"], "Канал «Дороги»…")
    assert out == "Перевал закрыт: поставки на рудник под угрозой."
    prompt = calls["messages"][0]["content"]
    assert "влияние -4" in prompt and "Закупки и логистика" in prompt
    assert calls["model"] == llm.MODEL and calls["fallbacks"] == "default"


def test_refusal_returns_none(monkeypatch):
    monkeypatch.setenv("ANTHROPIC_API_KEY", "test-key")
    client, _ = _fake_client(stop="refusal")
    monkeypatch.setattr(llm, "_get_client", lambda: client)
    assert llm.rephrase("t", "", -1, {}, [], "шаблон") is None
