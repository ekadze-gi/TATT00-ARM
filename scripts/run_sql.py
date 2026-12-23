"""Выполнение SQL-артефактов SQL-01…SQL-12.

Примеры:
    python scripts/run_sql.py SQL-01 --set search=Щукин
    python scripts/run_sql.py SQL-01 --sort price_kopecks --direction desc
    python scripts/run_sql.py SQL-10            # изменения откатываются
    python scripts/run_sql.py SQL-10 --commit   # изменения сохраняются

По умолчанию записывающие артефакты (SQL-10…SQL-12) выполняются в
транзакции с откатом, чтобы проверка не портила демо-БД.
"""

from __future__ import annotations

import argparse
import sqlite3
import sys
from contextlib import closing
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from arm_salon import config  # noqa: E402
from arm_salon.db.connection import open_db  # noqa: E402
from arm_salon.db.sql_loader import (  # noqa: E402
    SQL_IDS,
    escape_like,
    is_sortable,
    load_sql,
    render_order_by,
    validate_sql_id,
)
from arm_salon.domain.dates import add_minutes, to_iso  # noqa: E402
from arm_salon.domain.errors import AppError  # noqa: E402

WIDE_FROM = "0001-01-01T00:00:00"
WIDE_TO = "9999-12-31T23:59:59"
WRITE_IDS = frozenset({"SQL-10", "SQL-11", "SQL-12"})
_INT_PARAMS = frozenset(
    {
        "master_id",
        "record_id",
        "service_id",
        "client_id",
        "exclude_record_id",
        "limit",
        "only_debt",
    }
)


def _first_value(conn: sqlite3.Connection, sql: str, params: tuple[Any, ...] = ()) -> Any:
    row = conn.execute(sql, params).fetchone()
    return row[0] if row is not None else None


def _first_row(conn: sqlite3.Connection, sql: str) -> sqlite3.Row | None:
    return conn.execute(sql).fetchone()


def build_params(conn: sqlite3.Connection, sql_id: str) -> dict[str, Any]:
    """Тестовые параметры по умолчанию, вычисляемые из текущей БД."""

    validate_sql_id(sql_id)
    now = to_iso("2026-12-08T10:00:00")

    if sql_id == "SQL-01":
        return {
            "search": None,
            "status": None,
            "master_id": None,
            "date_from": None,
            "date_to": None,
            "only_debt": 0,
            "limit": None,
        }
    if sql_id == "SQL-02":
        return {"search": None}
    if sql_id == "SQL-03":
        record_id = _first_value(conn, "SELECT id FROM record ORDER BY id LIMIT 1")
        return {"record_id": int(record_id) if record_id is not None else 1}
    if sql_id == "SQL-04":
        service_id = _first_value(
            conn,
            "SELECT service_id FROM master_service ORDER BY master_id, service_id LIMIT 1",
        )
        return {"service_id": int(service_id) if service_id is not None else 1}
    if sql_id == "SQL-05":
        row = _first_row(
            conn,
            "SELECT master_id, planned_start FROM record "
            "WHERE status IN ('Запланирована', 'Подтверждена', 'В работе') "
            "ORDER BY master_id, planned_start LIMIT 1",
        )
        if row is not None:
            master_id = int(row["master_id"])
            range_start = str(row["planned_start"])
        else:
            master_id = int(_first_value(conn, "SELECT id FROM master ORDER BY id LIMIT 1") or 1)
            range_start = "2027-01-01T00:00:00"
        return {
            "master_id": master_id,
            "range_start": range_start,
            "range_end": add_minutes(range_start, 1440),
            "exclude_record_id": None,
        }
    if sql_id in {"SQL-06", "SQL-07"}:
        return {"date_from": WIDE_FROM, "date_to": WIDE_TO}
    if sql_id == "SQL-08":
        return {}
    if sql_id == "SQL-09":
        return {}
    if sql_id == "SQL-10":
        pair = _first_row(
            conn,
            "SELECT ms.master_id, ms.service_id FROM master_service AS ms "
            "JOIN master AS m ON m.id = ms.master_id "
            "JOIN service AS s ON s.id = ms.service_id "
            "WHERE m.is_active = 1 AND s.is_active = 1 "
            "ORDER BY ms.master_id, ms.service_id LIMIT 1",
        )
        master_id = int(pair["master_id"]) if pair is not None else 1
        service_id = int(pair["service_id"]) if pair is not None else 1
        client_id = int(_first_value(conn, "SELECT id FROM client ORDER BY id LIMIT 1") or 1)
        return {
            "client_id": client_id,
            "master_id": master_id,
            "service_id": service_id,
            "planned_start": "2027-06-01T10:00:00",
            "comment": "Демонстрационный вызов SQL-10",
            "now": now,
        }
    if sql_id == "SQL-11":
        row = _first_row(
            conn,
            "SELECT id, status FROM record WHERE status = 'Запланирована' "
            "ORDER BY id LIMIT 1",
        )
        if row is not None:
            record_id = int(row["id"])
            expected = str(row["status"])
        else:
            first = _first_value(conn, "SELECT id FROM record ORDER BY id LIMIT 1")
            record_id = int(first) if first is not None else 1
            expected = "Запланирована"
        return {
            "record_id": record_id,
            "expected_status": expected,
            "to_status": "Подтверждена",
            "actual_start": None,
            "actual_end": None,
            "now": now,
        }
    if sql_id == "SQL-12":
        record_id = _first_value(
            conn,
            "SELECT r.id FROM record AS r "
            "WHERE r.status = 'Запланирована' "
            "AND NOT EXISTS (SELECT 1 FROM payment AS p WHERE p.record_id = r.id) "
            "AND NOT EXISTS (SELECT 1 FROM material_expense AS me WHERE me.record_id = r.id) "
            "AND NOT EXISTS (SELECT 1 FROM record_history AS h WHERE h.record_id = r.id) "
            "ORDER BY r.id LIMIT 1",
        )
        return {"record_id": int(record_id) if record_id is not None else 1}
    raise AppError("VALIDATION", f"Нет параметров по умолчанию для {sql_id}.")


