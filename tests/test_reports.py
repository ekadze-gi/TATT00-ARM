"""AC-23 и AC-24 (данные): отчёты Р-2 и Р-3."""

from __future__ import annotations

import math
import unittest
from collections import Counter
from decimal import ROUND_HALF_UP, Decimal

from arm_salon.domain.commands import (
    CreateRecordCommand,
    UpdateServiceCommand,
)
from arm_salon.domain.enums import RecordStatus

from tests.support import WIDE_FROM, WIDE_TO, DatabaseTestCase

P = RecordStatus.PLANNED.value
C = RecordStatus.CONFIRMED.value
I = RecordStatus.IN_PROGRESS.value
D = RecordStatus.COMPLETED.value
N = RecordStatus.NO_SHOW.value


def _half_up(total: int, count: int) -> int:
    return int(
        (Decimal(total) / Decimal(count)).quantize(
            Decimal("1"), rounding=ROUND_HALF_UP
        )
    )


class Ac23ReportIntegrationTest(DatabaseTestCase):
    def _expected_groups(
        self, dimension: str, date_from: str = WIDE_FROM, date_to: str = WIDE_TO
    ) -> dict[int, dict[str, int]]:
        assert dimension in {"master", "service"}
        key = f"{dimension}_id"
        with self.db() as conn:
            rows = conn.execute(
                f"""
                SELECT r.{key} AS entity_id,
                       COUNT(*) AS records_count,
                       SUM(r.price_kopecks) AS revenue_kopecks,
                       COALESCE(SUM(me.total), 0) AS materials_cost_kopecks
                FROM record AS r
                LEFT JOIN (
                    SELECT record_id, SUM(total_cost_kopecks) AS total
                    FROM material_expense
                    GROUP BY record_id
                ) AS me ON me.record_id = r.id
                WHERE r.status = ?
                  AND r.planned_start >= ?
                  AND r.planned_start < ?
                GROUP BY r.{key}
                """,
                (D, date_from, date_to),
            ).fetchall()
        result: dict[int, dict[str, int]] = {}
        for row in rows:
            count = int(row["records_count"])
            revenue = int(row["revenue_kopecks"])
            materials = int(row["materials_cost_kopecks"])
            result[int(row["entity_id"])] = {
                "records_count": count,
                "revenue_kopecks": revenue,
                "average_check_kopecks": _half_up(revenue, count),
                "materials_cost_kopecks": materials,
                "margin_kopecks": revenue - materials,
            }
        return result

    def _assert_totals(
        self, totals: dict[str, int], groups: dict[int, dict[str, int]]
    ) -> None:
        records = sum(group["records_count"] for group in groups.values())
        revenue = sum(group["revenue_kopecks"] for group in groups.values())
        materials = sum(
            group["materials_cost_kopecks"] for group in groups.values()
        )
        self.assertEqual(totals["records_count"], records)
        self.assertEqual(totals["revenue_kopecks"], revenue)
        self.assertEqual(totals["materials_cost_kopecks"], materials)
        self.assertEqual(totals["margin_kopecks"], revenue - materials)
        self.assertEqual(
            totals["average_check_kopecks"],
            _half_up(revenue, records) if records else 0,
        )

    def test_by_master_groups_and_totals_match_source(self) -> None:
        expected = self._expected_groups("master")
        result = self.reports.by_master()
        self.assertEqual({row.master_id for row in result.rows}, set(expected))
        for row in result.rows:
            with self.subTest(master_id=row.master_id):
                group = expected[row.master_id]
                self.assertEqual(row.records_count, group["records_count"])
                self.assertEqual(row.revenue_kopecks, group["revenue_kopecks"])
                self.assertEqual(
                    row.average_check_kopecks, group["average_check_kopecks"]
                )
                self.assertEqual(
                    row.materials_cost_kopecks, group["materials_cost_kopecks"]
                )
                self.assertEqual(row.margin_kopecks, group["margin_kopecks"])
                self.assertEqual(
                    row.master_name, self.catalog.get_master(row.master_id).full_name
                )
        self._assert_totals(result.totals, expected)

    def test_by_service_groups_and_totals_match_source(self) -> None:
        expected = self._expected_groups("service")
        result = self.reports.by_service()
        self.assertEqual({row.service_id for row in result.rows}, set(expected))
        for row in result.rows:
            with self.subTest(service_id=row.service_id):
                group = expected[row.service_id]
                self.assertEqual(row.records_count, group["records_count"])
                self.assertEqual(row.revenue_kopecks, group["revenue_kopecks"])
                self.assertEqual(
                    row.average_check_kopecks, group["average_check_kopecks"]
                )
                self.assertEqual(
                    row.materials_cost_kopecks, group["materials_cost_kopecks"]
                )
                self.assertEqual(row.margin_kopecks, group["margin_kopecks"])
                self.assertEqual(
                    row.service_name, self.catalog.get_service(row.service_id).name
                )
        self._assert_totals(result.totals, expected)

    def test_only_completed_records_are_reported(self) -> None:
        expected_count = self.scalar(
            "SELECT COUNT(*) FROM record WHERE status = ?", (D,)
        )
        for report in (self.reports.by_master(), self.reports.by_service()):
            self.assertEqual(report.totals["records_count"], expected_count)
            self.assertLess(
                report.totals["records_count"],
                self.scalar("SELECT COUNT(*) FROM record"),
            )

    def test_average_check_rounds_half_up(self) -> None:
        client = self.create_client()
        service = self.create_service(
            name="Тест-округление", price_kopecks=1_001, duration_minutes=60
        )
        master = self.create_master(service_ids=(service.id,))

        first = self.records.create(
            CreateRecordCommand(
                client_id=client.id,
                master_id=master.id,
                service_id=service.id,
                planned_start="2027-07-01T10:00:00",
            )
        )
        self.records.confirm(first.record_id, P)
        self.records.start(first.record_id, C, actual_start="2027-07-01T10:05:00")
        self.records.complete(first.record_id, I, "2027-07-01T11:05:00")

        self.catalog.update_service(
            UpdateServiceCommand(
                service_id=service.id,
                name=service.name,
                price_kopecks=1_000,
                duration_minutes=60,
                description=service.description,
                is_active=True,
            )
        )
        second = self.records.create(
            CreateRecordCommand(
                client_id=client.id,
                master_id=master.id,
                service_id=service.id,
                planned_start="2027-07-02T10:00:00",
            )
        )
        self.records.confirm(second.record_id, P)
        self.records.start(second.record_id, C, actual_start="2027-07-02T10:05:00")
        self.records.complete(second.record_id, I, "2027-07-02T11:05:00")

        by_master = self.reports.by_master(
            date_from="2027-07-01T00:00:00", date_to="2027-07-03T00:00:00"
        )
        row = next(row for row in by_master.rows if row.master_id == master.id)
        self.assertEqual(row.records_count, 2)
        self.assertEqual(row.revenue_kopecks, 2_001)
        self.assertEqual(row.average_check_kopecks, 1_001)
        self.assertEqual(by_master.totals["average_check_kopecks"], 1_001)

        by_service = self.reports.by_service(
            date_from="2027-07-01T00:00:00", date_to="2027-07-03T00:00:00"
        )
        service_row = next(
            row for row in by_service.rows if row.service_id == service.id
        )
        self.assertEqual(service_row.average_check_kopecks, 1_001)

    def test_empty_period_returns_zero_totals_without_division_errors(self) -> None:
        zeros = {
            "records_count": 0,
            "revenue_kopecks": 0,
            "average_check_kopecks": 0,
            "materials_cost_kopecks": 0,
            "margin_kopecks": 0,
        }
        for name, report in (
            (
                "master",
                self.reports.by_master(
                    date_from="1900-01-01T00:00:00",
                    date_to="1900-01-02T00:00:00",
                ),
            ),
            (
                "service",
                self.reports.by_service(
                    date_from="1900-01-01T00:00:00",
                    date_to="1900-01-02T00:00:00",
                ),
            ),
        ):
            with self.subTest(report=name):
                self.assertEqual(tuple(report.rows), ())
                self.assertEqual(dict(report.totals), zeros)
                for value in report.totals.values():
                    self.assertIsInstance(value, int)
                    self.assertTrue(math.isfinite(value))

    def test_period_bounds_include_start_and_exclude_end(self) -> None:
        # seed record 1: 2026-08-15T12:00, услуга 1, без платежей,
        # материалы 2 975 + 30 000 = 32 975.
        within = self.reports.by_service(
            date_from="2026-08-15T00:00:00", date_to="2026-08-16T00:00:00"
        )
        self.assertEqual(len(within.rows), 1)
        row = within.rows[0]
        self.assertEqual(row.service_id, 1)
        self.assertEqual(row.records_count, 1)
        self.assertEqual(row.revenue_kopecks, 1_800_000)
        self.assertEqual(row.average_check_kopecks, 1_800_000)
        self.assertEqual(row.materials_cost_kopecks, 32_975)
        self.assertEqual(row.margin_kopecks, 1_767_025)

        end_at_start = self.reports.by_service(
            date_from="2026-08-15T00:00:00", date_to="2026-08-15T12:00:00"
        )
        self.assertEqual(end_at_start.rows, ())


