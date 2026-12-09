from app.scoring.matcher import Doc, compile_pattern as P, has, near


def test_toponym_forms():
    p = P("талас*")
    assert has(Doc("в Таласской области"), p)
    assert has(Doc("в Таласе прошёл сход"), p)


def test_company_name_forms():
    p = P("джеру*")
    assert has(Doc("месторождение Джеруй"), p)
    assert has(Doc("на месторождении Джеруя"), p)


def test_hyphen_toponyms():
    assert has(Doc("в селе Кара-Ое"), P("кара-о*"))
    assert has(Doc("Шумкар-Уя"), P("шумкар-у*"))


def test_pass_phrase():
    assert has(Doc("перевал Тоо-Ашуу закрыт из-за снега"), P("перевал тоо-аш*"))


def test_english_stem():
    assert has(Doc("tailings dam failure"), P("tailing*"))


def test_verb_forms():
    p = P("закры*")
    assert has(Doc("перевал закрыт"), p)
    assert has(Doc("дорогу закрыли"), p)


def test_short_word_by_lemma_not_prefix():
    p = P("сель")
    assert not has(Doc("сельский район"), p)
    assert has(Doc("в Таласе сошёл сель"), p)


def test_near():
    d = Doc("землетрясение магнитудой 5 произошло в Таласской области")
    assert near(d, P("землетряс*"), P("талас*"), window=8)
    d2 = Doc("землетрясение в Японии. " + "слово " * 20 + "Талас")
    assert not near(d2, P("землетряс*"), P("талас*"), window=8)