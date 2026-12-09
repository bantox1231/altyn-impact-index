import sqlite3

from app.db import SCHEMA
from app.processing.clean import detect_lang, strip_html
from app.processing.dedup import Deduper
from app.processing.normalize import normalize_text


def test_strip_html():
    assert strip_html("<p>Перевал&nbsp;<b>закрыт</b></p>") == "Перевал\nзакрыт"


def test_detect_lang():
    assert detect_lang("Перевал Тоо-Ашуу закрыт из-за снегопада") == "ru"
    assert detect_lang("Gold price hits record high") == "en"
    assert detect_lang("Өкмөт жаңы мыйзам долбоорун жактырды, күнү бүгүн") == "ky"


def test_detect_lang_short_kyrgyz_headlines():
    assert detect_lang("Талас облусунда сел жүрдү") == "ky"
    assert detect_lang("Жер титирөө болду") == "ky"
    assert detect_lang("Ала-Бел ашуусу жабылды") == "ky"


def test_detect_lang_russian_with_kyrgyz_names():
    assert detect_lang("Жогорку Кеңеш принял закон о недрах") == "ru"
    assert detect_lang("Альянс Алтын открыл детский сад в Кара-Ое") == "ru"
    assert detect_lang("Депутаты Жогорку Кеңеша обсудили тарифы на электроэнергию для Таласской области") == "ru"
    assert detect_lang("Гүланда Асанова назначена директором Республиканского института") == "ru"
    assert detect_lang("Мы рассматриваем строительство второго тоннеля ниже Төө-Ашуу") == "ru"
    assert detect_lang("9-декабрга карата валюталар курсу") == "ky"


def test_normalize_lemmas():
    norm = normalize_text("В Таласской области закрыли перевалы")
    assert "таласский" in norm and "область" in norm and "перевал" in norm


def _conn():
    c = sqlite3.connect(":memory:")
    c.row_factory = sqlite3.Row
    c.executescript(SCHEMA)
    return c


def test_dedup_marks_reprint():
    d = Deduper(_conn())
    gid, primary = d.check("a", "Перевал Тоо-Ашуу закрыт из-за угрозы схода лавин")
    assert primary and gid == "a"
    gid2, primary2 = d.check("b", "Перевал Тоо-Ашуу закрыли из-за угрозы схода лавин")
    assert not primary2 and gid2 == "a"
    _, primary3 = d.check("c", "Нацбанк повысил учётную ставку до 9 процентов")
    assert primary3
