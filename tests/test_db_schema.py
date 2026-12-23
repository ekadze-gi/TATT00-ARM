"""AC-1, AC-4 (схема), AC-6: модель БД и ограничения.

Проверяется ровно 10 пользовательских таблиц, все внешние ключи,
отсутствие сирот, уникальные пары промежуточных таблиц, PK/NOT NULL/
UNIQUE/CHECK и отсутствие плавающих типов для денег.
"""

from __future__ import annotations

import re
import sqlite3
import unittest

from arm_salon import config
from arm_salon.db.connection import (
    EXPECTED_TABLES,
    check_ready,
    table_names,
)

from tests.support import DatabaseTestCase

FK_EXPECTED = {
    ("sketch", "client_id", "client", "id", "RESTRICT"),
    ("record", "client_id", "client", "id", "RESTRICT"),
    ("record", "master_id", "master", "id", "RESTRICT"),
    ("record", "service_id", "service", "id", "RESTRICT"),
    ("payment", "record_id", "record", "id", "RESTRICT"),
    ("material_expense", "record_id", "record", "id", "RESTRICT"),
    ("material_expense", "material_id", "material", "id", "RESTRICT"),
    ("master_service", "master_id", "master", "id", "RESTRICT"),
    ("master_service", "service_id", "service", "id", "RESTRICT"),
    ("record_history", "record_id", "record", "id", "RESTRICT"),
}

NOT_NULL_EXPECTED = {
    "client": {"last_name", "first_name", "phone", "created_at"},
    "master": {"last_name", "first_name", "is_active", "created_at"},
    "service": {"name", "price_kopecks", "duration_minutes", "is_active", "created_at"},
    "sketch": {"client_id", "title", "created_at"},
    "record": {
        "client_id",
        "master_id",
        "service_id",
        "planned_start",
        "planned_end",
        "status",
        "price_kopecks",
        "duration_minutes",
        "created_at",
        "updated_at",
    },
    "payment": {"record_id", "kind", "amount_kopecks", "paid_at", "created_at"},
    "material": {
        "name",
        "unit",
        "stock_thousandths",
        "cost_per_unit_kopecks",
        "is_active",
        "created_at",
    },
    "material_expense": {
        "record_id",
        "material_id",
        "quantity_thousandths",
        "unit_cost_kopecks",
        "total_cost_kopecks",
        "created_at",
    },
    "master_service": {"master_id", "service_id"},
    "record_history": {"record_id", "to_status", "changed_at"},
}


def _foreign_keys(conn: sqlite3.Connection) -> set[tuple[str, str, str, str, str]]:
    result: set[tuple[str, str, str, str, str]] = set()
    for table in table_names(conn):
        for row in conn.execute(f"PRAGMA foreign_key_list('{table}')"):
            result.add(
                (table, str(row["from"]), str(row["table"]), str(row["to"]), str(row["on_delete"]))
            )
    return result


def _columns(conn: sqlite3.Connection, table: str) -> dict[str, sqlite3.Row]:
    return {
        str(row["name"]): row
        for row in conn.execute(f"PRAGMA table_info('{table}')")
    }


class Ac1ModelIntegrationTest(DatabaseTestCase):
    """AC-1: ровно 10 таблиц, целостные связи, уникальные пары M:N."""

    def test_exactly_ten_user_tables(self) -> None:
        with self.db() as conn:
            self.assertEqual(set(table_names(conn)), set(EXPECTED_TABLES))
            self.assertEqual(len(table_names(conn)), 10)
        info = check_ready(self.db_path)
        self.assertEqual(len(info["tables"]), 10)

    def test_all_foreign_keys_reference_existing_parents(self) -> None:
        with self.db() as conn:
            self.assertEqual(_foreign_keys(conn), FK_EXPECTED)
            for child, column, parent, target, _on_delete in sorted(FK_EXPECTED):
                with self.subTest(child=child, column=column, parent=parent):
                    orphans = conn.execute(
                        f"SELECT COUNT(*) FROM {child} AS c "
                        f"LEFT JOIN {parent} AS p ON p.{target} = c.{column} "
                        f"WHERE c.{column} IS NOT NULL AND p.{target} IS NULL"
                    ).fetchone()[0]
                    self.assertEqual(orphans, 0)
            self.assertEqual(conn.execute("PRAGMA foreign_key_check").fetchall(), [])

    def test_both_many_to_many_tables_reference_two_parents(self) -> None:
        expected = {
            "master_service": {("master", "master_id"), ("service", "service_id")},
            "material_expense": {("record", "record_id"), ("material", "material_id")},
        }
        with self.db() as conn:
            for table, parents in expected.items():
                with self.subTest(table=table):
                    actual = {
                        (str(row["table"]), str(row["from"]))
                        for row in conn.execute(f"PRAGMA foreign_key_list('{table}')")
                    }
                    self.assertEqual(actual, parents)

    def test_join_tables_have_no_duplicate_pairs(self) -> None:
        with self.db() as conn:
            for table, columns in (
                ("master_service", "master_id, service_id"),
                ("material_expense", "record_id, material_id"),
            ):
                with self.subTest(table=table):
                    duplicates = conn.execute(
                        f"SELECT {columns}, COUNT(*) AS c FROM {table} "
                        f"GROUP BY {columns} HAVING c > 1"
                    ).fetchall()
                    self.assertEqual(duplicates, [])


