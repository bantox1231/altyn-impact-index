import pytest

from app.scoring.matcher import Doc
from app.scoring.rules import load_rules, match_channel


def fired(text: str) -> set:
    doc = Doc(text)
    return {ch.id for ch in load_rules().channels if match_channel(ch, doc)}


def test_loads_and_validates():
    r = load_rules()
    assert len(r.channels) == 17
    assert len(r.departments) == 18
    for ch in r.channels:
        assert ch.department_ids, ch.id


CASES = [
    ("gold_price", "Цена золота обновила максимум"),
    ("fx_rates", "Нацбанк поднял учётную ставку"),
    ("fx_rates", "Курс доллара вырос"),
    ("subsoil", "Приняты поправки в закон о недрах"),
    ("imports", "Введена пошлина на ввоз оборудования из ЕАЭС"),
    ("power", "В регионе введут веерные отключения электроэнергии"),
    ("power", "Маловодье на реках снизит выработку ГЭС"),
    ("roads", "Перевал Тоо-Ашуу закрыт из-за снега"),
    ("natural_disaster", "В Таласской области землетрясение 5 баллов"),
    ("communities", "Жители села Кара-Ой обратились к компании"),
    ("ecology", "Утечка цианида на хвостохранилище"),
    ("health", "Вспышка гриппа в регионе"),
    ("peers", "Авария на руднике Кумтор"),
]


@pytest.mark.parametrize("channel,text", CASES)
def test_channel_fires(channel, text):
    assert channel in fired(text), (channel, text)


@pytest.mark.parametrize("text", [
    "Результаты футбольного матча",
    "Открытие ресторана в Бишкеке",
    "Сборная завоевала золото на турнире",
])
def test_irrelevant_fires_nothing(text):
    assert not fired(text), text