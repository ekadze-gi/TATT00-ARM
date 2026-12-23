"""Репозиторий отчётов Р-2 и Р-3 (SQL-06…SQL-08)."""

from __future__ import annotations

import sqlite3
from typing import Any

from arm_salon.db.sql_loader import load_sql

from .base import BaseRepository


class ReportRepository(BaseRepository):
    def by_master(self, date_from: str, date_to: str) -> list[sqlite3.Row]:
        return self.all(load_sql("SQL-06"), {"date_from": date_from, "date_to": date_to})

    def by_service(self, date_from: str, date_to: str) -> list[sqlite3.Row]:
        return self.all(load_sql("SQL-07"), {"date_from": date_from, "date_to": date_to})

    def issues(self) -> list[sqlite3.Row]:
        return self.all(load_sql("SQL-08"))

    def totals_by_master(self, date_from: str, date_to: str) -> dict[str, int]:
        rows = self.by_master(date_from, date_to)
        return _sum_report(rows)

    def totals_by_service(self, date_from: str, date_to: str) -> dict[str, int]:
        rows = self.by_service(date_from, date_to)
        return _sum_report(rows)


def _sum_report(rows: list[sqlite3.Row]) -> dict[str, int]:
    records = sum(int(row["records_count"]) for row in rows)
    revenue = sum(int(row["revenue_kopecks"]) for row in rows)
    materials = sum(int(row["materials_cost_kopecks"]) for row in rows)
    margin = sum(int(row["margin_kopecks"]) for row in rows)
    average = (revenue + records // 2) // records if records else 0
    return {
        "records_count": records,
        "revenue_kopecks": revenue,
        "average_check_kopecks": average,
        "materials_cost_kopecks": materials,
        "margin_kopecks": margin,
    }


def sum_issue_rows(rows: list[sqlite3.Row]) -> dict[str, Any]:
    if not rows:
        return {
            "total_count": 0,
            "total_debt_kopecks": 0,
            "by_type": {},
        }
    by_type: dict[str, dict[str, int]] = {}
    for row in rows:
        issue_type = str(row["issue_type"])
        by_type[issue_type] = {
            "count": int(row["type_count"]),
            "debt_kopecks": int(row["type_debt_kopecks"]),
        }
    return {
        "total_count": int(rows[0]["total_count"]),
        "total_debt_kopecks": int(rows[0]["total_debt_kopecks"]),
        "by_type": by_type,
    }
