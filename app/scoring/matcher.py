"""Сопоставление словарных шаблонов с текстом.

Слово со звёздочкой в конце ("талас*") ищется как префикс токена.
Слово без звёздочки ("сель") сравнивается по лемме.
Фраза = слова через пробел, идущие подряд.
"""
from __future__ import annotations

from dataclasses import dataclass

from ..processing.normalize import lemma, tokenize


class Doc:
    """Текст, разобранный один раз: токены и леммы."""

    def __init__(self, text: str):
        self.tokens = tokenize(text)
        self.lemmas = [lemma(t) for t in self.tokens]

    def __len__(self) -> int:
        return len(self.tokens)


@dataclass(frozen=True)
class Pattern:
    raw: str
    parts: tuple  # ((is_prefix, value), ...)


def compile_pattern(raw: str) -> Pattern:
    parts = []
    for w in raw.lower().replace("ё", "е").split():
        if w.endswith("*"):
            parts.append((True, w[:-1]))
        else:
            parts.append((False, lemma(w)))
    return Pattern(raw=raw, parts=tuple(parts))


def _part_matches(doc: Doc, i: int, part: tuple) -> bool:
    is_prefix, value = part
    if is_prefix:
        return doc.tokens[i].startswith(value)
    return doc.lemmas[i] == value


def find(doc: Doc, pat: Pattern) -> list[int]:
    """Позиции начала всех вхождений шаблона."""
    n, k = len(doc), len(pat.parts)
    return [
        i for i in range(n - k + 1)
        if all(_part_matches(doc, i + j, pat.parts[j]) for j in range(k))
    ]


def has(doc: Doc, pat: Pattern) -> bool:
    return bool(find(doc, pat))


def near(doc: Doc, a: Pattern, b: Pattern, window: int = 10) -> bool:
    """Есть ли вхождения a и b не дальше window токенов друг от друга."""
    pa, pb = find(doc, a), find(doc, b)
    return any(abs(x - y) <= window for x in pa for y in pb)