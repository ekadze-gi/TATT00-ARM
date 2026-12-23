"""Загрузка SQL-артефактов SQL-01…SQL-12 и белый список сортировок."""

from __future__ import annotations

import re
from pathlib import Path

from arm_salon import config
from arm_salon.domain.errors import validation_error

SQL_IDS: tuple[str, ...] = tuple(f"SQL-{number:02d}" for number in range(1, 13))
_SQL_ID_RE = re.compile(r"^SQL-(0[1-9]|1[0-2])$")
_ORDER_MARKER = "-- {{order_by}}"

# Колонки, которые разрешено подставлять в ORDER BY. Только значения этого
# словаря попадают в SQL; пользовательская строка целиком не подставляется.
SORT_WHITELISTS: dict[str, dict[str, str]] = {
    "SQL-01": {
        "record_id": "record_id",
        "planned_start": "planned_start",
        "planned_end": "planned_end",
        "client_name": "client_name",
        "client_full_name": "client_full_name",
        "master_name": "master_name",
        "service_name": "service_name",
        "status": "status",
        "price_kopecks": "price_kopecks",
        "debt_kopecks": "debt_kopecks",
        "created_at": "created_at",
    },
    "SQL-02": {
        "client_id": "cl.client_id",
        "full_name": "full_name",
        "display_name": "display_name",
        "phone": "phone",
        "record_count": "record_count",
        "debt_kopecks": "debt_kopecks",
    },
}

DEFAULT_SORTS: dict[str, str] = {
    "SQL-01": "planned_start",
    "SQL-02": "full_name",
}

_TIE_BREAKERS: dict[str, str] = {
    "SQL-01": "record_id",
    "SQL-02": "cl.client_id",
}


def validate_sql_id(sql_id: str) -> str:
    if not isinstance(sql_id, str) or not _SQL_ID_RE.match(sql_id):
        raise validation_error(f"Неизвестный SQL-артефакт: {sql_id!r}. Ожидается SQL-01…SQL-12.")
    return sql_id


def sql_path(sql_id: str) -> Path:
    validate_sql_id(sql_id)
    return config.SQL_DIR / f"{sql_id}.sql"


def load_sql(sql_id: str) -> str:
    path = sql_path(sql_id)
    if not path.exists():
        raise validation_error(f"Файл SQL-артефакта не найден: {path}.")
    text = path.read_text(encoding="utf-8-sig").strip()
    if not text:
        raise validation_error(f"Файл SQL-артефакта пуст: {path}.")
    return text


def is_sortable(sql_id: str) -> bool:
    return sql_id in SORT_WHITELISTS


def allowed_sorts(sql_id: str) -> tuple[str, ...]:
    if not is_sortable(sql_id):
        return ()
    return tuple(SORT_WHITELISTS[sql_id])


def render_order_by(
    sql: str,
    sql_id: str,
    sort: str | None = None,
    direction: str | None = None,
) -> str:
    """Подставляет ORDER BY только из белого списка.

    Маркер ``-- {{order_by}}`` заменяется на ``ORDER BY <колонка> <направление>``.
    Имя колонки берётся из словаря, а не из пользовательского ввода.
    """

    if not is_sortable(sql_id):
        if sort is not None or direction is not None:
            raise validation_error(f"Для {sql_id} сортировка не поддерживается.")
        return sql

    if sort is None:
        sort = DEFAULT_SORTS[sql_id]
    if sort not in SORT_WHITELISTS[sql_id]:
        raise validation_error(
            f"Недопустимая сортировка {sort!r}; разрешены: "
            + ", ".join(sorted(SORT_WHITELISTS[sql_id]))
            + "."
        )
    direction_value = (direction or "asc").lower()
    if direction_value not in {"asc", "desc"}:
        raise validation_error("Направление сортировки должно быть asc или desc.")

    column = SORT_WHITELISTS[sql_id][sort]
    tie = _TIE_BREAKERS.get(sql_id)
    clause = f"ORDER BY {column} {direction_value.upper()}"
    if tie and tie != column:
        clause += f", {tie} ASC"

    if _ORDER_MARKER not in sql:
        raise validation_error(f"В {sql_id} отсутствует маркер сортировки {_ORDER_MARKER}.")
    return sql.replace(_ORDER_MARKER, clause)


def escape_like(value: str | None) -> str | None:
    """Экранирует метасимволы LIKE; возвращает шаблон %...%."""

    if value is None:
        return None
    if not isinstance(value, str):
        raise validation_error("Поисковая строка должна быть строкой.")
    escaped = value.replace("\\", "\\\\").replace("%", "\\%").replace("_", "\\_")
    return f"%{escaped}%"
