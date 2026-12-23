"""AC-16: поиск, фильтры, сортировка и пустой результат экрана записей."""

from __future__ import annotations

import unittest

from PyQt6.QtCore import QDate, Qt

from tests.ui.support import SeededUiCase

TOTAL_RECORDS = 56


class Ac16RecordsSearchTest(SeededUiCase):
    def setUp(self) -> None:
        super().setUp()
        self.window.select_page(0)
        self.window.records_page.show_list()
        self.process()
        self.page = self.window.records_page.list_page

    def _ids(self) -> list[int]:
        return [
            self.page.model.record_at(row).record_id
            for row in range(self.page.model.rowCount())
        ]

    def _set_search(self, text: str) -> None:
        self.page.search_edit.setText(text)
        self.process()

    def test_ac16_search_by_client_name_phone_and_master(self) -> None:
        cases = [
            ("щукин", {1, 41}),
            ("999123", {1, 41}),
            ("Ёлкин", None),
        ]
        for query, expected_ids in cases:
            with self.subTest(query=query):
                self._set_search(query)
                ids = set(self._ids())
                if expected_ids is not None:
                    self.assertEqual(ids, expected_ids)
                else:
                    expected_count = len(self.records.list_records(master_id=1).rows)
                    self.assertEqual(len(ids), expected_count)
                    self.assertGreater(expected_count, 0)

    def test_ac16_search_is_case_insensitive_and_trims_edges(self) -> None:
        variants = [
            "  щукин  ",
            "ЩУКИН",
            "  999123  ",
            "  ЁЛКИН  ",
        ]
        for query in variants:
            with self.subTest(query=query):
                self._set_search(query)
                self.assertGreater(self.page.model.rowCount(), 0)
                self.assertNotEqual(
                    self.page.stack.currentIndex(),
                    1,
                    "Поиск не должен приводить к пустому состоянию для известных данных",
                )
        self._set_search("  ЩуКиН  ")
        self.assertEqual(set(self._ids()), {1, 41})

    def test_ac16_period_filter_includes_boundaries(self) -> None:
        period = self.page.period_filter
        period.enabled_box.setChecked(True)
        period.from_edit.setDate(QDate(2026, 12, 1))
        period.to_edit.setDate(QDate(2026, 12, 31))
        self.process()

        self.assertEqual(set(self._ids()), {41, 42, 55})
        for row in range(self.page.model.rowCount()):
            card = self.page.model.record_at(row)
            self.assertGreaterEqual(card.planned_start, "2026-12-01T00:00:00")
            self.assertLess(card.planned_start, "2027-01-01T00:00:00")

    def test_ac16_filters_combine_with_and(self) -> None:
        self.page.status_combo.setCurrentIndex(self.page.status_combo.findText("Запланирована"))
        self.page.master_combo.setCurrentIndex(self.page.master_combo.findData(1))
        self.page.service_combo.setCurrentIndex(self.page.service_combo.findData(1))
        period = self.page.period_filter
        period.enabled_box.setChecked(True)
        period.from_edit.setDate(QDate(2027, 1, 1))
        period.to_edit.setDate(QDate(2027, 12, 31))
        self.process()

        self.assertEqual(set(self._ids()), {43, 48})
        for row in range(self.page.model.rowCount()):
            card = self.page.model.record_at(row)
            self.assertEqual(card.status, "Запланирована")
            self.assertEqual(card.master_id, 1)
            self.assertEqual(card.service_id, 1)
            self.assertGreaterEqual(card.planned_start, "2027-01-01T00:00:00")
            self.assertLess(card.planned_start, "2028-01-01T00:00:00")

    def test_ac16_service_filter_returns_only_selected_service(self) -> None:
        expected = [
            card
            for card in self.records.list_records().rows
            if card.service_id == 1
        ]
        self.page.service_combo.setCurrentIndex(self.page.service_combo.findData(1))
        self.process()
        self.assertEqual(self.page.model.rowCount(), len(expected))
        self.assertEqual(set(self._ids()), {card.record_id for card in expected})
        for row in range(self.page.model.rowCount()):
            self.assertEqual(self.page.model.record_at(row).service_id, 1)

    def test_ac16_reset_filters_restores_full_list(self) -> None:
        self._set_search("щукин")
        self.page.status_combo.setCurrentIndex(self.page.status_combo.findText("Завершена"))
        self.page.master_combo.setCurrentIndex(self.page.master_combo.findData(1))
        self.page.service_combo.setCurrentIndex(self.page.service_combo.findData(1))
        period = self.page.period_filter
        period.enabled_box.setChecked(True)
        period.from_edit.setDate(QDate(2026, 1, 1))
        period.to_edit.setDate(QDate(2026, 12, 31))
        self.process()

        self.page.reset_button.click()
        self.process()

        self.assertEqual(self.page.search_edit.text(), "")
        self.assertEqual(self.page.status_combo.currentIndex(), 0)
        self.assertEqual(self.page.master_combo.currentIndex(), 0)
        self.assertEqual(self.page.service_combo.currentIndex(), 0)
        self.assertFalse(period.enabled_box.isChecked())
        self.assertFalse(period.from_edit.isEnabled())
        self.assertFalse(period.to_edit.isEnabled())
        self.assertEqual(self.page.model.rowCount(), TOTAL_RECORDS)
        self.assertFalse(self.page.notice.isVisible())

    def test_ac16_invalid_period_shows_notice_and_then_recovers(self) -> None:
        period = self.page.period_filter
        period.enabled_box.setChecked(True)
        period.from_edit.setDate(QDate(2027, 1, 1))
        period.to_edit.setDate(QDate(2026, 1, 1))
        self.process()

        self.assertTrue(self.page.notice.isVisible())
        self.assertEqual(
            self.page.notice.text(),
            "Дата начала периода позже даты окончания.",
        )

        period.to_edit.setDate(QDate(2027, 12, 31))
        self.process()
        self.assertFalse(self.page.notice.isVisible())
        self.assertGreater(self.page.model.rowCount(), 0)

    def test_ac16_sorting_by_date_amount_and_client_updates_indicator(self) -> None:
        header = self.page.table.horizontalHeader()
        self.assertEqual(header.sortIndicatorSection(), 0)
        self.assertEqual(header.sortIndicatorOrder(), Qt.SortOrder.AscendingOrder)
        dates = [self.page.model.record_at(row).planned_start for row in range(self.page.model.rowCount())]
        self.assertEqual(dates, sorted(dates))

        header.sectionClicked.emit(0)
        self.process()
        self.assertEqual(header.sortIndicatorSection(), 0)
        self.assertEqual(header.sortIndicatorOrder(), Qt.SortOrder.DescendingOrder)
        dates = [self.page.model.record_at(row).planned_start for row in range(self.page.model.rowCount())]
        self.assertEqual(dates, sorted(dates, reverse=True))

        header.sectionClicked.emit(1)
        self.process()
        self.assertEqual(header.sortIndicatorSection(), 1)
        self.assertEqual(header.sortIndicatorOrder(), Qt.SortOrder.AscendingOrder)
        clients = [
            self.page.model.record_at(row).client_full_name.casefold()
            for row in range(self.page.model.rowCount())
        ]
        self.assertEqual(clients, sorted(clients))

        header.sectionClicked.emit(5)
        self.process()
        self.assertEqual(header.sortIndicatorSection(), 5)
        self.assertEqual(header.sortIndicatorOrder(), Qt.SortOrder.AscendingOrder)
        prices = [self.page.model.record_at(row).price_kopecks for row in range(self.page.model.rowCount())]
        self.assertEqual(prices, sorted(prices))

        header.sectionClicked.emit(5)
        self.process()
        self.assertEqual(header.sortIndicatorOrder(), Qt.SortOrder.DescendingOrder)
        prices = [self.page.model.record_at(row).price_kopecks for row in range(self.page.model.rowCount())]
        self.assertEqual(prices, sorted(prices, reverse=True))

    def test_ac16_empty_result_offers_reset_and_restores_list(self) -> None:
        self._set_search("нет-такого-клиента")

        self.assertEqual(self.page.stack.currentIndex(), 1)
        self.assertTrue(self.page.empty.title_label.isVisible())
        self.assertEqual(self.page.empty.title_label.text(), "Записей не найдено")
        self.assertEqual(
            self.page.empty.message_label.text(),
            "По заданным условиям записей нет. Сбросьте фильтры или измените запрос.",
        )
        self.assertEqual(self.page.empty.action_button.text(), "Сбросить фильтры")

        self.page.empty.action_button.click()
        self.process()
        self.assertEqual(self.page.search_edit.text(), "")
        self.assertEqual(self.page.model.rowCount(), TOTAL_RECORDS)
        self.assertEqual(self.page.stack.currentIndex(), 0)


if __name__ == "__main__":
    unittest.main()
