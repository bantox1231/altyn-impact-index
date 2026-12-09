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


# Частые служебные слова. Кыргызские буквы (ң, ө, ү) встречаются и в русских текстах
# в названиях («Жогорку Кеңеш»), а короткий кыргызский заголовок может обойтись без них
# («Ала-Бел ашуусу жабылды»), поэтому смотрим и на буквы, и на слова.
KY_WORDS = {
    "жана", "менен", "боюнча", "үчүн", "учун", "болду", "болот", "болгон", "деп", "бул", "дагы", "кийин",
    "чейин", "тууралуу", "жөнүндө", "жылы", "жылдын", "керек", "эмес", "облусунда", "облусу",
    "облусунун", "шаарында", "районунда", "айылында", "ашуусу", "ашуусунда", "жабылды", "жер", "титирөө",
    "көчкү", "суу", "жол", "жолу", "өкмөт", "министрлиги", "кыргызстанда", "карата",
    # «алтын», «кен», «кар» нарочно нет: встречаются в русских текстах («Альянс Алтын»)
}
RU_WORDS = {
    "в", "на", "и", "по", "с", "не", "что", "за", "из", "для", "от", "о", "об", "к", "до", "при", "как",
    "это", "года", "году", "будет", "его", "или", "после", "также", "из-за", "со", "во",
}
_WORD = re.compile(r"[а-яёңөүa-z]+(?:-[а-яёңөүa-z]+)*")


def detect_lang(text: str) -> str:
    letters = [ch for ch in text if ch.isalpha()]
    if not letters:
        return "unknown"
    cyr = sum("Ѐ" <= ch <= "ӿ" for ch in letters)
    latin = sum(ch.isascii() for ch in letters)
    if (cyr + latin) / len(letters) < 0.5:
        return "other"  # китайский, арабский и т.п. — не наши языки
    if cyr / len(letters) <= 0.5:
        return "en"
    words = _WORD.findall(text.lower())[:80]
    ky_words = sum(w in KY_WORDS for w in words)
    ru_words = sum(w in RU_WORDS for w in words)
    # 1) есть кыргызские служебные слова и нет русских — кыргызский
    if ky_words and not ru_words:
        return "ky"
    # 2) доля слов, известных русскому словарю (кыргызские слова ему неизвестны)
    from .normalize import _analyzer  # локально: pymorphy грузится только когда нужен

    morph = _analyzer()
    checkable = [w for w in words if len(w) >= 3 and not (set(w) & KY_LETTERS) and re.search("[а-я]", w)]
    if len(checkable) >= 2:
        known = sum(morph.word_is_known(w) for w in checkable) / len(checkable)
        if known >= 0.6:
            return "ru"
        if known <= 0.35:
            return "ky"
    # 3) спорные и очень короткие тексты: служебные слова и кыргызские буквы
    ky_letters = sum(ch in KY_LETTERS for ch in letters)
    ky_score = 2 * ky_words + (1 if ky_letters else 0) + (3 if ky_letters >= 3 and ky_letters / cyr > 0.01 else 0)
    return "ky" if ky_score > ru_words else "ru"
