from app.config import load_yaml
from app.scoring.matcher import Doc, compile_pattern, has

SECTIONS = ("whitelist", "geo", "blacklist", "ky_emergency")


def _entries(cfg):
    for section in SECTIONS:
        for e in cfg.get(section, []):
            yield section, e


def test_all_patterns_compile():
    cfg = load_yaml("relevance.yaml")
    for section, e in _entries(cfg):
        assert "p" in e and "pts" in e, (section, e)
        assert compile_pattern(e["p"]).parts, (section, e)


def test_geo_levels_valid():
    cfg = load_yaml("relevance.yaml")
    valid = {"mine", "talas", "kg", "eaeu_ca"}
    for e in cfg["geo"]:
        assert e["level"] in valid, e


def _hits(cfg, section, text):
    doc = Doc(text)
    return [e["p"] for e in cfg[section] if has(doc, compile_pattern(e["p"]))]


def test_smoke_whitelist():
    cfg = load_yaml("relevance.yaml")
    assert _hits(cfg, "whitelist", "На месторождении Джеруя начались работы")
    assert _hits(cfg, "whitelist", "ЗАО «Альянс Алтын» сообщило")
    assert not _hits(cfg, "whitelist", "Цена золота выросла")


def test_smoke_geo_and_blacklist():
    cfg = load_yaml("relevance.yaml")
    assert _hits(cfg, "geo", "Перевал Тоо-Ашуу закрыт")
    assert _hits(cfg, "geo", "Трасса Бишкек–Талас перекрыта")
    assert _hits(cfg, "blacklist", "Футбольный матч в Таласе")