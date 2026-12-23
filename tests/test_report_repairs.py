"""A18 (F-4, F-5): история неявок и проверка периода отчётов Р-2/Р-3."""

from __future__ import annotations

import unittest

from arm_salon.db import seed_demo
from arm_salon.domain.enums import RecordStatus
from arm_salon.domain.errors import ErrorCode

from tests.support import DatabaseTestCase

P = RecordStatus.PLANNED.value
C = RecordStatus.CONFIRMED.value
I = RecordStatus.IN_PROGRESS.value
D = RecordStatus.COMPLETED.value
X = RecordStatus.CANCELLED.value
N = RecordStatus.NO_SHOW.value

PERIOD_ERROR = "Дата начала не может быть позже даты окончания."
EMPTY_TOTALS = {
    "records_count": 0,
    "revenue_kopecks": 0,
    "average_check_kopecks": 0,
    "materials_cost_kopecks": 0,
    "margin_kopecks": 0,
}


class F4NoShowHistoryTest(DatabaseTestCase):
    def test_each_no_show_has_two_history_rows_planned_confirmed_no_show(
        self,
    ) -> None:
        with self.db() as conn:
            no_show_ids = [
                int(row[0])
                for row in conn.execute(
                    "SELECT id FROM record WHERE status = ? ORDER BY id", (N,)
                )
            ]
            self.assertEqual(len(no_show_ids), 4)
            for record_id in no_show_ids:
                transitions = [
                    (str(row[0]), str(row[1]))
                    for row in conn.execute(
                        "SELECT from_status, to_status FROM record_history "
                        "WHERE record_id = ? ORDER BY id",
                        (record_id,),
                    )
                ]
                with self.subTest(record_id=record_id):
                    self.assertEqual(transitions, [(P, C), (C, N)])

        self.assertEqual(self.count("record"), 56)
        self.assertEqual(self.count("record_history"), 104)

    def test_statuses_and_payments_match_seed_baseline(self) -> None:
        with self.db() as conn:
            status_counts = {
                str(row[0]): int(row[1])
                for row in conn.execute(
                    "SELECT status, COUNT(*) FROM record GROUP BY status"
                )
            }
            paid_rows, paid_sum = conn.execute(
                "SELECT COUNT(*), COALESCE(SUM(amount_kopecks), 0) "
                "FROM payment WHERE kind = 'payment'"
            ).fetchone()
            refund_rows, refund_sum = conn.execute(
                "SELECT COUNT(*), COALESCE(SUM(amount_kopecks), 0) "
                "FROM payment WHERE kind = 'refund'"
            ).fetchone()

        self.assertEqual(
            status_counts,
            {D: 26, X: 8, N: 4, P: 10, C: 6, I: 2},
        )
        self.assertEqual(sum(status_counts.values()), 56)

        expected_paid_rows = sum(1 for row in seed_demo.RECORDS if row[6] > 0)
        expected_paid_sum = sum(row[6] for row in seed_demo.RECORDS)
        expected_refund_rows = sum(1 for row in seed_demo.RECORDS if row[7] > 0)
        expected_refund_sum = sum(row[7] for row in seed_demo.RECORDS)
        self.assertEqual((int(paid_rows), int(paid_sum)), (expected_paid_rows, expected_paid_sum))
        self.assertEqual(
            (int(refund_rows), int(refund_sum)),
            (expected_refund_rows, expected_refund_sum),
        )


class F5ReportPeriodTest(DatabaseTestCase):
    def test_by_master_reversed_period_has_exact_russian_message(self) -> None:
        error = self.assert_app_error(
            ErrorCode.REPORT_PERIOD_INVALID,
            self.reports.by_master,
            date_from="2026-12-31T00:00:00",
            date_to="2026-12-01T00:00:00",
        )
        self.assertEqual(error.message, PERIOD_ERROR)

    def test_by_service_reversed_period_has_exact_russian_message(self) -> None:
        error = self.assert_app_error(
            ErrorCode.REPORT_PERIOD_INVALID,
            self.reports.by_service,
            date_from="2026-12-31T00:00:00",
            date_to="2026-12-01T00:00:00",
        )
        self.assertEqual(error.message, PERIOD_ERROR)

    def test_valid_empty_period_returns_empty_reports_without_error(self) -> None:
        for name, report in (
            (
                "by_master",
                self.reports.by_master(
                    date_from="1900-01-01T00:00:00",
                    date_to="1900-01-02T00:00:00",
                ),
            ),
            (
                "by_service",
                self.reports.by_service(
                    date_from="1900-01-01T00:00:00",
                    date_to="1900-01-02T00:00:00",
                ),
            ),
        ):
            with self.subTest(report=name):
                self.assertEqual(tuple(report.rows), ())
                self.assertEqual(dict(report.totals), EMPTY_TOTALS)


if __name__ == "__main__":
    unittest.main()
