"""AC-14: снимок цены и длительности услуги в записи."""

from __future__ import annotations

import unittest

from arm_salon.domain.commands import (
    CreateRecordCommand,
    UpdateServiceCommand,
)
from arm_salon.services.report_service import ReportService

from tests.support import DatabaseTestCase


class Ac14PriceSnapshotIntegrationTest(DatabaseTestCase):
    def _existing_record_with_payment(self) -> tuple[int, int]:
        client = self.create_client()
        card = self.records.create(
            CreateRecordCommand(
                client_id=client.id,
                master_id=1,
                service_id=6,
                planned_start="2027-05-01T10:00:00",
            )
        )
        self.records.add_payment(card.record_id, 50_000)
        return client.id, card.record_id

    def _update_seed_service(
        self, price_kopecks: int = 999_000, duration_minutes: int = 45
    ) -> None:
        service = self.catalog.get_service(6)
        self.catalog.update_service(
            UpdateServiceCommand(
                service_id=6,
                name=service.name,
                price_kopecks=price_kopecks,
                duration_minutes=duration_minutes,
                description=service.description,
                is_active=True,
            )
        )

    def test_service_change_does_not_alter_existing_record_or_payments(self) -> None:
        _client_id, record_id = self._existing_record_with_payment()
        card_before = self.records.get_card(record_id)
        payments_before = [
            (row.id, row.kind, row.amount_kopecks)
            for row in self.records.payments(record_id)
        ]
        self.assertEqual(card_before.price_kopecks, 123_456)
        self.assertEqual(card_before.duration_minutes, 30)
        self.assertEqual(card_before.planned_end, "2027-05-01T10:30:00")

        self._update_seed_service()

        card_after = self.records.get_card(record_id)
        self.assertEqual(card_after.price_kopecks, 123_456)
        self.assertEqual(card_after.duration_minutes, 30)
        self.assertEqual(card_after.planned_end, "2027-05-01T10:30:00")
        self.assertEqual(card_after.payments_kopecks, 50_000)
        self.assertEqual(card_after.paid_kopecks, 50_000)
        self.assertEqual(
            [
                (row.id, row.kind, row.amount_kopecks)
                for row in self.records.payments(record_id)
            ],
            payments_before,
        )

    def test_service_change_does_not_alter_reports(self) -> None:
        self._existing_record_with_payment()
        before_master = self.reports.by_master()
        before_service = self.reports.by_service()
        row_before = next(
            row for row in before_service.rows if row.service_id == 6
        )
        self.assertEqual(row_before.records_count, 3)
        self.assertEqual(row_before.revenue_kopecks, 370_368)

        self._update_seed_service()

        after_master = ReportService(self.db_path).by_master()
        after_service = ReportService(self.db_path).by_service()
        self.assertEqual(after_master.rows, before_master.rows)
        self.assertEqual(after_master.totals, before_master.totals)
        self.assertEqual(after_service.rows, before_service.rows)
        self.assertEqual(after_service.totals, before_service.totals)
        row_after = next(row for row in after_service.rows if row.service_id == 6)
        self.assertEqual(row_after.revenue_kopecks, 370_368)

    def test_new_record_uses_updated_service_values(self) -> None:
        self._update_seed_service(price_kopecks=999_000, duration_minutes=45)
        client = self.create_client()
        card = self.records.create(
            CreateRecordCommand(
                client_id=client.id,
                master_id=1,
                service_id=6,
                planned_start="2027-05-02T10:00:00",
            )
        )
        self.assertEqual(card.price_kopecks, 999_000)
        self.assertEqual(card.duration_minutes, 45)
        self.assertEqual(card.planned_end, "2027-05-02T10:45:00")


if __name__ == "__main__":
    unittest.main()
