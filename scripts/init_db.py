"""Явная инициализация БД схемы v1: python scripts/init_db.py [--db PATH] [--force]."""

from __future__ import annotations

import argparse
import sqlite3
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from arm_salon import config  # noqa: E402
from arm_salon.db.connection import check_ready, create_database  # noqa: E402
from arm_salon.domain.errors import AppError  # noqa: E402


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        description="Создать новую БД АРМ тату-салона (схема v1).",
    )
    parser.add_argument(
        "--db",
        default=str(config.DB_PATH),
        help="Путь к файлу БД (по умолчанию var/salon.db).",
    )
    parser.add_argument(
        "--force",
        action="store_true",
        help="Пересоздать существующий файл БД (удаляет старый файл).",
    )
    return parser


def main(argv: list[str] | None = None) -> int:
    args = build_parser().parse_args(argv)
    try:
        path = create_database(args.db, force=args.force)
        info = check_ready(path)
    except AppError as exc:
        print(f"ОШИБКА [{exc.code}]: {exc.message}", file=sys.stderr)
        return 1

    print(f"БД создана: {info['path']}")
    print(f"Python: {sys.version.split()[0]}")
    print(f"SQLite: {sqlite3.sqlite_version}")
    print(f"user_version: {info['user_version']}")
    print(f"foreign_keys: {info['foreign_keys']}")
    print(f"Таблиц (пользовательских): {len(info['tables'])}")
    for name in info["tables"]:
        print(f"  table: {name}")
    print("Представления: " + ", ".join(info["views"]))
    print("Индексы: " + ", ".join(info["indexes"]))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
