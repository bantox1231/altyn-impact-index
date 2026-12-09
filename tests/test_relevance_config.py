from collections import Counter
from pathlib import Path

import yaml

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

CONFIG = Path(__file__).resolve().parent.parent / "config" / "relevance.yaml"
REQUIRED_SECTIONS = {
    "ky_emergency",
    "channels",
    "thresholds",
    "levels",
    "implicit_kg_sources",
    "found_by",
    "foreign",
}


class _StrictLoader(yaml.SafeLoader):
    """Загрузчик, который не прощает повторяющиеся ключи."""


def _construct_unique(loader, node, deep=False):
    keys = [loader.construct_object(k, deep=deep) for k, _ in node.value]
    dups = [k for k, n in Counter(keys).items() if n > 1]
    if dups:
        raise ValueError(f"повторяющиеся ключи в YAML: {dups}")
    return yaml.SafeLoader.construct_mapping(loader, node, deep)


_StrictLoader.add_constructor(yaml.resolver.BaseResolver.DEFAULT_MAPPING_TAG, _construct_unique)


def _strict_load():
    with open(CONFIG, encoding="utf-8") as f:
        return yaml.load(f, Loader=_StrictLoader)


def test_yaml_has_unique_mapping_keys_and_required_sections():
    cfg = _strict_load()  # строгий загрузчик также запрещает повторные ключи верхнего уровня
    assert REQUIRED_SECTIONS <= cfg.keys()


def test_channel_ids_are_unique():
    cfg = _strict_load()
    ids = [ch["id"] for ch in cfg.get("channels") or []]
    duplicates = [channel_id for channel_id, count in Counter(ids).items() if count > 1]
    assert not duplicates, f"повторяющиеся id каналов: {duplicates}"
    assert ids.count("power") == 1, "канал power должен быть объявлен ровно один раз"


def test_no_duplicate_patterns():
    cfg = _strict_load()
    problems = []
    for section in ("whitelist", "geo", "blacklist", "ky_emergency"):
        counts = Counter(e["p"] for e in cfg.get(section) or [])
        problems += [f"{section}: {p!r} ×{n}" for p, n in counts.items() if n > 1]
    for ch in cfg.get("channels") or []:
        counts = Counter(t["p"] for t in ch["triggers"])
        problems += [f"channel {ch['id']}: {p!r} ×{n}" for p, n in counts.items() if n > 1]
    assert not problems, problems