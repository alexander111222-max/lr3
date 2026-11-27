"""Конфигурация приложения (config.ini; путь можно переопределить переменной HOTEL_CONFIG)."""
import configparser
import os
from functools import lru_cache
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent


@lru_cache(maxsize=1)
def get_config() -> configparser.ConfigParser:
    cfg = configparser.ConfigParser(interpolation=None)
    path = Path(os.environ.get("HOTEL_CONFIG") or ROOT / "config.ini")
    if not path.exists():
        raise RuntimeError(f"Не найден файл конфигурации {path}. Скопируйте config.example.ini в config.ini")
    cfg.read(path, encoding="utf-8")
    return cfg


def debug_enabled() -> bool:
    try:
        return get_config().getboolean("app", "debug", fallback=False)
    except RuntimeError:
        return False
