import pytest

from app.models import NewsItem
from app.scoring.relevance import score_relevance


def rel(title, source="24.kg", source_type="general", text="", lang="ru", found_by=""):
    item = NewsItem(url=f"test:{title}", source=source, source_type=source_type,
                    title=title, text=text, lang=lang, found_by=found_by)
    return score_relevance(item)


def test_company_name_is_relevance_3():
    r = rel("На месторождении Джеруй начались работы")
    assert r.relevance == 3
    assert r.geo_level.value == "company"


def test_closed_pass():
    r = rel("Перевал Тоо-Ашуу закрыт из-за снега")
    assert r.relevance >= 2
    assert "roads" in r.channels
    assert r.geo_level.value == "mine"


def test_earthquake_in_talas():
    r = rel("В Таласской области землетрясение 5 баллов")
    assert r.relevance >= 2
    assert "natural_disaster" in r.channels


def test_earthquake_in_japan_is_zero():
    assert rel("Мощное землетрясение произошло в Японии").relevance == 0


def test_rate_hike():
    r = rel("Нацбанк поднял учётную ставку")
    assert r.relevance >= 1
    assert "fx_rates" in r.channels


def test_gold_price():
    r = rel("Цена золота обновила максимум")
    assert r.relevance >= 1
    assert "gold_price" in r.channels


def test_gold_from_mining_com_passes_with_confidence():
    r = rel("Gold price hits record high", source="Mining.com", source_type="narrow")
    assert r.relevance >= 1


@pytest.mark.parametrize("title", [
    "Футбольный матч в Таласе",
    "Результаты футбольного матча",
    "Открытие ресторана в Бишкеке",
    "Сборная завоевала золото на турнире",
    "Курорт в Кара-Ое на Иссык-Куле",
])
def test_hard_negatives_are_zero(title):
    assert rel(title).relevance == 0, title


def test_kyrgyz_emergency():
    r = rel("Талас облусунда сел жүрдү", lang="ky")
    assert r.relevance >= 2
    assert "natural_disaster" in r.channels


def test_found_by_alone_is_not_enough():
    r = rel("Ночью и утром местами туман, днем воздух прогреется до +8",
            source="gnews:АКИpress", source_type="search", found_by="gnews:Таласская область")
    assert r.relevance == 0


def test_reasons_explain_decision():
    r = rel("Результаты футбольного матча")
    assert r.reasons and r.reasons[-1].kind == "decision"

def test_geo_only_news_is_background():
    r = rel("ОТКРЫТ АГРОКОМПЛЕКС ПОЛНОГО ЦИКЛА «ТАЛАС ОРГАНИК»",
            source="gnews:Бизнес", source_type="search")
    assert r.relevance <= 1


def test_power_cut_in_bishkek():
    r = rel("Где 1 декабря в Бишкеке и пригородах отключат свет",
            source="gnews:Вечерний Бишкек", source_type="search")
    assert "power" in r.channels


def test_avalanche_warning_without_country_name():
    r = rel("Лавины и гололед. МЧС выпустило предупреждение об обстановке",
            source="gnews:Кабар", source_type="search")
    assert r.relevance >= 1
    assert "natural_disaster" in r.channels


def test_peer_company_is_background():
    r = rel("За пять лет Кумтор перечислил государству более $2.2 млрд",
            source="gnews:Кабар", source_type="search")
    assert r.relevance == 1


def test_earthquake_aggregator_is_zero():
    r = rel("Последние землетрясения недалеко от Джалал-Абад, Киргизия, с 2026 года",
            source="gnews:VolcanoDiscovery", source_type="search")
    assert r.relevance == 0


def test_bookkeeping_is_zero():
    r = rel("Как в 1С отразить РНПТ при ввозе из ЕАЭС прослеживаемых товаров",
            source="gnews:Клерк.ру", source_type="search")
    assert r.relevance == 0