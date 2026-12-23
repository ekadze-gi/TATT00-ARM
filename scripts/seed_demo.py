"""Явное наполнение БД детерминированными демо-данными.

Запуск: python scripts/seed_demo.py [--db PATH]
Повторный запуск на непустой БД отклоняется без изменений.
"""

from __future__ import annotations

import argparse
import sqlite3
import sys
from contextlib import closing
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from arm_salon import config  # noqa: E402
from arm_salon.db.connection import check_ready, integrity_report, open_db  # noqa: E402
from arm_salon.db.seed_demo import seed_demo  # noqa: E402
from arm_salon.domain.errors import AppError, ErrorCode  # noqa: E402


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description="Наполнить БД демо-данными (один раз).")
    parser.add_argument(
        "--db",
        default=str(config.DB_PATH),
        help="Путь к существующей БД схемы v1 (по умолчанию var/salon.db).",
    )
    return parser


def main(argv: list[str] | None = None) -> int:
    args = build_parser().parse_args(argv)
    path = Path(args.db)
    try:
        check_ready(path)
        with closing(open_db(path)) as conn:
            summary = seed_demo(conn)
            integrity, fk_rows = integrity_report(conn)
            counts = conn.execute(
                "SELECT status, COUNT(*) FROM record GROUP BY status ORDER BY status"
            ).fetchall()
            control = conn.execute(
                "SELECT client_name, service_name, master_short_name AS master_name "
                "FROM v_record_card "
                "WHERE client_name = ? AND service_name = ? AND master_short_name = ?",
                ("Пётр Щукин", "Тату-реализм", "Ёлкин"),
            ).fetchall()
    except AppError as exc:
        if exc.code == ErrorCode.VALIDATION:
            print(f"ОТКАЗ: {exc.message}", file=sys.stderr)
            return 2
        print(f"ОШИБКА [{exc.code}]: {exc.message}", file=sys.stderr)
        return 1
    except sqlite3.Error as exc:
        print(f"ОШИБКА SQLite: {exc}", file=sys.stderr)
        return 1

    print(f"БД: {path}")
    print(f"Записей: {summary['records']}")
    print("Статусы:")
    for status, count in counts:
        print(f"  {status}: {count}")
    print(f"Клиентов: {summary['clients']}")
    print(f"Мастеров: {summary['masters']}")
    print(f"Услуг: {summary['services']}")
    print(f"Материалов: {summary['materials']}")
    print(f"Расходов материалов: {summary['expenses']}")
    if control:
        for row in control:
            print(f"Контрольная строка: {row['client_name']} — «{row['service_name']}» — {row['master_name']}")
    else:
        print("ОШИБКА: контрольная строка не найдена", file=sys.stderr)
        return 1
    print(f"PRAGMA integrity_check: {integrity}")
    print(f"PRAGMA foreign_key_check: {len(fk_rows)} нарушений")
    if integrity != "ok" or fk_rows:
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
