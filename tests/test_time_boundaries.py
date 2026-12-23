"""AC-5 (интеграция): старт в прошлом, длительность и границы периода."""

from __future__ import annotations

import unittest

from arm_salon.domain.commands import CreateRecordCommand
from arm_salon.domain.errors import ErrorCode

from tests.support import DatabaseTestCase


class Ac5TimeBoundariesIntegrationTest(DatabaseTestCase):
    def test_create_start_one_minute_in_past_is_rejected(self) -> None:
        client = self.create_client()
        records_before = self.count("record")
        error = self.assert_app_error(
            ErrorCode.PLANNED_IN_PAST,
            self.records.create,
            CreateRecordCommand(
                client_id=client.id,
                master_id=1,
                service_id=6,
                planned_start="2026-12-08T09:59:00",
            ),
        )
        self.assertEqual(error.details["planned_start"], "2026-12-08T09:59:00")
        self.assertEqual(self.count("record"), records_before)

    def test_created_record_end_equals_start_plus_duration(self) -> None:
        booking = self.make_booking(
            planned_start="2027-05-31T23:59:00", duration_minutes=60
        )
        self.assertEqual(booking.service.duration_minutes, 60)
        self.assertEqual(booking.card.planned_start, "2027-05-31T23:59:00")
        self.assertEqual(booking.card.planned_end, "2027-06-01T00:59:00")

    def test_day_period_includes_2359_and_excludes_next_midnight(self) -> None:
        late = self.make_booking(
            planned_start="2027-05-31T23:59:00", duration_minutes=30
        )
        midnight = self.make_booking(
            planned_start="2027-06-01T00:00:00", duration_minutes=30
        )

        within_day = self.records.list_records(
            date_from="2027-05-31T00:00:00", date_to="2027-06-01T00:00:00"
        )
        self.assertEqual(
            {card.record_id for card in within_day.rows}, {late.record_id}
        )
        self.assertNotIn(midnight.record_id, {card.record_id for card in within_day.rows})

        next_day = self.records.list_records(
            date_from="2027-06-01T00:00:00", date_to="2027-06-02T00:00:00"
        )
        self.assertEqual(
            {card.record_id for card in next_day.rows}, {midnight.record_id}
        )

        before_midnight = self.records.list_records(
            date_from="2027-05-31T00:00:00", date_to="2027-05-31T23:59:00"
        )
        self.assertNotIn(
            late.record_id, {card.record_id for card in before_midnight.rows}
        )


if __name__ == "__main__":
    unittest.main()
