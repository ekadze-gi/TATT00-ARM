"""AC-9: допуск мастеров к услугам и проверка пересечений интервалов."""

from __future__ import annotations

import unittest

from arm_salon.domain.commands import CreateRecordCommand, UpdateRecordCommand
from arm_salon.domain.enums import RecordStatus
from arm_salon.domain.errors import ErrorCode

from tests.support import DatabaseTestCase

P = RecordStatus.PLANNED.value


class Ac9SchedulingIntegrationTest(DatabaseTestCase):
    def test_only_allowed_masters_are_listed_for_service(self) -> None:
        expected = {1: [1], 2: [2, 4], 6: [1, 2, 3, 4]}
        for service_id, masters in expected.items():
            with self.subTest(service_id=service_id):
                rows = self.catalog.list_allowed_masters(service_id)
                self.assertEqual(
                    sorted(row["master_id"] for row in rows), masters
                )
                self.assertEqual(
                    {row["service_id"] for row in rows}, {service_id}
                )

    def test_disallowed_master_is_not_saved(self) -> None:
        client = self.create_client()
        records_before = self.count("record")
        error = self.assert_app_error(
            ErrorCode.MASTER_NOT_ALLOWED,
            self.records.create,
            CreateRecordCommand(
                client_id=client.id,
                master_id=3,  # мастер 3 не допущен к услуге 1
                service_id=1,
                planned_start="2027-01-15T10:00:00",
            ),
        )
        self.assertEqual(error.details["master_id"], 3)
        self.assertEqual(error.details["service_id"], 1)
        self.assertEqual(self.count("record"), records_before)

    def test_one_minute_overlap_is_rejected(self) -> None:
        client = self.create_client()
        records_before = self.count("record")
        # record 43: мастер 1, 2027-01-15 12:00–16:00.
        error = self.assert_app_error(
            ErrorCode.TIME_OVERLAP,
            self.records.create,
            CreateRecordCommand(
                client_id=client.id,
                master_id=1,
                service_id=6,
                planned_start="2027-01-15T15:59:00",
            ),
        )
        self.assertEqual(error.details["master_id"], 1)
        self.assertIn(43, error.details["record_ids"])
        self.assertEqual(self.count("record"), records_before)

    def test_adjacent_interval_end_equals_start_is_accepted(self) -> None:
        client = self.create_client()
        card = self.records.create(
            CreateRecordCommand(
                client_id=client.id,
                master_id=1,
                service_id=6,
                planned_start="2027-01-15T16:00:00",
            )
        )
        self.assertEqual(card.planned_start, "2027-01-15T16:00:00")
        self.assertEqual(card.planned_end, "2027-01-15T16:30:00")

    def test_other_master_accepts_same_interval(self) -> None:
        client = self.create_client()
        card = self.records.create(
            CreateRecordCommand(
                client_id=client.id,
                master_id=2,
                service_id=6,
                planned_start="2027-01-15T15:59:00",
            )
        )
        self.assertEqual(card.master_id, 2)
        self.assertEqual(card.status, P)

    def test_update_rechecks_overlaps(self) -> None:
        # record 43 переносим на время record 44 (тот же мастер 1).
        error = self.assert_app_error(
            ErrorCode.TIME_OVERLAP,
            self.records.update,
            UpdateRecordCommand(
                record_id=43,
                expected_status=P,
                client_id=4,
                master_id=1,
                service_id=1,
                planned_start="2027-01-22T10:00:00",
            ),
        )
        self.assertIn(44, error.details["record_ids"])
        record = self.records.get_record(43)
        self.assertEqual(record.planned_start, "2027-01-15T12:00:00")
        self.assertEqual(record.status, P)

    def test_update_rechecks_master_allowance(self) -> None:
        error = self.assert_app_error(
            ErrorCode.MASTER_NOT_ALLOWED,
            self.records.update,
            UpdateRecordCommand(
                record_id=43,
                expected_status=P,
                client_id=4,
                master_id=3,  # мастер 3 не допущен к услуге 1
                service_id=1,
                planned_start="2027-01-15T12:00:00",
            ),
        )
        self.assertEqual(error.details["master_id"], 3)
        self.assertEqual(error.details["service_id"], 1)
        record = self.records.get_record(43)
        self.assertEqual(record.master_id, 1)
        self.assertEqual(record.status, P)


if __name__ == "__main__":
    unittest.main()
