"""Детерминированные демо-данные (A5, срез 1).

Данные вставляются прямыми параметризованными INSERT в одной транзакции
``BEGIN IMMEDIATE``. Это исторические данные: сервисное правило
``PLANNED_IN_PAST`` относится к созданию новых записей через UI и здесь не
нарушается — просроченные записи существуют как факт истории.

Повторный запуск на непустой БД отклоняется на уровне скрипта/функции.
"""

from __future__ import annotations

import sqlite3
from typing import Any

from arm_salon.domain.dates import add_days, add_minutes
from arm_salon.domain.enums import RecordStatus
from arm_salon.domain.errors import AppError, ErrorCode
from arm_salon.domain.money import material_cost_kopecks

from .connection import transaction

CATALOG_CREATED_AT = "2025-12-01T09:00:00"
CONFIRM_CUTOFF = "2026-12-01T10:00:00"

PLANNED = RecordStatus.PLANNED.value
CONFIRMED = RecordStatus.CONFIRMED.value
IN_PROGRESS = RecordStatus.IN_PROGRESS.value
COMPLETED = RecordStatus.COMPLETED.value
CANCELLED = RecordStatus.CANCELLED.value
NO_SHOW = RecordStatus.NO_SHOW.value

# (id, фамилия, имя, отчество, телефон, специализация, активен)
MASTERS: tuple[tuple[Any, ...], ...] = (
    (1, "Ёлкин", "Артём", "Викторович", "+7 (900) 100-00-01", "Реализм", 1),
    (2, "Соколова", "Мария", "Игоревна", "+7 (900) 100-00-02", "Олдскул", 1),
    (3, "Громов", "Илья", "Сергеевич", "+7 (900) 100-00-03", "Минимализм", 1),
    (4, "Лебедева", "Анна", "Павловна", "+7 (900) 100-00-04", "Графика", 1),
    (5, "Морозов", "Денис", "Олегович", None, "Пирсинг", 0),
)

# (id, название, цена в копейках, длительность, описание, активна)
SERVICES: tuple[tuple[Any, ...], ...] = (
    (1, "Тату-реализм", 1_800_000, 240, "Реалистичная татуировка", 1),
    (2, "Тату-олдскул", 1_200_000, 180, "Классический олдскул", 1),
    (3, "Тату-минимализм", 800_000, 120, "Тонкие линии и минимализм", 1),
    (4, "Перекрытие", 2_500_000, 300, "Перекрытие старой работы", 1),
    (5, "Коррекция", 500_000, 60, "Коррекция существующей татуировки", 1),
    (6, "Консультация", 123_456, 30, "Эскиз и консультация (1 234,56 ₽)", 1),
    (7, "Пирсинг", 300_000, 30, "Пирсинг (услуга неактивна)", 0),
)

