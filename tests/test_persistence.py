"""AC-3: сохранность данных после перезапуска и защита от повторного seed."""

from __future__ import annotations

import io
import unittest
from contextlib import redirect_stderr, redirect_stdout

import scripts.seed_demo as seed_script
from arm_salon.db.connection import check_ready
from arm_salon.db.seed_demo import seed_demo
from arm_salon.domain.errors import ErrorCode
from arm_salon.domain.models import Client, RecordCard
from arm_salon.services.catalog_service import CatalogService
from arm_salon.services.record_service import RecordService
from arm_salon.services.report_service import ReportService

from tests.support import DatabaseTestCase


class Ac3PersistenceIntegrationTest(DatabaseTestCase):
    def test_created_client_record_and_payment_survive_reopen(self) -> None:
        booking = self.make_booking(
            planned_start="2026-12-20T10:00:00", price_kopecks=200_000
        )
        payment = self.records.add_payment(booking.record_id, 50_000)
        records_before = self.count("record")
        payments_before = self.count("payment")

        info = check_ready(self.db_path)
        self.assertEqual(info["user_version"], 1)
        self.assertEqual(info["foreign_keys"], 1)
        self.assertEqual(len(info["tables"]), 10)

        reopened_catalog = CatalogService(self.db_path)
        reopened_records = RecordService(self.db_path)
        reopened_reports = ReportService(self.db_path)

        client = reopened_catalog.get_client(booking.client.id)
        self.assertIsInstance(client, Client)
        self.assertEqual(client.last_name, booking.client.last_name)
        self.assertEqual(client.phone, booking.client.phone)

        card = reopened_records.get_card(booking.record_id)
        self.assertIsInstance(card, RecordCard)
        self.assertEqual(card.status, "Запланирована")
        self.assertEqual(card.price_kopecks, 200_000)
        self.assertEqual(card.payments_kopecks, 50_000)
        self.assertEqual(card.paid_kopecks, 50_000)
        self.assertEqual(card.remaining_kopecks, 150_000)

        payments = reopened_records.payments(booking.record_id)
        self.assertEqual([row.id for row in payments], [payment.id])
        self.assertEqual(payments[0].kind, "payment")
        self.assertEqual(payments[0].amount_kopecks, 50_000)

        self.assertEqual(self.count("record"), records_before)
        self.assertEqual(self.count("payment"), payments_before)
        self.assertEqual(
            reopened_reports.record_report().total_count, records_before
        )

    def test_deleted_material_is_not_restored_on_reopen(self) -> None:
        self.assertEqual(self.catalog.get_material(6).stock_thousandths, 100_000)
        self.catalog.delete_material(6)
        records_before = self.count("record")

        reopened = CatalogService(self.db_path)
        self.assert_app_error(ErrorCode.NOT_FOUND, reopened.get_material, 6)
        self.assertEqual(self.count("material"), 6)
        self.assertEqual(self.count("record"), records_before)
        self.assertEqual(check_ready(self.db_path)["foreign_keys"], 1)

    def test_second_seed_function_call_refused_without_changes(self) -> None:
        records_before = self.count("record")
        with self.db() as conn:
            error = self.assert_app_error(
                ErrorCode.VALIDATION, seed_demo, conn
            )
        self.assertIn("existing_rows", error.details)
        self.assertEqual(self.count("record"), records_before)
        self.assertEqual(self.count("client"), 25)

    def test_cli_seed_second_run_returns_exit_code_2(self) -> None:
        records_before = self.count("record")
        stdout = io.StringIO()
        stderr = io.StringIO()
        with redirect_stdout(stdout), redirect_stderr(stderr):
            exit_code = seed_script.main(["--db", str(self.db_path)])
        self.assertEqual(exit_code, 2)
        self.assertIn("ОТКАЗ", stderr.getvalue())
        self.assertEqual(self.count("record"), records_before)


if __name__ == "__main__":
    unittest.main()
