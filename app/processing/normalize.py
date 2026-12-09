"""Лемматизация (pymorphy3): «Таласской области» -> «таласский область».

Фильтр и оценка ищут слова по text_norm, поэтому словари тоже пишем в начальной форме.
"""
from __future__ import annotations

import re
from functools import lru_cache

import pymorphy3

_TOKEN = re.compile(r"[0-9A-Za-zА-Яа-яЁёҢңӨөҮү]+(?:-[0-9A-Za-zА-Яа-яЁёҢңӨөҮү]+)*")
_CYR = re.compile(r"[а-яё]")
_morph: pymorphy3.MorphAnalyzer | None = None


def _analyzer() -> pymorphy3.MorphAnalyzer:
    global _morph
    if _morph is None:
        _morph = pymorphy3.MorphAnalyzer()
    return _morph


def tokenize(text: str | None) -> list[str]:
    return [t.lower().replace("ё", "е") for t in _TOKEN.findall(text or "")]


@lru_cache(maxsize=300_000)
def lemma(token: str) -> str:
    if _CYR.search(token):
        return _analyzer().parse(token)[0].normal_form.replace("ё", "е")
    return token


def normalize_text(text: str | None) -> str:
    return " ".join(lemma(t) for t in tokenize(text))