# (id, фамилия, имя, отчество, телефон, комментарий)
CLIENTS: tuple[tuple[Any, ...], ...] = (
    (1, "Щукин", "Пётр", "Андреевич", "+7 (999) 123-45-67", "Контрольный клиент демо-данных"),
    (2, "Иванова", "Анна", "Сергеевна", "+7 (900) 200-00-02", None),
    (3, "Смирнов", "Дмитрий", "Олегович", "+7 (900) 200-00-03", None),
    (4, "Кузнецова", "Елена", "Викторовна", "+7 (900) 200-00-04", None),
    (5, "Попов", "Максим", "Игоревич", "+7 (900) 200-00-05", None),
    (6, "Васильева", "Ольга", "Дмитриевна", "+7 (900) 200-00-06", None),
    (7, "Соколов", "Артём", "Николаевич", "+7 (900) 200-00-07", None),
    (8, "Михайлова", "Наталья", "Павловна", "+7 (900) 200-00-08", None),
    (9, "Новиков", "Сергей", "Андреевич", "+7 (900) 200-00-09", None),
    (10, "Фёдорова", "Ирина", "Алексеевна", "+7 (900) 200-00-10", None),
    (11, "Морозов", "Алексей", "Владимирович", "+7 (900) 200-00-11", None),
    (12, "Волкова", "Татьяна", "Михайловна", "+7 (900) 200-00-12", None),
    (13, "Алексеев", "Роман", "Петрович", "+7 (900) 200-00-13", None),
    (14, "Лебедева", "Марина", "Юрьевна", "+7 (900) 200-00-14", None),
    (15, "Семёнов", "Павел", "Денисович", "+7 (900) 200-00-15", None),
    (16, "Егорова", "Ксения", "Романовна", "+7 (900) 200-00-16", None),
    (17, "Павлов", "Никита", "Сергеевич", "+7 (900) 200-00-17", None),
    (18, "Козлова", "Виктория", "Андреевна", "+7 (900) 200-00-18", None),
    (19, "Степанов", "Илья", "Максимович", "+7 (900) 200-00-19", None),
    (20, "Николаева", "Дарья", "Ильинична", "+7 (900) 200-00-20", None),
    (21, "Орлов", "Кирилл", "Александрович", "+7 (900) 200-00-21", None),
    (22, "Зайцева", "Полина", "Валерьевна", "+7 (900) 200-00-22", None),
    (23, "О'Коннор", "Джон", None, "+7 (900) 200-00-23", "Апостроф в фамилии; связь только эскизом"),
    (24, "Титова", "Алиса", "Дмитриевна", "+7 (900) 200-00-24", "Клиент без записей"),
    (25, "Соловьёв", "Матвей", "Ильич", "+7 (900) 200-00-25", "Клиент без записей"),
)

# (id, название, единица, остаток в тысячных, цена за единицу, активен)
MATERIALS: tuple[tuple[Any, ...], ...] = (
    (1, "Краска чёрная", "мл", 473_500, 850, 1),
    (2, "Краска цветная", "мл", 282_000, 1_250, 1),
    (3, "Игла", "шт", 190_000, 15_000, 1),
    (4, "Расходный набор", "шт", 46_000, 40_000, 1),
    (5, "Плёнка защитная", "м", 94_000, 3_000, 1),
    (6, "Антисептик", "мл", 100_000, 500, 1),
    (7, "Пигмент белый", "мл", 0, 2_000, 1),
)

# (master_id, service_id)
MASTER_SERVICES: tuple[tuple[int, int], ...] = (
    (1, 1),
    (1, 4),
    (1, 5),
    (1, 6),
    (2, 2),
    (2, 5),
    (2, 6),
    (3, 3),
    (3, 5),
    (3, 6),
    (4, 4),
    (4, 2),
    (4, 6),
)

# (id, client_id, title, description)
SKETCHES: tuple[tuple[Any, ...], ...] = (
    (1, 1, "Дракон на предплечье", "Чёрно-серый реализм"),
    (2, 4, "Ласточка на ключице", None),
    (3, 22, "Геометрический орнамент", "Тонкие линии"),
    (4, 23, "Кельтский узел", "У клиента нет записей"),
)

