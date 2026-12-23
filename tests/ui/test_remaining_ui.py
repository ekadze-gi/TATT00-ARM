"""F7 (UI): карточка и Р-1 показывают одинаковый остаток."""

from __future__ import annotations

import unittest

from PyQt6.QtCore import QDate

from arm_salon.domain.formatting import format_money
from arm_salon.ui.models.report_table import REPORT_R1

from tests.ui.support import SeededUiCase


class RemainingUiTest(SeededUiCase):
    def test_card_and_r1_show_identical_remaining_for_terminal_and_debt_records(
        self,
    ) -> None:
        expected = {
            27: 0,  # Отменена, полный возврат
            35: 0,  # Неявка
            5: 900_000,  # Завершена, частичная оплата
        }

        card_page = self.window.records_page.card_page
        for record_id, remaining in expected.items():
            with self.subTest(record_id=record_id, screen="card"):
                self.window.select_page(0)
                self.window.records_page.open_record(record_id)
                self.process()
                card = self.records.get_card(record_id)
                self.assertEqual(card.remaining_kopecks, remaining)
                self.assertEqual(
                    card_page.remaining_value.text(), format_money(remaining)
                )

        self.window.select_page(6)
        self.process()
        page = self.window.reports_page
        index = page.kind_combo.findData(REPORT_R1)
        self.assertGreaterEqual(index, 0)
        page.kind_combo.setCurrentIndex(index)
        page.from_edit.setDate(QDate(2026, 1, 1))
        page.to_edit.setDate(QDate(2026, 12, 31))
        self.process()

        report = self.reports.record_report(
            date_from="2026-01-01T00:00:00", date_to="2027-01-01T00:00:00"
        )
        service_remaining = {
            card.record_id: card.remaining_kopecks for card in report.rows
        }
        table_remaining = {
            int(row.record_id): int(row.remaining_kopecks)
            for row in page.model.rows
        }
        self.assertEqual(table_remaining, service_remaining)

        for record_id, remaining in expected.items():
            with self.subTest(record_id=record_id, screen="r1"):
                self.assertEqual(table_remaining[record_id], remaining)
                row_index = next(
                    index
                    for index, row in enumerate(page.model.rows)
                    if int(row.record_id) == record_id
                )
                self.assertEqual(
                    str(page.model.index(row_index, 11).data()),
                    format_money(remaining),
                )

        total_remaining = sum(
            card.remaining_kopecks for card in report.rows
        )
        self.assertIn(
            f"Остаток: {format_money(total_remaining)}",
            page.totals_label.text(),
        )


if __name__ == "__main__":
    unittest.main()
