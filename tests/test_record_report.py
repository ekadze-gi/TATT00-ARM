"""AC-22 (данные): Р-1 — параметры, колонки, сортировки и итоги."""

from __future__ import annotations

import unittest

import scripts.run_sql as run_sql
from arm_salon.domain.enums import RecordStatus
from arm_salon.domain.errors import ErrorCode

from tests.support import DatabaseTestCase

C = RecordStatus.CONFIRMED.value
D = RecordStatus.COMPLETED.value


class Ac22RecordReportIntegrationTest(DatabaseTestCase):
    def test_r1_columns_are_present(self) -> None:
        with self.db() as conn:
            params = run_sql.prepare_params(
                "SQL-01", run_sql.build_params(conn, "SQL-01")
            )
            sql = run_sql.resolve_sql("SQL-01", None, None)
            columns = [
                row[0] for row in conn.execute(sql, params).description or ()
            ]
        expected = {
            "record_id",
            "client_id",
            "client_name",
            "client_full_name",
            "client_phone",
            "master_id",
            "master_name",
            "master_short_name",
            "service_id",
            "service_name",
            "status",
            "planned_start",
            "planned_end",
            "actual_start",
            "actual_end",
            "price_kopecks",
            "duration_minutes",
            "payments_kopecks",
            "refund_kopecks",
            "paid_kopecks",
            "net_paid_kopecks",
            "remaining_kopecks",
            "debt_kopecks",
            "overpaid_kopecks",
            "comment",
            "created_at",
            "updated_at",
            "total_count",
            "total_price_kopecks",
            "total_paid_kopecks",
            "total_debt_kopecks",
        }
        self.assertTrue(expected <= set(columns), sorted(expected - set(columns)))

    def test_default_totals_match_returned_rows(self) -> None:
        result = self.reports.record_report()
        self.assertEqual(result.total_count, self.count("record"))
        self.assertEqual(len(result.rows), result.total_count)
        self.assertEqual(
            result.total_price_kopecks,
            sum(card.price_kopecks for card in result.rows),
        )
        self.assertEqual(
            result.total_paid_kopecks,
            sum(card.net_paid_kopecks for card in result.rows),
        )
        self.assertEqual(
            result.total_debt_kopecks,
            sum(card.debt_kopecks for card in result.rows),
        )
        net_payments = self.scalar(
            "SELECT COALESCE(SUM(CASE WHEN kind = 'payment' THEN amount_kopecks "
            "ELSE -amount_kopecks END), 0) FROM payment"
        )
        self.assertEqual(result.total_paid_kopecks, net_payments)

    def test_reversed_period_is_rejected(self) -> None:
        self.assert_app_error(
            ErrorCode.REPORT_PERIOD_INVALID,
            self.reports.record_report,
            date_from="2026-12-01T00:00:00",
            date_to="2026-11-01T00:00:00",
        )

    def test_valid_empty_period_returns_empty_report(self) -> None:
        for label, date_from, date_to in (
            ("no records in range", "2026-01-01T00:00:00", "2026-01-02T00:00:00"),
            ("equal boundaries", "2099-01-01T00:00:00", "2099-01-01T00:00:00"),
        ):
            with self.subTest(label=label):
                result = self.reports.record_report(
                    date_from=date_from, date_to=date_to
                )
                self.assertEqual(result.rows, ())
                self.assertEqual(result.total_count, 0)
                self.assertEqual(result.total_price_kopecks, 0)
                self.assertEqual(result.total_paid_kopecks, 0)
                self.assertEqual(result.total_debt_kopecks, 0)

    def test_status_and_master_filters(self) -> None:
        expected_status_count = self.scalar(
            "SELECT COUNT(*) FROM record WHERE status = ?", (C,)
        )
        by_status = self.reports.record_report(status=C)
        self.assertEqual(by_status.total_count, expected_status_count)
        self.assertEqual(
            {card.status for card in by_status.rows}, {C}
        )

        expected_master_count = self.scalar(
            "SELECT COUNT(*) FROM record WHERE master_id = 1"
        )
        by_master = self.reports.record_report(master_id=1)
        self.assertEqual(by_master.total_count, expected_master_count)
        self.assertEqual(
            {card.master_id for card in by_master.rows}, {1}
        )

    def test_search_filter_matches_client_records(self) -> None:
        expected_ids = {
            row[0]
            for row in self._rows(
                "SELECT id FROM record WHERE client_id = 1"
            )
        }
        result = self.reports.record_report(search="Щукин")
        self.assertEqual(
            {card.record_id for card in result.rows}, expected_ids
        )
        self.assertLess(result.total_count, self.count("record"))

    def test_only_debt_filter(self) -> None:
        expected_ids = {
            row[0]
            for row in self._rows(
                "SELECT record_id FROM v_record_card "
                "WHERE status = ? AND debt_kopecks > 0",
                (D,),
            )
        }
        result = self.reports.record_report(only_debt=True)
        self.assertEqual(result.total_count, len(expected_ids))
        self.assertEqual(
            {card.record_id for card in result.rows}, expected_ids
        )
        for card in result.rows:
            self.assertEqual(card.status, D)
            self.assertGreater(card.debt_kopecks, 0)

    def test_limit_keeps_window_totals(self) -> None:
        full = self.reports.record_report()
        limited = self.reports.record_report(limit=5)
        self.assertEqual(len(limited.rows), 5)
        self.assertEqual(limited.total_count, full.total_count)
        self.assertEqual(limited.total_price_kopecks, full.total_price_kopecks)
        self.assertEqual(limited.total_paid_kopecks, full.total_paid_kopecks)
        self.assertEqual(limited.total_debt_kopecks, full.total_debt_kopecks)

    def test_period_start_inclusive_end_exclusive(self) -> None:
        # seed record 15: 2026-05-31T23:59:00.
        within = self.reports.record_report(
            date_from="2026-05-31T00:00:00", date_to="2026-06-01T00:00:00"
        )
        self.assertEqual(
            [card.record_id for card in within.rows], [15]
        )

        end_at_2359 = self.reports.record_report(
            date_from="2026-05-31T00:00:00", date_to="2026-05-31T23:59:00"
        )
        self.assertEqual(end_at_2359.rows, ())

        start_at_2359 = self.reports.record_report(
            date_from="2026-05-31T23:59:00", date_to="2026-06-01T00:00:00"
        )
        self.assertEqual(
            [card.record_id for card in start_at_2359.rows], [15]
        )

    def test_sorting_is_monotonic(self) -> None:
        default_rows = self.reports.record_report().rows
        starts = [card.planned_start for card in default_rows]
        self.assertEqual(starts, sorted(starts))

        desc_rows = self.reports.record_report(
            sort="planned_start", direction="desc"
        ).rows
        starts_desc = [card.planned_start for card in desc_rows]
        self.assertEqual(starts_desc, sorted(starts_desc, reverse=True))

        price_rows = self.reports.record_report(
            sort="price_kopecks", direction="desc"
        ).rows
        prices = [card.price_kopecks for card in price_rows]
        self.assertEqual(prices, sorted(prices, reverse=True))

    def test_invalid_sort_and_direction_rejected(self) -> None:
        self.assert_app_error(
            ErrorCode.VALIDATION,
            self.reports.record_report,
            sort="unexpected_column",
        )
        self.assert_app_error(
            ErrorCode.VALIDATION,
            self.reports.record_report,
            sort="planned_start",
            direction="sideways",
        )

    # --- вспомогательное -------------------------------------------------
    def _rows(self, sql: str, params: object = ()) -> list[tuple]:
        with self.db() as conn:
            return [tuple(row) for row in conn.execute(sql, params)]


if __name__ == "__main__":
    unittest.main()