# (id, client_id, master_id, service_id, planned_start, status,
#  paid_kopecks, refund_kopecks, comment)
RECORDS: tuple[tuple[Any, ...], ...] = (
    (1, 1, 1, 1, "2026-08-15T12:00:00", COMPLETED, 1_800_000, 0, "Контрольная строка демо-данных"),
    (2, 2, 1, 1, "2026-01-20T10:00:00", COMPLETED, 1_800_000, 0, None),
    (3, 3, 1, 4, "2026-02-10T11:00:00", COMPLETED, 2_500_000, 0, None),
    (4, 4, 2, 2, "2026-02-14T15:00:00", COMPLETED, 1_200_000, 0, None),
    (5, 5, 2, 2, "2026-03-03T12:00:00", COMPLETED, 300_000, 0, "Частичная оплата, долг"),
    (6, 6, 3, 3, "2026-03-12T09:30:00", COMPLETED, 800_000, 0, None),
    (7, 7, 3, 3, "2026-03-18T18:00:00", COMPLETED, 200_000, 0, "Частичная оплата, долг"),
    (8, 8, 4, 4, "2026-04-02T10:00:00", COMPLETED, 2_500_000, 0, None),
    (9, 9, 4, 2, "2026-04-11T14:00:00", COMPLETED, 1_200_000, 0, None),
    (10, 10, 1, 5, "2026-04-20T16:00:00", COMPLETED, 500_000, 0, None),
    (11, 11, 1, 6, "2026-04-20T17:00:00", COMPLETED, 123_456, 0, None),
    (12, 12, 3, 5, "2026-05-05T11:00:00", COMPLETED, 500_000, 0, None),
    (13, 13, 2, 6, "2026-05-12T10:00:00", COMPLETED, 123_456, 0, None),
    (14, 14, 1, 1, "2026-05-20T09:00:00", COMPLETED, 1_000_000, 0, "Частичная оплата, долг"),
    (15, 15, 2, 2, "2026-05-31T23:59:00", COMPLETED, 1_200_000, 0, "Запись в 23:59, переход через полночь"),
    (16, 16, 3, 3, "2026-06-09T12:00:00", COMPLETED, 800_000, 0, None),
    (17, 17, 4, 4, "2026-06-21T10:00:00", COMPLETED, 500_000, 0, "Частичная оплата, долг"),
    (18, 18, 1, 4, "2026-07-04T11:00:00", COMPLETED, 2_500_000, 0, None),
    (19, 19, 2, 5, "2026-07-12T17:00:00", COMPLETED, 500_000, 0, None),
    (20, 20, 3, 3, "2026-07-18T23:30:00", COMPLETED, 800_000, 0, "Переход через полночь 23:30 + 120 минут"),
    (21, 21, 4, 2, "2026-08-01T12:00:00", COMPLETED, 600_000, 0, "Частичная оплата, долг"),
    (22, 22, 1, 1, "2026-08-22T10:00:00", COMPLETED, 1_800_000, 0, None),
    (23, 2, 3, 6, "2026-09-02T13:00:00", COMPLETED, 123_456, 0, None),
    (24, 4, 4, 4, "2026-09-15T09:00:00", COMPLETED, 1_000_000, 0, "Частичная оплата, долг"),
    (25, 6, 1, 5, "2026-09-28T15:00:00", COMPLETED, 500_000, 0, None),
    (26, 8, 2, 2, "2026-10-06T11:00:00", COMPLETED, 1_200_000, 0, None),
    (27, 9, 1, 1, "2026-02-05T10:00:00", CANCELLED, 500_000, 500_000, "Отмена с возвратом"),
    (28, 10, 2, 2, "2026-03-01T12:00:00", CANCELLED, 500_000, 500_000, "Отмена с возвратом"),
    (29, 11, 3, 3, "2026-04-09T09:00:00", CANCELLED, 0, 0, None),
    (30, 12, 4, 4, "2026-05-16T10:00:00", CANCELLED, 1_000_000, 1_000_000, "Отмена с возвратом"),
    (31, 13, 1, 1, "2026-06-14T11:00:00", CANCELLED, 0, 0, None),
    (32, 14, 2, 5, "2026-07-22T16:00:00", CANCELLED, 0, 0, None),
    (33, 15, 3, 6, "2026-09-11T12:00:00", CANCELLED, 123_456, 123_456, "Отмена с возвратом"),
    (34, 16, 4, 2, "2026-11-02T10:00:00", CANCELLED, 0, 0, None),
    (35, 17, 1, 4, "2026-03-07T10:00:00", NO_SHOW, 0, 0, None),
    (36, 18, 2, 2, "2026-04-25T12:00:00", NO_SHOW, 0, 0, None),
    (37, 19, 3, 3, "2026-06-02T09:00:00", NO_SHOW, 0, 0, None),
    (38, 20, 4, 4, "2026-10-17T10:00:00", NO_SHOW, 0, 0, None),
    (39, 21, 1, 1, "2026-11-10T10:00:00", PLANNED, 0, 0, "Просроченная плановая"),
    (40, 22, 2, 2, "2026-11-20T12:00:00", PLANNED, 0, 0, "Просроченная плановая"),
    (41, 1, 3, 3, "2026-12-01T09:00:00", PLANNED, 150_000, 0, "Просроченная, есть предоплата"),
    (42, 3, 4, 4, "2026-12-05T10:00:00", CONFIRMED, 500_000, 0, "Просроченная подтверждённая"),
    (43, 4, 1, 1, "2027-01-15T12:00:00", PLANNED, 0, 0, None),
    (44, 5, 1, 4, "2027-01-22T10:00:00", PLANNED, 0, 0, None),
    (45, 6, 2, 2, "2027-02-05T15:00:00", PLANNED, 500_000, 0, "Предоплата"),
    (46, 7, 3, 3, "2027-02-19T11:00:00", PLANNED, 0, 0, None),
    (47, 8, 4, 4, "2027-03-06T10:00:00", PLANNED, 0, 0, None),
    (48, 9, 1, 1, "2027-03-20T12:00:00", PLANNED, 0, 0, None),
    (49, 10, 2, 2, "2027-04-03T14:00:00", PLANNED, 0, 0, None),
    (50, 12, 1, 1, "2027-01-29T10:00:00", CONFIRMED, 500_000, 0, "Предоплата"),
    (51, 13, 2, 2, "2027-02-12T12:00:00", CONFIRMED, 0, 0, None),
    (52, 14, 3, 3, "2027-02-26T09:00:00", CONFIRMED, 300_000, 0, "Предоплата"),
    (53, 15, 4, 4, "2027-03-12T10:00:00", CONFIRMED, 0, 0, None),
    (54, 16, 1, 5, "2027-03-27T16:00:00", CONFIRMED, 0, 0, None),
    (55, 17, 1, 1, "2026-12-08T09:00:00", IN_PROGRESS, 500_000, 0, "В работе, предоплата"),
    (56, 18, 2, 2, "2026-11-30T12:00:00", IN_PROGRESS, 0, 0, "В работе"),
)

