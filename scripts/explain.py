"""EXPLAIN QUERY PLAN для SQL-артефактов.

Запуск: python scripts/explain.py SQL-05 [--db PATH] [--set KEY=VALUE] ...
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
SCRIPT_DIR = Path(__file__).resolve().parent
if str(SCRIPT_DIR) not in sys.path:
    sys.path.insert(0, str(SCRIPT_DIR))

import run_sql as runner  # noqa: E402

from arm_salon import config  # noqa: E402
from arm_salon.db.connection import open_db  # noqa: E402
from arm_salon.db.sql_loader import SQL_IDS  # noqa: E402
from arm_salon.domain.errors import AppError  # noqa: E402


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description="EXPLAIN QUERY PLAN для SQL-01…SQL-12.")
    parser.add_argument("sql_id", choices=SQL_IDS)
    parser.add_argument("--db", default=str(config.DB_PATH))
    parser.add_argument(
        "--set",
        dest="overrides",
        action="append",
        default=[],
        metavar="KEY=VALUE",
    )
    parser.add_argument("--sort")
    parser.add_argument("--direction", choices=("asc", "desc"))
    return parser


def main(argv: list[str] | None = None) -> int:
    args = build_parser().parse_args(argv)
    try:
        with closing(open_db(args.db)) as conn:
            params = runner.prepare_params(
                args.sql_id,
                runner.apply_overrides(
                    runner.build_params(conn, args.sql_id), args.overrides
                ),
            )
            sql = runner.resolve_sql(args.sql_id, args.sort, args.direction)
            plan_sql = "EXPLAIN QUERY PLAN " + sql
            rows = conn.execute(plan_sql, params).fetchall()
    except AppError as exc:
        print(f"ОШИБКА [{exc.code}]: {exc.message}", file=sys.stderr)
        return 1
    except sqlite3.Error as exc:
        print(f"ОШИБКА SQLite: {exc}", file=sys.stderr)
        return 1

    print(f"EXPLAIN QUERY PLAN {args.sql_id}")
    print(
        "Параметры: "
        + ", ".join(f"{key}={params[key]!r}" for key in sorted(params))
    )
    for row in rows:
        print(f"id={row[0]} parent={row[1]} detail={row[3]}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
