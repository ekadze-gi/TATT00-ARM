"""Репозиторий записей: SQL-01, SQL-03, SQL-05, SQL-10…SQL-12 и операции сервисов."""

from __future__ import annotations

import sqlite3

from arm_salon.db.sql_loader import escape_like, load_sql, render_order_by
from arm_salon.domain.models import (
    MaterialExpense,
    Payment,
    Record,
    RecordCard,
    RecordHistoryEntry,
    RecordListResult,
)

from .base import BaseRepository

_RECORD_COLUMNS = (
    "id, client_id, master_id, service_id, planned_start, planned_end, "
    "actual_start, actual_end, status, price_kopecks, duration_minutes, "
    "comment, created_at, updated_at"
)


class RecordRepository(BaseRepository):
    # --- чтение ----------------------------------------------------------
    def get_record(self, record_id: int) -> Record | None:
        row = self.one(
            f"SELECT {_RECORD_COLUMNS} FROM record WHERE id = ?", (record_id,)
        )
        return Record.from_row(row) if row is not None else None

    def get_card(self, record_id: int) -> RecordCard | None:
        row = self.one(load_sql("SQL-03"), {"record_id": record_id})
        return RecordCard.from_row(row) if row is not None else None

    def list_cards(
        self,
        *,
        search: str | None = None,
        status: str | None = None,
        master_id: int | None = None,
        date_from: str | None = None,
        date_to: str | None = None,
        only_debt: bool = False,
        sort: str | None = None,
        direction: str | None = None,
        limit: int | None = None,
    ) -> RecordListResult:
        sql = render_order_by(load_sql("SQL-01"), "SQL-01", sort, direction)
        params = {
            "search": escape_like(search),
            "status": status,
            "master_id": master_id,
            "date_from": date_from,
            "date_to": date_to,
            "only_debt": 1 if only_debt else 0,
            "limit": limit,
        }
        rows = self.all(sql, params)
        cards = tuple(RecordCard.from_row(row) for row in rows)
        if rows:
            first = rows[0]
            totals = RecordListResult(
                rows=cards,
                total_count=int(first["total_count"]),
                total_price_kopecks=int(first["total_price_kopecks"]),
                total_paid_kopecks=int(first["total_paid_kopecks"]),
                total_debt_kopecks=int(first["total_debt_kopecks"]),
            )
        else:
            totals = RecordListResult(
                rows=(),
                total_count=0,
                total_price_kopecks=0,
                total_paid_kopecks=0,
                total_debt_kopecks=0,
            )
        return totals

    def list_history(self, record_id: int) -> list[RecordHistoryEntry]:
        rows = self.all(
            "SELECT id, record_id, from_status, to_status, changed_at, comment "
            "FROM record_history WHERE record_id = ? ORDER BY id",
            (record_id,),
        )
        return [RecordHistoryEntry.from_row(row) for row in rows]

    def list_payments(self, record_id: int) -> list[Payment]:
        rows = self.all(
            "SELECT id, record_id, kind, amount_kopecks, paid_at, comment, created_at "
            "FROM payment WHERE record_id = ? ORDER BY paid_at, id",
            (record_id,),
        )
        return [Payment.from_row(row) for row in rows]

    def get_payment(self, payment_id: int) -> Payment | None:
        row = self.one(
            "SELECT id, record_id, kind, amount_kopecks, paid_at, comment, created_at "
            "FROM payment WHERE id = ?",
            (payment_id,),
        )
        return Payment.from_row(row) if row is not None else None

    def list_material_expenses(self, record_id: int) -> list[MaterialExpense]:
        rows = self.all(
            "SELECT me.id, me.record_id, me.material_id, me.quantity_thousandths, "
            "me.unit_cost_kopecks, me.total_cost_kopecks, me.created_at, "
            "m.name AS material_name, m.unit AS unit "
            "FROM material_expense AS me "
            "JOIN material AS m ON m.id = me.material_id "
            "WHERE me.record_id = ? ORDER BY me.id",
            (record_id,),
        )
        return [MaterialExpense.from_row(row) for row in rows]

    def find_overlaps(
        self,
        *,
        master_id: int,
        range_start: str,
        range_end: str,
        exclude_record_id: int | None = None,
    ) -> list[sqlite3.Row]:
        return self.all(
            load_sql("SQL-05"),
            {
                "master_id": master_id,
                "range_start": range_start,
                "range_end": range_end,
                "exclude_record_id": exclude_record_id,
            },
        )

    # --- запись ----------------------------------------------------------
    def create_record(
        self,
        *,
        client_id: int,
        master_id: int,
        service_id: int,
        planned_start: str,
        comment: str | None,
        now: str,
    ) -> int:
        row = self.execute(
            load_sql("SQL-10"),
            {
                "client_id": client_id,
                "master_id": master_id,
                "service_id": service_id,
                "planned_start": planned_start,
                "comment": comment,
                "now": now,
            },
        ).fetchone()
        if row is None:
            from arm_salon.domain.errors import AppError, ErrorCode

            raise AppError(
                ErrorCode.FK_MISSING,
                "Не удалось создать запись: услуга не найдена.",
            )
        return int(row[0])

    def update_record(
        self,
        *,
        record_id: int,
        client_id: int,
        master_id: int,
        service_id: int,
        planned_start: str,
        planned_end: str,
        price_kopecks: int,
        duration_minutes: int,
        comment: str | None,
        now: str,
    ) -> int:
        cursor = self.execute(
            "UPDATE record SET client_id = ?, master_id = ?, service_id = ?, "
            "planned_start = ?, planned_end = ?, price_kopecks = ?, "
            "duration_minutes = ?, comment = ?, updated_at = ? WHERE id = ?",
            (
                client_id,
                master_id,
                service_id,
                planned_start,
                planned_end,
                price_kopecks,
                duration_minutes,
                comment,
                now,
                record_id,
            ),
        )
        return int(cursor.rowcount)

    def update_status(
        self,
        *,
        record_id: int,
        expected_status: str,
        to_status: str,
        actual_start: str | None,
        actual_end: str | None,
        now: str,
    ) -> bool:
        row = self.execute(
            load_sql("SQL-11"),
            {
                "record_id": record_id,
                "expected_status": expected_status,
                "to_status": to_status,
                "actual_start": actual_start,
                "actual_end": actual_end,
                "now": now,
            },
        ).fetchone()
        return row is not None

    def insert_history(
        self,
        *,
        record_id: int,
        from_status: str | None,
        to_status: str,
        changed_at: str,
        comment: str | None,
    ) -> int:
        cursor = self.execute(
            "INSERT INTO record_history "
            "(record_id, from_status, to_status, changed_at, comment) "
            "VALUES (?, ?, ?, ?, ?)",
            (record_id, from_status, to_status, changed_at, comment),
        )
        return int(cursor.lastrowid)

    def net_paid(self, record_id: int) -> int:
        value = self.scalar(
            "SELECT COALESCE(SUM(CASE WHEN kind = 'payment' THEN amount_kopecks "
            "ELSE -amount_kopecks END), 0) FROM payment WHERE record_id = ?",
            (record_id,),
        )
        return int(value or 0)

    def insert_payment(
        self,
        *,
        record_id: int,
        kind: str,
        amount_kopecks: int,
        paid_at: str,
        comment: str | None,
        now: str,
    ) -> int:
        cursor = self.execute(
            "INSERT INTO payment "
            "(record_id, kind, amount_kopecks, paid_at, comment, created_at) "
            "VALUES (?, ?, ?, ?, ?, ?)",
            (record_id, kind, amount_kopecks, paid_at, comment, now),
        )
        return int(cursor.lastrowid)

    def insert_material_expense(
        self,
        *,
        record_id: int,
        material_id: int,
        quantity_thousandths: int,
        unit_cost_kopecks: int,
        total_cost_kopecks: int,
        now: str,
    ) -> int:
        cursor = self.execute(
            "INSERT INTO material_expense "
            "(record_id, material_id, quantity_thousandths, unit_cost_kopecks, "
            " total_cost_kopecks, created_at) "
            "VALUES (?, ?, ?, ?, ?, ?)",
            (
                record_id,
                material_id,
                quantity_thousandths,
                unit_cost_kopecks,
                total_cost_kopecks,
                now,
            ),
        )
        return int(cursor.lastrowid)

    def decrease_stock(self, material_id: int, quantity_thousandths: int) -> int:
        cursor = self.execute(
            "UPDATE material SET stock_thousandths = stock_thousandths - ? "
            "WHERE id = ? AND stock_thousandths >= ?",
            (quantity_thousandths, material_id, quantity_thousandths),
        )
        return int(cursor.rowcount)

    def record_relation_counts(self, record_id: int) -> dict[str, int]:
        return {
            "payment": int(
                self.scalar("SELECT COUNT(*) FROM payment WHERE record_id = ?", (record_id,)) or 0
            ),
            "material_expense": int(
                self.scalar(
                    "SELECT COUNT(*) FROM material_expense WHERE record_id = ?", (record_id,)
                )
                or 0
            ),
            "record_history": int(
                self.scalar(
                    "SELECT COUNT(*) FROM record_history WHERE record_id = ?", (record_id,)
                )
                or 0
            ),
        }

    def delete_clean_record(self, record_id: int) -> bool:
        row = self.execute(load_sql("SQL-12"), {"record_id": record_id}).fetchone()
        return row is not None
