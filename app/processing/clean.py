"""Очистка текста и определение языка."""
from __future__ import annotations

import html
import re
import warnings

from bs4 import BeautifulSoup, MarkupResemblesLocatorWarning

warnings.filterwarnings("ignore", category=MarkupResemblesLocatorWarning)

_WS = re.compile(r"[ \t\r\f\v]+")
_NL = re.compile(r"\n{3,}")
KY_LETTERS = set("ңөүҢӨҮ")


def strip_html(s: str | None) -> str:
    if not s:
        return ""
    if "<" in s and ">" in s:
        soup = BeautifulSoup(s, "lxml")
        for br in soup.find_all("br"):
            br.replace_with("\n")
        s = soup.get_text("\n")
    s = html.unescape(s).replace("\xa0", " ")
    lines = [_WS.sub(" ", ln).strip() for ln in s.split("\n")]
    s = "\n".join(ln for ln in lines if ln)
    return _NL.sub("\n\n", s).strip()


def detect_lang(text: str) -> str:
    letters = [ch for ch in text if ch.isalpha()]
    if not letters:
        return "unknown"
    cyr = sum("Ѐ" <= ch <= "ӿ" for ch in letters)
    latin = sum(ch.isascii() for ch in letters)
    if (cyr + latin) / len(letters) < 0.5:
        return "other"  # китайский, арабский и т.п. — не наши языки
    if cyr / len(letters) > 0.5:
        ky = sum(ch in KY_LETTERS for ch in letters)
        # кыргызские буквы встречаются и в русских текстах (имена, названия), поэтому нужен порог
        return "ky" if ky >= 3 and ky / cyr > 0.01 else "ru"
    return "en"