class Ac24IssueReportIntegrationTest(DatabaseTestCase):
    def _insert_planned_record(
        self, planned_start: str, planned_end: str
    ) -> int:
        with self.db() as conn:
            cursor = conn.execute(
                "INSERT INTO record "
                "(client_id, master_id, service_id, planned_start, planned_end, "
                " status, price_kopecks, duration_minutes, comment, created_at, updated_at) "
                "VALUES (24, 1, 6, ?, ?, ?, 123456, 30, 'fixture', "
                "'2026-12-01T09:00:00', '2026-12-01T09:00:00')",
                (planned_start, planned_end, P),
            )
            return int(cursor.lastrowid)

    def _status_by_id(self) -> dict[int, str]:
        with self.db() as conn:
            return {
                int(row[0]): str(row[1])
                for row in conn.execute("SELECT id, status FROM record")
            }

    def _expected_debt_ids(self) -> set[int]:
        with self.db() as conn:
            rows = conn.execute(
                """
                SELECT r.id
                FROM record AS r
                WHERE r.status = ?
                  AND r.price_kopecks > COALESCE((
                      SELECT SUM(CASE WHEN p.kind = 'payment'
                                      THEN p.amount_kopecks
                                      ELSE -p.amount_kopecks END)
                      FROM payment AS p
                      WHERE p.record_id = r.id
                  ), 0)
                """,
                (D,),
            ).fetchall()
        return {int(row[0]) for row in rows}

    def test_types_and_fixed_groups(self) -> None:
        result = self.reports.issues()
        rows = list(result.rows)
        status_by_id = self._status_by_id()
        expected_debt = self._expected_debt_ids()
        expected_no_show = {
            record_id
            for record_id, status in status_by_id.items()
            if status == N
        }

        debt_rows = [row for row in rows if row.issue_type == "Долг"]
        no_show_rows = [row for row in rows if row.issue_type == "Неявка"]
        overdue_rows = [row for row in rows if row.issue_type == "Просрочена"]

        self.assertEqual({row.record_id for row in debt_rows}, expected_debt)
        self.assertEqual({row.record_id for row in no_show_rows}, expected_no_show)
        for row in debt_rows:
            self.assertEqual(status_by_id[row.record_id], D)
            self.assertGreater(row.debt_kopecks, 0)
        for row in no_show_rows:
            self.assertEqual(status_by_id[row.record_id], N)
            self.assertEqual(row.debt_kopecks, 0)
        for row in overdue_rows:
            self.assertIn(status_by_id[row.record_id], {P, C})
            self.assertEqual(row.debt_kopecks, 0)

        self.assertEqual(
            result.totals["by_type"]["Долг"]["count"], len(expected_debt)
        )
        self.assertEqual(
            result.totals["by_type"]["Неявка"]["count"], len(expected_no_show)
        )
        self.assertEqual(
            result.totals["by_type"]["Долг"]["debt_kopecks"],
            sum(row.debt_kopecks for row in debt_rows),
        )

    def test_overdue_excludes_future_terminal_and_in_progress(self) -> None:
        past_id = self._insert_planned_record(
            "2000-01-01T10:00:00", "2000-01-01T10:30:00"
        )
        future_id = self._insert_planned_record(
            "2099-01-01T10:00:00", "2099-01-01T10:30:00"
        )
        result = self.reports.issues()
        overdue = [row for row in result.rows if row.issue_type == "Просрочена"]
        overdue_ids = {row.record_id for row in overdue}

        self.assertIn(past_id, overdue_ids)
        self.assertNotIn(future_id, overdue_ids)
        status_by_id = self._status_by_id()
        for row in overdue:
            self.assertIn(status_by_id[row.record_id], {P, C})
        for record_id in (1, 27, 35, 55, 56):
            self.assertNotIn(record_id, overdue_ids)

    def test_days_are_integers(self) -> None:
        past_id = self._insert_planned_record(
            "2000-01-01T10:00:00", "2000-01-01T10:30:00"
        )
        rows = list(self.reports.issues().rows)
        for row in rows:
            with self.subTest(record_id=row.record_id, issue_type=row.issue_type):
                self.assertIsInstance(row.days, int)
                self.assertNotIsInstance(row.days, bool)
                self.assertEqual(row.days, int(row.days))
        past_row = next(row for row in rows if row.record_id == past_id)
        self.assertGreater(past_row.days, 0)

    def test_issue_sort_order(self) -> None:
        rows = list(self.reports.issues().rows)
        order = {"Долг": 1, "Неявка": 2, "Просрочена": 3}
        keys = [
            (order[row.issue_type], row.planned_start, row.record_id)
            for row in rows
        ]
        self.assertEqual(keys, sorted(keys))

    def test_totals_match_rows(self) -> None:
        result = self.reports.issues()
        rows = list(result.rows)
        counts = Counter(row.issue_type for row in rows)
        debt_by_type = {
            issue_type: sum(
                row.debt_kopecks for row in rows if row.issue_type == issue_type
            )
            for issue_type in counts
        }
        total_debt = sum(row.debt_kopecks for row in rows)

        self.assertEqual(result.totals["total_count"], len(rows))
        self.assertEqual(result.totals["total_debt_kopecks"], total_debt)
        self.assertEqual(
            set(result.totals["by_type"]),
            set(counts),
        )
        for issue_type, count in counts.items():
            with self.subTest(issue_type=issue_type):
                self.assertEqual(
                    result.totals["by_type"][issue_type]["count"], count
                )
                self.assertEqual(
                    result.totals["by_type"][issue_type]["debt_kopecks"],
                    debt_by_type[issue_type],
                )
                for row in rows:
                    if row.issue_type == issue_type:
                        self.assertEqual(row.type_count, count)
                        self.assertEqual(row.type_debt_kopecks, debt_by_type[issue_type])
        for row in rows:
            self.assertEqual(row.total_count, len(rows))
            self.assertEqual(row.total_debt_kopecks, total_debt)

        with self.db() as conn:
            expected_debt = conn.execute(
                "SELECT COALESCE(SUM(debt_kopecks), 0) FROM v_record_card "
                "WHERE status = ? AND debt_kopecks > 0",
                (D,),
            ).fetchone()[0]
        self.assertEqual(result.totals["total_debt_kopecks"], expected_debt)
        self.assertGreater(total_debt, 0)


if __name__ == "__main__":
    unittest.main()