class Ac6ConstraintsIntegrationTest(DatabaseTestCase):
    """AC-6: PK/FK/NOT NULL/UNIQUE/CHECK на всех таблицах."""

    def test_primary_keys_on_all_ten_tables(self) -> None:
        with self.db() as conn:
            for table in sorted(EXPECTED_TABLES):
                with self.subTest(table=table):
                    pk_columns = [
                        name for name, row in _columns(conn, table).items() if row["pk"]
                    ]
                    self.assertTrue(pk_columns, f"нет PK в таблице {table}")
            master_service_pk = {
                name for name, row in _columns(conn, "master_service").items() if row["pk"]
            }
            self.assertEqual(master_service_pk, {"master_id", "service_id"})
            for table in sorted(EXPECTED_TABLES - {"master_service"}):
                with self.subTest(table=table, single_pk=True):
                    self.assertEqual(
                        [name for name, row in _columns(conn, table).items() if row["pk"]],
                        ["id"],
                    )

    def test_required_columns_are_not_null(self) -> None:
        with self.db() as conn:
            for table, expected in NOT_NULL_EXPECTED.items():
                with self.subTest(table=table):
                    actual = {
                        name
                        for name, row in _columns(conn, table).items()
                        if row["notnull"]
                    }
                    self.assertTrue(
                        expected <= actual,
                        f"NOT NULL отсутствует: {sorted(expected - actual)}",
                    )

    def test_foreign_keys_enabled_and_restrict(self) -> None:
        with self.db() as conn:
            self.assertEqual(conn.execute("PRAGMA foreign_keys").fetchone()[0], 1)
            for row in _foreign_keys(conn):
                with self.subTest(child=row[0], column=row[1]):
                    self.assertEqual(row[4], "RESTRICT")

    def test_duplicate_client_phone_rejected(self) -> None:
        with self.db() as conn:
            with self.assertRaises(sqlite3.IntegrityError):
                conn.execute(
                    "INSERT INTO client (last_name, first_name, phone, created_at) "
                    "VALUES ('Дубль', 'Телефон', '+7 (999) 123-45-67', '2026-01-01T00:00:00')"
                )

    def test_duplicate_service_name_rejected(self) -> None:
        with self.db() as conn:
            with self.assertRaises(sqlite3.IntegrityError):
                conn.execute(
                    "INSERT INTO service (name, price_kopecks, duration_minutes, created_at) "
                    "VALUES ('Тату-реализм', 100, 30, '2026-01-01T00:00:00')"
                )

    def test_duplicate_material_name_rejected(self) -> None:
        with self.db() as conn:
            with self.assertRaises(sqlite3.IntegrityError):
                conn.execute(
                    "INSERT INTO material "
                    "(name, unit, stock_thousandths, cost_per_unit_kopecks, created_at) "
                    "VALUES ('Краска чёрная', 'мл', 0, 0, '2026-01-01T00:00:00')"
                )

    def test_duplicate_master_service_pair_rejected(self) -> None:
        with self.db() as conn:
            with self.assertRaises(sqlite3.IntegrityError):
                conn.execute(
                    "INSERT INTO master_service (master_id, service_id) VALUES (1, 1)"
                )

    def test_duplicate_record_material_pair_rejected(self) -> None:
        with self.db() as conn:
            with self.assertRaises(sqlite3.IntegrityError):
                conn.execute(
                    "INSERT INTO material_expense "
                    "(record_id, material_id, quantity_thousandths, unit_cost_kopecks, "
                    " total_cost_kopecks, created_at) "
                    "VALUES (1, 1, 1000, 850, 850, '2026-01-01T00:00:00')"
                )

    def test_not_null_violation_rejected(self) -> None:
        with self.db() as conn:
            statements = (
                "INSERT INTO client (first_name, phone, created_at) "
                "VALUES ('Имя', '+7 (900) 000-00-01', '2026-01-01T00:00:00')",
                "INSERT INTO record (client_id, master_id, service_id, planned_start, "
                "planned_end, status, price_kopecks, duration_minutes, created_at, updated_at) "
                "VALUES (NULL, 1, 1, '2027-01-01T10:00:00', '2027-01-01T11:00:00', "
                "'Запланирована', 100, 60, 'x', 'x')",
            )
            for sql in statements:
                with self.subTest(sql=sql):
                    with self.assertRaises(sqlite3.IntegrityError):
                        conn.execute(sql)

    def test_check_constraints_reject_invalid_values(self) -> None:
        cases = (
            (
                "цена услуги 0",
                "INSERT INTO service (name, price_kopecks, duration_minutes, created_at) "
                "VALUES ('CHECK-1', 0, 30, '2026-01-01T00:00:00')",
            ),
            (
                "длительность 1441",
                "INSERT INTO service (name, price_kopecks, duration_minutes, created_at) "
                "VALUES ('CHECK-2', 100, 1441, '2026-01-01T00:00:00')",
            ),
            (
                "отрицательный остаток",
                "INSERT INTO material "
                "(name, unit, stock_thousandths, cost_per_unit_kopecks, created_at) "
                "VALUES ('CHECK-3', 'мл', -1, 0, '2026-01-01T00:00:00')",
            ),
            (
                "нулевой платёж",
                "INSERT INTO payment (record_id, kind, amount_kopecks, paid_at, created_at) "
                "VALUES (1, 'payment', 0, 'x', 'x')",
            ),
            (
                "неизвестный статус",
                "INSERT INTO record (client_id, master_id, service_id, planned_start, "
                "planned_end, status, price_kopecks, duration_minutes, created_at, updated_at) "
                "VALUES (1, 1, 1, '2027-01-01T10:00:00', '2027-01-01T11:00:00', 'Отпуск', "
                "100, 60, 'x', 'x')",
            ),
            (
                "окончание раньше начала",
                "INSERT INTO record (client_id, master_id, service_id, planned_start, "
                "planned_end, status, price_kopecks, duration_minutes, created_at, updated_at) "
                "VALUES (1, 1, 1, '2027-01-01T10:00:00', '2027-01-01T09:00:00', "
                "'Запланирована', 100, 60, 'x', 'x')",
            ),
            (
                "is_active вне 0/1",
                "INSERT INTO master (last_name, first_name, is_active, created_at) "
                "VALUES ('CHECK-4', 'Мастер', 2, '2026-01-01T00:00:00')",
            ),
            (
                "«В работе» без факта начала",
                "INSERT INTO record (client_id, master_id, service_id, planned_start, "
                "planned_end, status, price_kopecks, duration_minutes, created_at, updated_at) "
                "VALUES (1, 1, 1, '2027-01-01T10:00:00', '2027-01-01T11:00:00', 'В работе', "
                "100, 60, 'x', 'x')",
            ),
        )
        with self.db() as conn:
            for label, sql in cases:
                with self.subTest(label=label):
                    with self.assertRaises(sqlite3.IntegrityError):
                        conn.execute(sql)

    def test_foreign_key_violation_rejected(self) -> None:
        with self.db() as conn:
            with self.assertRaises(sqlite3.IntegrityError):
                conn.execute(
                    "INSERT INTO sketch (client_id, title, created_at) "
                    "VALUES (9999, 'Нет клиента', '2026-01-01T00:00:00')"
                )


