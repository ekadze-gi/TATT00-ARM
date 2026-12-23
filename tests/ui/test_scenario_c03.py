"""AC-F2, сценарий C-03: удаление связанной и чистой записи + отчёты."""

from __future__ import annotations

import unittest
from unittest import mock

from PyQt6.QtCore import QDate

from arm_salon.domain.errors import ErrorCode
from arm_salon.ui.models.report_table import REPORT_R1
from arm_salon.ui.pages import record_card_page

from tests.ui.support import SeededUiCase


class AcF2ScenarioC03Test(SeededUiCase):
    def _open_r1(self, start: tuple[int, int, int], end: tuple[int, int, int]):
        self.window.select_page(6)
        self.process()
        page = self.window.reports_page
        kind_index = page.kind_combo.findData(REPORT_R1)
        self.assertGreaterEqual(kind_index, 0)
        page.kind_combo.setCurrentIndex(kind_index)
        page.from_edit.setDate(QDate(*start))
        page.to_edit.setDate(QDate(*end))
        self.process()
        return page

    def test_c03_related_delete_refused_and_clean_delete_reflected_in_reports(self) -> None:
        # 1. Связанная запись #41 (плановая с предоплатой) не удаляется.
        self.window.select_page(0)
        self.window.records_page.open_record(41)
        self.process()
        card_page = self.window.records_page.card_page
        self.assertFalse(card_page.delete_button.isVisible())

        error = self.assert_app_error(
            ErrorCode.HAS_RELATIONS, self.records.delete, 41
        )
        self.assertEqual(error.details["record_id"], 41)
        self.assertEqual(error.details["relations"], {"payment": 1})
        self.assertEqual(self.records.get_card(41).record_id, 41)

        page = self._open_r1((2026, 12, 1), (2026, 12, 1))
        self.assertIn(41, {int(row.record_id) for row in page.model.rows})

        # 2. Чистая запись удаляется через карточку и исчезает из Р-1.
        booking = self.make_booking(planned_start="2026-12-20T10:00:00")
        self.window.select_page(0)
        self.window.records_page.open_record(booking.record_id)
        self.process()
        card_page = self.window.records_page.card_page
        self.assertTrue(card_page.delete_button.isVisible())
        self.assertTrue(card_page.delete_button.isEnabled())

        with mock.patch.object(
            record_card_page, "ask_confirmation", return_value=True
        ) as ask:
            card_page.delete_button.click()
            self.process()
        ask.assert_called_once()
        self.assert_app_error(
            ErrorCode.NOT_FOUND, self.records.get_card, booking.record_id
        )
        self.assertIs(
            self.window.records_page.currentWidget(),
            self.window.records_page.list_page,
        )

        page = self._open_r1((2026, 12, 20), (2026, 12, 20))
        self.assertEqual(page.model.rowCount(), 0)
        self.assertEqual(page.empty.title_label.text(), "Отчёт пуст")
        self.assertEqual(
            page.empty.message_label.text(),
            "За выбранный период записей нет. Измените период или фильтры.",
        )

        # 3. Отчёт по связанной записи не изменился после удаления другой.
        page = self._open_r1((2026, 12, 1), (2026, 12, 1))
        ids = {int(row.record_id) for row in page.model.rows}
        self.assertEqual(ids, {41})


if __name__ == "__main__":
    unittest.main()
