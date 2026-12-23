"""Пути и общие параметры приложения.

Каталог ``var`` создаётся только явными командами (инициализация БД, seed).
При импорте модуля файловая система не меняется.
"""

from __future__ import annotations

from pathlib import Path

PACKAGE_DIR = Path(__file__).resolve().parent
PROJECT_ROOT = PACKAGE_DIR.parent

VAR_DIR = PROJECT_ROOT / "var"
DB_PATH = VAR_DIR / "salon.db"
LOG_PATH = VAR_DIR / "app.log"

DB_DIR = PACKAGE_DIR / "db"
SCHEMA_PATH = DB_DIR / "schema.sql"
SQL_DIR = DB_DIR / "sql"

DB_USER_VERSION = 1
DEFAULT_DB_FILENAME = "salon.db"


def default_db_path() -> Path:
    """Путь к БД по умолчанию (файл может ещё не существовать)."""

    return DB_PATH
