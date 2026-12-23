"""AC-10: завершение записи, материалы и атомарность."""

from __future__ import annotations

import unittest

from arm_salon.domain.commands import MaterialUsage
from arm_salon.domain.enums import RecordStatus
from arm_salon.domain.errors import ErrorCode

from tests.support import DatabaseTestCase

P = RecordStatus.PLANNED.value
C = RecordStatus.CONFIRMED.value
I = RecordStatus.IN_PROGRESS.value
D = RecordStatus.COMPLETED.value


class Ac10CompletionIntegrationTest(DatabaseTestCase):
    def _started_booking(
        self,
        *,
        planned_start: str = "2026-12-10T10:00:00",
        actual_start: str = "2026-12-10T10:05:00",
        price_kopecks: int = 200_000,
    ):
        booking = self.make_booking(
            planned_start=planned_start, price_kopecks=price_kopecks
        )
        self.records.confirm(booking.record_id, P)
        self.records.start(booking.record_id, C, actual_start=actual_start)
        return booking

    def test_complete_requires_in_progress_status(self) -> None:
        booking = self.make_booking(planned_start="2026-12-10T10:00:00")
        self.assert_app_error(
            ErrorCode.INVALID_TRANSITION,
            self.records.complete,
            booking.record_id,
            P,
            "2026-12-10T12:00:00",
        )
        self.assertEqual(self.records.get_card(booking.record_id).status, P)
        self.assertEqual(self.records.history(booking.record_id), [])

        self.records.confirm(booking.record_id, P)
        self.assert_app_error(
            ErrorCode.INVALID_TRANSITION,
            self.records.complete,
            booking.record_id,
            C,
            "2026-12-10T12:00:00",
        )
        card = self.records.get_card(booking.record_id)
        self.assertEqual(card.status, C)
        self.assertIsNone(card.actual_end)
        self.assertEqual(len(self.records.history(booking.record_id)), 1)

    def test_complete_requires_actual_end_after_actual_start(self) -> None:
        booking = self._started_booking(actual_start="2026-12-10T10:05:00")
        for actual_end in ("2026-12-10T10:05:00", "2026-12-10T10:04:59"):
            with self.subTest(actual_end=actual_end):
                error = self.assert_app_error(
                    ErrorCode.INVALID_ACTUAL_TIME,
                    self.records.complete,
                    booking.record_id,
                    I,
                    actual_end,
                )
                self.assertEqual(error.details["record_id"], booking.record_id)
                self.assertEqual(
                    self.records.get_card(booking.record_id).status, I
                )
                self.assertEqual(self.records.materials(booking.record_id), [])
                self.assertEqual(len(self.records.history(booking.record_id)), 2)

    def test_complete_with_two_materials_writes_expenses_and_cost(self) -> None:
        booking = self._started_booking()
        stock_before = {
            material_id: self.catalog.get_material(material_id).stock_thousandths
            for material_id in (1, 3)
        }
        history_before = len(self.records.history(booking.record_id))

        result = self.records.complete(
            booking.record_id,
            I,
            "2026-12-10T12:05:00",
            [
                MaterialUsage(material_id=1, quantity_thousandths=3_500),
                MaterialUsage(material_id=3, quantity_thousandths=2_000),
            ],
        )

        self.assertEqual(result.record.status, D)
        self.assertEqual(result.record.actual_end, "2026-12-10T12:05:00")
        self.assertEqual(result.materials_cost_kopecks, 32_975)
        self.assertEqual(len(result.materials), 2)
        self.assertEqual(
            [row.total_cost_kopecks for row in result.materials], [2_975, 30_000]
        )
        self.assertEqual(
            sum(row.total_cost_kopecks for row in result.materials),
            result.materials_cost_kopecks,
        )
        self.assertEqual(
            [row.material_id for row in self.records.materials(booking.record_id)],
            [1, 3],
        )
        self.assertEqual(self.records.get_card(booking.record_id).debt_kopecks, 200_000)

        self.assertEqual(
            self.catalog.get_material(1).stock_thousandths,
            stock_before[1] - 3_500,
        )
        self.assertEqual(
            self.catalog.get_material(3).stock_thousandths,
            stock_before[3] - 2_000,
        )

        history = self.records.history(booking.record_id)
        self.assertEqual(len(history), history_before + 1)
        self.assertEqual((history[-1].from_status, history[-1].to_status), (I, D))

    def test_complete_rolls_back_whole_operation_on_shortage(self) -> None:
        booking = self._started_booking()
        stock_before = self.catalog.get_material(1).stock_thousandths
        history_before = len(self.records.history(booking.record_id))

        error = self.assert_app_error(
            ErrorCode.STOCK_SHORTAGE,
            self.records.complete,
            booking.record_id,
            I,
            "2026-12-10T12:05:00",
            [
                MaterialUsage(material_id=1, quantity_thousandths=1_000),
                MaterialUsage(material_id=7, quantity_thousandths=1),  # 0,001 при остатке 0
            ],
        )
        self.assertEqual(error.details["material_id"], 7)
        self.assertEqual(error.details["required"], 1)
        self.assertEqual(error.details["available"], 0)

        # Первая строка материала должна быть откатана вместе со всей операцией.
        self.assertEqual(
            self.catalog.get_material(1).stock_thousandths, stock_before
        )
        self.assertEqual(self.records.materials(booking.record_id), [])
        card = self.records.get_card(booking.record_id)
        self.assertEqual(card.status, I)
        self.assertIsNone(card.actual_end)
        self.assertEqual(len(self.records.history(booking.record_id)), history_before)

    def test_complete_without_materials_is_allowed(self) -> None:
        booking = self._started_booking()
        history_before = len(self.records.history(booking.record_id))
        result = self.records.complete(
            booking.record_id, I, "2026-12-10T12:05:00", []
        )
        self.assertEqual(result.record.status, D)
        self.assertEqual(result.materials, ())
        self.assertEqual(result.materials_cost_kopecks, 0)
        self.assertEqual(self.records.materials(booking.record_id), [])
        self.assertEqual(self.records.get_card(booking.record_id).debt_kopecks, 200_000)
        self.assertEqual(
            len(self.records.history(booking.record_id)), history_before + 1
        )


if __name__ == "__main__":
    unittest.main()