class Ac4SchemaIntegrationTest(DatabaseTestCase):
    """AC-4: деньги только INTEGER, никаких REAL/FLOAT/DOUBLE."""

    def test_schema_declares_no_float_types(self) -> None:
        schema = config.SCHEMA_PATH.read_text(encoding="utf-8").upper()
        self.assertIsNone(re.search(r"\b(REAL|FLOAT|DOUBLE)\b", schema))
        with self.db() as conn:
            declared = set()
            for table in table_names(conn):
                declared.update(str(row["type"]).upper() for row in conn.execute(
                    f"PRAGMA table_info('{table}')"
                ))
            self.assertTrue(declared <= {"INTEGER", "TEXT"}, declared)

    def test_seed_money_values_stored_as_integers(self) -> None:
        queries = {
            "record.price_kopecks": "SELECT DISTINCT typeof(price_kopecks) FROM record",
            "payment.amount_kopecks": "SELECT DISTINCT typeof(amount_kopecks) FROM payment",
            "service.price_kopecks": "SELECT DISTINCT typeof(price_kopecks) FROM service",
            "material.cost_per_unit_kopecks": (
                "SELECT DISTINCT typeof(cost_per_unit_kopecks) FROM material"
            ),
            "material_expense.total_cost_kopecks": (
                "SELECT DISTINCT typeof(total_cost_kopecks) FROM material_expense"
            ),
        }
        with self.db() as conn:
            for label, sql in queries.items():
                with self.subTest(label=label):
                    self.assertEqual(
                        {str(row[0]) for row in conn.execute(sql)}, {"integer"}
                    )


if __name__ == "__main__":
    unittest.main()
