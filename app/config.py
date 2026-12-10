"""Настройки приложения: переменные окружения + YAML-конфиги источников и точек погоды."""
from __future__ import annotations

import os
from dataclasses import dataclass, field
from functools import lru_cache
from pathlib import Path

import yaml

ROOT = Path(__file__).resolve().parent.parent


def _load_dotenv(path: Path) -> None:
    """Простая загрузка .env (KEY=VALUE) для локального запуска. Уже заданные переменные не трогаем."""
    if not path.exists():
        return
    for line in path.read_text(encoding="utf-8").splitlines():
        line = line.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        key, value = line.split("=", 1)
        os.environ.setdefault(key.strip(), value.strip().strip('"').strip("'"))


_load_dotenv(ROOT / ".env")


def _env_bool(name: str, default: bool) -> bool:
    val = os.getenv(name)
    if val is None:
        return default
    return val.strip().lower() in {"1", "true", "yes", "on"}


@dataclass
class Settings:
    data_dir: Path = field(default_factory=lambda: Path(os.getenv("DATA_DIR", ROOT / "data")))
    db_name: str = os.getenv("DB_NAME", "app.db")
    # Папка с файлом БД (в Docker — отдельный том, чтобы БД переживала пересборку)
    db_dir: Path | None = field(default_factory=lambda: Path(os.environ["DB_DIR"]) if os.getenv("DB_DIR") else None)
    config_dir: Path = field(default_factory=lambda: Path(os.getenv("CONFIG_DIR", ROOT / "config")))
    # Периодический сбор в фоне (на демо без интернета можно выключить)
    collect_enabled: bool = _env_bool("COLLECT_ENABLED", True)
    collect_interval_min: int = int(os.getenv("COLLECT_INTERVAL_MIN", "30"))
    # Скачивать полный текст статей по ссылке (trafilatura)
    fetch_fulltext: bool = _env_bool("FETCH_FULLTEXT", True)
    # При первом запуске с пустой БД загрузить снимок архива из data/seed
    auto_seed: bool = _env_bool("AUTO_SEED", True)
    http_timeout: int = int(os.getenv("HTTP_TIMEOUT", "20"))

    @property
    def db_path(self) -> Path:
        return (self.db_dir or self.data_dir) / self.db_name

    @property
    def seed_dir(self) -> Path:
        return self.data_dir / "seed"


settings = Settings()


@lru_cache(maxsize=None)
def load_yaml(name: str) -> dict:
    with open(settings.config_dir / name, encoding="utf-8") as f:
        return yaml.safe_load(f) or {}


def sources_config() -> dict:
    return load_yaml("sources.yaml")


def points_config() -> dict:
    return load_yaml("points.yaml")
