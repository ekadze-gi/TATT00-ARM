"""F6: кнопка удаления только для чистой запланированной записи."""

from __future__ import annotations

import unittest

from arm_salon.domain.enums import RecordStatus
from arm_salon.domain.errors import ErrorCode

from tests.ui.support import SeededUiCase

P = RecordStatus.PLANNED.value


class RecordDeletionUiTest(SeededUiCase):
    def _open_card(self, record_id: int):
        self.window.select_page(0)
        self.window.records_page.open_record(record_id)
        self.process()
        return self.window.records_page.card_page

    def test_seed_41_related_delete_hidden_and_seed_43_clean_delete_visible(self) -> None:
        card_page = self._open_card(41)
        self.assertFalse(card_page.delete_button.isVisible())
        self.assertFalse(card_page.delete_button.isEnabled())
        self.assert_app_error(
            ErrorCode.HAS_RELATIONS, self.records.delete, 41
        )
        self.assertEqual(self.records.get_card(41).record_id, 41)

        card_page = self._open_card(43)
        self.assertTrue(card_page.delete_button.isVisible())
        self.assertTrue(card_page.delete_button.isEnabled())

    def test_delete_hidden_for_material_and_history_relations(self) -> None:
        cases = (
            (
                "material_expense",
                "2026-12-20T10:00:00",
                "INSERT INTO material_expense "
                "(record_id, material_id, quantity_thousandths, unit_cost_kopecks, "
                " total_cost_kopecks, created_at) "
                "VALUES (?, 1, 1000, 850, 850, '2026-12-20T10:00:00')",
            ),
            (
                "record_history",
                "2026-12-21T10:00:00",
                "INSERT INTO record_history "
                "(record_id, from_status, to_status, changed_at, comment) "
                "VALUES (?, NULL, ?, '2026-12-20T10:00:00', 'fixture')",
            ),
        )
        for relation, planned_start, insert_sql in cases:
            with self.subTest(relation=relation):
                booking = self.make_booking(planned_start=planned_start)
                params = (
                    (booking.record_id,)
                    if relation == "material_expense"
                    else (booking.record_id, P)
                )
                with self.db() as conn:
                    conn.execute(insert_sql, params)

                card_page = self._open_card(booking.record_id)
                self.assertFalse(card_page.delete_button.isVisible())
                self.assertFalse(card_page.delete_button.isEnabled())

                error = self.assert_app_error(
                    ErrorCode.HAS_RELATIONS,
                    self.records.delete,
                    booking.record_id,
                )
                self.assertIn(relation, error.details["relations"])
                self.assertEqual(
                    self.records.get_card(booking.record_id).record_id,
                    booking.record_id,
                )


if __name__ == "__main__":
    unittest.main()
