"""Оценка события: знак, сила, категории, подразделения, overlaps_signal, объяснение.

Примеры — из Приложения 2 кейса и типичных новостей для «Альянс Алтын».
"""
import pytest

from app.models import NewsItem
from app.scoring import score


def ev(title, text="", source_type="general", lang="ru"):
    return score(NewsItem(url="", source="test", source_type=source_type, title=title, text=text, lang=lang))


def test_pass_closed_is_strong_risk_for_logistics():
    e = ev("Перевал Тоо-Ашуу закрыт из-за угрозы схода лавин", "Движение по трассе Бишкек - Талас перекрыто.")
    assert e.impact <= -3 and e.tone == "negative"
    assert "roads" in e.channels
    assert "Закупки и логистика" in e.departments
    assert e.categories["tech"] >= 3
    assert e.explanation_template


def test_pass_reopened_is_weaker_positive():
    closed = ev("Перевал Тоо-Ашуу закрыт из-за угрозы схода лавин").impact
    opened = ev("Движение через перевал Тоо-Ашуу возобновлено после расчистки").impact
    assert opened > 0 and abs(opened) < abs(closed)


def test_gold_record_is_opportunity_and_overlaps_signal():
    e = ev("Цена золота обновила исторический рекорд", "Стоимость унции золота выросла.")
    assert e.impact > 0 and e.overlaps_signal
    assert e.categories["econ"] >= 3


def test_key_rate_hike_is_negative():
    assert ev("Нацбанк Кыргызстана повысил учетную ставку до 10%").impact < 0


def test_talas_earthquake_with_damage_not_marked_as_overlap():
    e = ev("В Таласской области произошло землетрясение, повреждены дома", "Есть пострадавшие.")
    assert e.impact <= -3 and e.categories["nature"] == 5
    assert not e.overlaps_signal  # ущерб — новое событие, которого нет в данных USGS


def test_local_protest_is_critical():
    e = ev("Жители села Кара-Ой провели митинг против горнодобывающей компании",
           "Жители Таласского района требуют проверить хвостохранилище.")
    assert e.impact <= -4 and e.is_critical
    assert e.categories["social"] >= 4


def test_company_mention_without_channel_still_scored():
    e = ev("Альянс Алтын построил детский сад в Таласской области")
    assert e.relevance == 3 and e.impact > 0


def test_planned_changes_weigh_less():
    planned = ev("В Кыргызстане планируют ужесточить требования к лицензиям на недропользование").impact
    done = ev("В Кыргызстане ужесточили требования к лицензиям на недропользование").impact
    assert planned < 0 and done < 0 and abs(planned) <= abs(done)


@pytest.mark.parametrize("title", [
    "ФК «Талас» победил в матче чемпионата",
    "В Японии произошло землетрясение магнитудой 6",
    "В Бишкеке открылся новый ресторан",
])
def test_irrelevant_news_get_zero(title):
    e = ev(title)
    assert e.relevance == 0 and e.impact == 0 and not any(e.categories.values())
    assert e.explanation_template.startswith("Не касается компании")


def test_manual_irrelevant_news_still_returns_explained_zero():
    e = ev("Новый сериал вышел на экраны", source_type="manual")
    assert e is not None and e.impact == 0 and e.explanation_template


def test_prevention_news_weaker_than_real_disaster():
    prevention = ev("В Таласской области усилили защиту населённых пунктов от селей").impact
    disaster = ev("В Таласской области сошёл сель, повреждены дома", "Есть пострадавшие.").impact
    assert disaster < prevention <= 0


def test_foreign_disaster_mentioning_bishkek_is_weak():
    e = ev("Шри-Ланкада циклон 23 миңден ашык адамга таасирин тийгизди",
           "Бишкек. Кабар. Шри-Ланкадагы суу ташкыны жана көчкү.", lang="ky")
    assert e.impact >= -2


def test_digest_is_not_an_event():
    e = ev("Вечерний дайджест: основные события 9 декабря в Кыргызстане",
           "Лимиты на электроэнергию, дефицит мощности, ограничения.")
    assert e.impact == 0


def test_closed_because_of_threat_is_not_weakened():
    e = ev("Перевал Тоо-Ашуу закрыт из-за угрозы схода лавин",
           "МЧС сообщает: движение по трассе Бишкек - Талас временно перекрыто.")
    assert e.impact <= -4