# (record_id, material_id, quantity_thousandths)
EXPENSES: tuple[tuple[int, int, int], ...] = (
    (1, 1, 3_500),
    (1, 3, 2_000),
    (3, 2, 5_000),
    (3, 4, 1_000),
    (8, 1, 7_000),
    (8, 5, 2_000),
    (9, 2, 3_000),
    (9, 5, 1_000),
    (10, 1, 1_000),
    (10, 3, 1_000),
    (14, 1, 4_000),
    (14, 3, 3_000),
    (18, 2, 6_000),
    (18, 4, 2_000),
    (20, 1, 8_000),
    (20, 3, 4_000),
    (22, 1, 3_000),
    (22, 4, 1_000),
    (26, 2, 4_000),
    (26, 5, 3_000),
)

EXPECTED_STATUS_COUNTS = {
    COMPLETED: 26,
    CANCELLED: 8,
    NO_SHOW: 4,
    PLANNED: 10,
    CONFIRMED: 6,
    IN_PROGRESS: 2,
}


def _service_map() -> dict[int, tuple[int, int]]:
    return {row[0]: (row[2], row[3]) for row in SERVICES}


def _material_map() -> dict[int, int]:
    return {row[0]: row[4] for row in MATERIALS}


def _assert_empty(conn: sqlite3.Connection) -> None:
    total = 0
    for table in ("client", "master", "service", "material", "record"):
        total += int(conn.execute(f"SELECT COUNT(*) FROM {table}").fetchone()[0])
    if total:
        raise AppError(
            ErrorCode.VALIDATION,
            "Демо-данные уже загружены; повторное наполнение отменено.",
            {"existing_rows": total},
        )