def _parse_bool(value: str) -> int:
    lowered = value.strip().lower()
    if lowered in {"1", "true", "yes", "да"}:
        return 1
    if lowered in {"0", "false", "no", "нет"}:
        return 0
    raise AppError("VALIDATION", f"Ожидается 0/1, получено {value!r}.")


def apply_overrides(
    defaults: dict[str, Any], overrides: list[str]
) -> dict[str, Any]:
    result = dict(defaults)
    for item in overrides:
        if "=" not in item:
            raise AppError("VALIDATION", f"Ожидается KEY=VALUE, получено {item!r}.")
        key, raw = item.split("=", 1)
        key = key.strip()
        if key not in result:
            raise AppError(
                "VALIDATION",
                f"Неизвестный параметр {key!r}; допустимы: {', '.join(sorted(result))}.",
            )
        if key == "only_debt":
            result[key] = _parse_bool(raw)
        elif key in _INT_PARAMS:
            if raw.strip().lower() in {"null", "none", ""}:
                result[key] = None
            else:
                try:
                    result[key] = int(raw)
                except ValueError as exc:
                    raise AppError(
                        "VALIDATION", f"Параметр {key} должен быть целым числом."
                    ) from exc
        else:
            result[key] = None if raw.strip().lower() in {"null", "none"} else raw
    return result


def prepare_params(sql_id: str, params: dict[str, Any]) -> dict[str, Any]:
    """Готовит параметры CLI: поиск превращается в экранированный LIKE-шаблон."""

    result = dict(params)
    if sql_id in {"SQL-01", "SQL-02"}:
        result["search"] = escape_like(result.get("search"))
    return result


def resolve_sql(
    sql_id: str, sort: str | None, direction: str | None
) -> str:
    sql = load_sql(sql_id)
    if is_sortable(sql_id):
        sql = render_order_by(sql, sql_id, sort, direction)
    elif sort is not None or direction is not None:
        raise AppError("VALIDATION", f"Для {sql_id} сортировка не поддерживается.")
    return sql


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description="Выполнить SQL-артефакт SQL-01…SQL-12.")
    parser.add_argument("sql_id", choices=SQL_IDS, help="Идентификатор артефакта.")
    parser.add_argument(
        "--db",
        default=str(config.DB_PATH),
        help="Путь к БД (по умолчанию var/salon.db).",
    )
    parser.add_argument(
        "--set",
        dest="overrides",
        action="append",
        default=[],
        metavar="KEY=VALUE",
        help="Переопределить параметр (можно несколько раз).",
    )
    parser.add_argument("--sort", help="Ключ сортировки из белого списка (SQL-01/02).")
    parser.add_argument("--direction", choices=("asc", "desc"), help="Направление сортировки.")
    parser.add_argument(
        "--commit",
        action="store_true",
        help="Сохранить изменения для SQL-10…SQL-12 (по умолчанию откат).",
    )
    return parser


def _format_cell(value: Any) -> str:
    if value is None:
        return "NULL"
    return str(value)


def print_result(sql_id: str, params: dict[str, Any], columns: list[str], rows: list[Any]) -> None:
    print(f"SQL: {sql_id}")
    print(
        "Параметры: "
        + ", ".join(f"{key}={params[key]!r}" for key in sorted(params))
    )
    print(f"Строк: {len(rows)}")
    if columns:
        print(" | ".join(columns))
    for row in rows:
        print(" | ".join(_format_cell(value) for value in row))


def main(argv: list[str] | None = None) -> int:
    args = build_parser().parse_args(argv)
    try:
        with closing(open_db(args.db)) as conn:
            params = prepare_params(
                args.sql_id,
                apply_overrides(build_params(conn, args.sql_id), args.overrides),
            )
            sql = resolve_sql(args.sql_id, args.sort, args.direction)
            if args.sql_id in WRITE_IDS:
                conn.execute("BEGIN IMMEDIATE")
                try:
                    cursor = conn.execute(sql, params)
                    rows = cursor.fetchall()
                    columns = [description[0] for description in cursor.description or []]
                    if args.commit:
                        conn.execute("COMMIT")
                    else:
                        conn.execute("ROLLBACK")
                except BaseException:
                    try:
                        conn.execute("ROLLBACK")
                    except sqlite3.Error:
                        pass
                    raise
                if not args.commit:
                    print("Изменения откатаны (используйте --commit для сохранения).")
            else:
                cursor = conn.execute(sql, params)
                rows = cursor.fetchall()
                columns = [description[0] for description in cursor.description or []]
    except AppError as exc:
        print(f"ОШИБКА [{exc.code}]: {exc.message}", file=sys.stderr)
        return 1
    except sqlite3.Error as exc:
        print(f"ОШИБКА SQLite: {exc}", file=sys.stderr)
        return 1
    print_result(args.sql_id, params, columns, rows)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