def _insert_history(
    conn: sqlite3.Connection,
    record_id: int,
    from_status: str,
    to_status: str,
    changed_at: str,
    comment: str | None,
) -> None:
    conn.execute(
        "INSERT INTO record_history "
        "(record_id, from_status, to_status, changed_at, comment) "
        "VALUES (?, ?, ?, ?, ?)",
        (record_id, from_status, to_status, changed_at, comment),
    )


def seed_demo(conn: sqlite3.Connection) -> dict[str, Any]:
    """Наполняет пустую БД демо-данными. Возвращает сводку."""

    conn.execute("PRAGMA foreign_keys = ON")
    _assert_empty(conn)
    services = _service_map()
    material_costs = _material_map()
    record_completed_at: dict[int, str] = {}

    with transaction(conn):
        conn.executemany(
            "INSERT INTO master "
            "(id, last_name, first_name, middle_name, phone, specialization, is_active, created_at) "
            "VALUES (?, ?, ?, ?, ?, ?, ?, ?)",
            [row + (CATALOG_CREATED_AT,) for row in MASTERS],
        )
        conn.executemany(
            "INSERT INTO service "
            "(id, name, price_kopecks, duration_minutes, description, is_active, created_at) "
            "VALUES (?, ?, ?, ?, ?, ?, ?)",
            [row + (CATALOG_CREATED_AT,) for row in SERVICES],
        )
        conn.executemany(
            "INSERT INTO client "
            "(id, last_name, first_name, middle_name, phone, comment, created_at) "
            "VALUES (?, ?, ?, ?, ?, ?, ?)",
            [row + (CATALOG_CREATED_AT,) for row in CLIENTS],
        )
        conn.executemany(
            "INSERT INTO material "
            "(id, name, unit, stock_thousandths, cost_per_unit_kopecks, is_active, created_at) "
            "VALUES (?, ?, ?, ?, ?, ?, ?)",
            [row + (CATALOG_CREATED_AT,) for row in MATERIALS],
        )
        conn.executemany(
            "INSERT INTO master_service (master_id, service_id) VALUES (?, ?)",
            MASTER_SERVICES,
        )
        conn.executemany(
            "INSERT INTO sketch (id, client_id, title, description, created_at) "
            "VALUES (?, ?, ?, ?, ?)",
            [row + (CATALOG_CREATED_AT,) for row in SKETCHES],
        )

        for (
            record_id,
            client_id,
            master_id,
            service_id,
            planned_start,
            status,
            paid_kopecks,
            refund_kopecks,
            comment,
        ) in RECORDS:
            duration = services[service_id][1]
            price = services[service_id][0]
            planned_end = add_minutes(planned_start, duration)
            created_at = CATALOG_CREATED_AT

            actual_start: str | None = None
            actual_end: str | None = None
            if status in (IN_PROGRESS, COMPLETED):
                actual_start = add_minutes(planned_start, 5)
                if status == COMPLETED:
                    actual_end = add_minutes(actual_start, duration)
                    record_completed_at[record_id] = actual_end

            updated_at = created_at
            conn.execute(
                "INSERT INTO record "
                "(id, client_id, master_id, service_id, planned_start, planned_end, "
                " actual_start, actual_end, status, price_kopecks, duration_minutes, "
                " comment, created_at, updated_at) "
                "VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
                (
                    record_id,
                    client_id,
                    master_id,
                    service_id,
                    planned_start,
                    planned_end,
                    actual_start,
                    actual_end,
                    status,
                    price,
                    duration,
                    comment,
                    created_at,
                    updated_at,
                ),
            )

            confirmed_at = min(add_days(planned_start, -3), CONFIRM_CUTOFF)
            if status == CONFIRMED:
                _insert_history(conn, record_id, PLANNED, CONFIRMED, confirmed_at, None)
                updated_at = confirmed_at
            elif status == IN_PROGRESS:
                _insert_history(conn, record_id, PLANNED, CONFIRMED, confirmed_at, None)
                _insert_history(conn, record_id, CONFIRMED, IN_PROGRESS, str(actual_start), None)
                updated_at = str(actual_start)
            elif status == COMPLETED:
                _insert_history(conn, record_id, PLANNED, CONFIRMED, confirmed_at, None)
                _insert_history(conn, record_id, CONFIRMED, IN_PROGRESS, str(actual_start), None)
                _insert_history(conn, record_id, IN_PROGRESS, COMPLETED, str(actual_end), None)
                updated_at = str(actual_end)
            elif status == CANCELLED:
                cancelled_at = add_days(planned_start, -2)
                _insert_history(conn, record_id, PLANNED, CANCELLED, cancelled_at, "Отмена записи")
                updated_at = cancelled_at
            elif status == NO_SHOW:
                no_show_at = add_minutes(planned_start, 20)
                _insert_history(conn, record_id, PLANNED, CONFIRMED, confirmed_at, None)
                _insert_history(conn, record_id, CONFIRMED, NO_SHOW, no_show_at, "Клиент не пришёл")
                updated_at = no_show_at

            conn.execute(
                "UPDATE record SET updated_at = ? WHERE id = ?",
                (updated_at, record_id),
            )

            if paid_kopecks > 0:
                if status == COMPLETED:
                    payment_at = add_days(planned_start, -1)
                elif status == CANCELLED:
                    payment_at = add_days(planned_start, -4)
                else:
                    payment_at = min(add_days(planned_start, -2), CONFIRM_CUTOFF)
                conn.execute(
                    "INSERT INTO payment "
                    "(record_id, kind, amount_kopecks, paid_at, comment, created_at) "
                    "VALUES (?, 'payment', ?, ?, ?, ?)",
                    (
                        record_id,
                        paid_kopecks,
                        payment_at,
                        "Оплата по записи",
                        payment_at,
                    ),
                )
            if refund_kopecks > 0:
                refund_at = add_days(planned_start, -2)
                conn.execute(
                    "INSERT INTO payment "
                    "(record_id, kind, amount_kopecks, paid_at, comment, created_at) "
                    "VALUES (?, 'refund', ?, ?, ?, ?)",
                    (
                        record_id,
                        refund_kopecks,
                        refund_at,
                        "Возврат при отмене",
                        refund_at,
                    ),
                )

        for record_id, material_id, quantity in EXPENSES:
            unit_cost = material_costs[material_id]
            total = material_cost_kopecks(quantity, unit_cost)
            conn.execute(
                "INSERT INTO material_expense "
                "(record_id, material_id, quantity_thousandths, unit_cost_kopecks, "
                " total_cost_kopecks, created_at) "
                "VALUES (?, ?, ?, ?, ?, ?)",
                (
                    record_id,
                    material_id,
                    quantity,
                    unit_cost,
                    total,
                    record_completed_at[record_id],
                ),
            )

    counts = {
        str(row["status"]): int(row["count"])
        for row in conn.execute(
            "SELECT status, COUNT(*) AS count FROM record GROUP BY status ORDER BY status"
        )
    }
    if counts != EXPECTED_STATUS_COUNTS:
        raise AppError(
            ErrorCode.CONSTRAINT,
            "Демо-данные не соответствуют ожидаемому распределению статусов.",
            {"actual": counts, "expected": EXPECTED_STATUS_COUNTS},
        )
    return {
        "records": sum(counts.values()),
        "status_counts": counts,
        "clients": len(CLIENTS),
        "masters": len(MASTERS),
        "services": len(SERVICES),
        "materials": len(MATERIALS),
        "expenses": len(EXPENSES),
    }
