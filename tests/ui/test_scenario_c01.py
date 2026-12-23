"""AC-27, сценарий C-01: клиент → запись → подтверждение → начало →
завершение → оплата → отчёт Р-1 и выгрузка CSV."""

from __future__ import annotations

import csv
import io
import unittest
from pathlib import Path

from PyQt6.QtCore import QDate
from PyQt6.QtWidgets import QComboBox, QLabel, QLineEdit, QPushButton

from arm_salon.domain.formatting import format_money
from arm_salon.ui.dialogs.client import ClientDialog
from arm_salon.ui.dialogs.record_form import RecordFormDialog
from arm_salon.ui.models.report_table import REPORT_R1, report_headers
from arm_salon.ui.pages import record_card_page
from arm_salon.ui.pages import reports_page as reports_page_module
from arm_salon.ui.pages.reports_page import records_word
from tests.ui.support import SeededUiCase, auto_dialog


class Ac27ScenarioC01Test(SeededUiCase):
    def test_ac27_c01_create_confirm_start_complete_and_pay(self) -> None:
        clients_before = self.count("client")
        client_dialog = self.show_dialog(ClientDialog(self.catalog))
        client_dialog.last_name_edit.setText("Сценариев")
        client_dialog.first_name_edit.setText("Иван")
        client_dialog.middle_name_edit.setText("Петрович")
        client_dialog.phone_edit.setText("+7 999 777-66-55")
        client_dialog.primary_button.click()
        self.process()
        self.assertEqual(client_dialog.result(), 1)
        self.assertEqual(self.count("client"), clients_before + 1)
        client_item = self.catalog.list_clients(search="Сценариев")[0]

        records_before = self.count("record")
        form = self.show_dialog(RecordFormDialog(self.catalog, self.records))
        form.client_combo.setCurrentIndex(
            form.client_combo.findText("Сценариев Иван Петрович")
        )
        form.service_combo.setCurrentIndex(form.service_combo.findText("Коррекция"))
        self.process()
        form.master_combo.setCurrentIndex(
            form.master_combo.findText("Соколова Мария Игоревна")
        )
        form.start_edit.set_iso("2026-12-08T10:15:00")
        form.primary_button.click()
        self.process()

        self.assertEqual(form.result(), 1)
        self.assertEqual(self.count("record"), records_before + 1)
        card = self.records.get_card(form.card.record_id)
        record_id = card.record_id
        self.assertEqual(card.client_id, client_item.client_id)
        self.assertEqual(card.status, "Запланирована")
        self.assertEqual(card.price_kopecks, 500_000)
        self.assertEqual(card.duration_minutes, 60)
        self.assertEqual(card.planned_start, "2026-12-08T10:15:00")
        self.assertEqual(card.planned_end, "2026-12-08T11:15:00")

        self.window.select_page(0)
        self.window.records_page.open_record(record_id)
        self.process()
        card_page = self.window.records_page.card_page
        self.assertEqual(card_page.status_badge.text(), "Запланирована")
        self.assertEqual(card_page.title_label.text(), f"Запись №{record_id}")

        card_page.confirm_button.click()
        self.process()
        card = self.records.get_card(record_id)
        self.assertEqual(card.status, "Подтверждена")
        self.assertEqual(card_page.status_badge.text(), "Подтверждена")

        start_seen = []

        def interact_start(dialog) -> None:
            start_seen.append(dialog)
            dialog.actual_start_edit.set_iso("2026-12-08T10:20:00")
            dialog.primary_button.click()

        with auto_dialog(record_card_page, "StartDialog", interact_start):
            card_page.start_button.click()
            self.process()

        self.assertEqual(len(start_seen), 1)
        self.assertEqual(start_seen[0].result(), 1)
        card = self.records.get_card(record_id)
        self.assertEqual(card.status, "В работе")
        self.assertEqual(card.actual_start, "2026-12-08T10:20:00")
        self.assertEqual(card_page.status_badge.text(), "В работе")

        completion_seen = []

        def interact_completion(dialog) -> None:
            completion_seen.append(dialog)
            dialog.actual_end_edit.set_iso("2026-12-08T11:20:00")
            add_button = dialog.findChild(QPushButton, "addMaterialAction")
            add_button.click()
            pickers = dialog.findChildren(QComboBox, "materialPicker")
            self.assertEqual(len(pickers), 1)
            picker = pickers[0]
            picker.setCurrentIndex(picker.findText("Краска чёрная (мл)"))
            quantity = dialog.findChild(QLineEdit, "quantityEdit")
            quantity.setText("1")
            self.process()
            total = dialog.findChild(QLabel, "TotalsText")
            self.assertEqual(total.text(), "Итого по материалам: 8,50 ₽")
            dialog.primary_button.click()

        with auto_dialog(record_card_page, "CompletionDialog", interact_completion):
            card_page.complete_button.click()
            self.process()

        self.assertEqual(len(completion_seen), 1)
        self.assertEqual(completion_seen[0].result(), 1)
        card = self.records.get_card(record_id)
        self.assertEqual(card.status, "Завершена")
        self.assertEqual(card.actual_end, "2026-12-08T11:20:00")
        self.assertEqual(card_page.status_badge.text(), "Завершена")

        payment_seen = []

        def interact_payment(dialog) -> None:
            payment_seen.append(dialog)
            dialog.primary_button.click()

        with auto_dialog(record_card_page, "PaymentDialog", interact_payment):
            card_page.payment_button.click()
            self.process()

        self.assertEqual(len(payment_seen), 1)
        self.assertEqual(payment_seen[0].result(), 1)
        card = self.records.get_card(record_id)
        self.assertEqual(card.net_paid_kopecks, 500_000)
        self.assertEqual(card.remaining_kopecks, 0)
        self.assertEqual(card.debt_kopecks, 0)

        card_page.reload()
        self.process()
        self.assertEqual(card_page.paid_value.text(), "5 000,00 ₽")
        self.assertEqual(card_page.remaining_value.text(), "0,00 ₽")
        self.assertEqual(card_page.history_model.rowCount(), 3)
        self.assertEqual(card_page.payments_model.rowCount(), 1)
        self.assertEqual(card_page.materials_model.rowCount(), 1)

        history = self.records.history(record_id)
        self.assertEqual(
            [(entry.from_status, entry.to_status) for entry in history],
            [
                ("Запланирована", "Подтверждена"),
                ("Подтверждена", "В работе"),
                ("В работе", "Завершена"),
            ],
        )
        payments = self.records.payments(record_id)
        self.assertEqual(len(payments), 1)
        self.assertEqual(payments[0].kind, "payment")
        self.assertEqual(payments[0].amount_kopecks, 500_000)
        expenses = self.records.materials(record_id)
        self.assertEqual(len(expenses), 1)
        self.assertEqual(expenses[0].quantity_thousandths, 1_000)
        self.assertEqual(expenses[0].total_cost_kopecks, 850)
        self.assertEqual(
            self.scalar("SELECT stock_thousandths FROM material WHERE id = ?", (1,)),
            472_500,
        )

        for button in (
            card_page.confirm_button,
            card_page.edit_button,
            card_page.start_button,
            card_page.complete_button,
            card_page.cancel_button,
            card_page.no_show_button,
            card_page.payment_button,
            card_page.refund_button,
            card_page.delete_button,
        ):
            self.assertFalse(button.isVisible(), button.objectName())

        # Шаг отчёта: после оплаты открываем «Отчёты» и формируем Р-1.
        self.window.select_page(6)
        self.process()
        reports = self.window.reports_page
        kind_index = reports.kind_combo.findData(REPORT_R1)
        self.assertGreaterEqual(kind_index, 0)
        reports.kind_combo.setCurrentIndex(kind_index)
        reports.from_edit.setDate(QDate(2026, 12, 8))
        reports.to_edit.setDate(QDate(2026, 12, 8))
        self.process()

        result = self.reports.record_report(
            date_from="2026-12-08T00:00:00", date_to="2026-12-09T00:00:00"
        )
        self.assertEqual(reports.model.rowCount(), result.total_count)
        self.assertEqual(reports.model.rowCount(), 2)
        row_index = next(
            index
            for index, row in enumerate(reports.model.rows)
            if int(row.record_id) == record_id
        )
        row_cells = tuple(
            str(reports.model.index(row_index, column).data())
            for column in range(reports.model.columnCount())
        )
        self.assertEqual(
            row_cells,
            (
                "2",
                "08.12.2026 10:15",
                "Сценариев Иван Петрович",
                "+7 (999) 777-66-55",
                "Соколова Мария Игоревна",
                "Коррекция",
                "Завершена",
                "60 мин",
                "60 мин",
                "5 000,00 ₽",
                "5 000,00 ₽",
                "0,00 ₽",
            ),
        )
        self.assertEqual(
            reports.totals_label.text(),
            "Итого: 2 записи · Σ план: 300 мин · Σ факт: 60 мин · "
            "Стоимость: 23 000,00 ₽ · Оплачено: 10 000,00 ₽ · "
            "Остаток: 13 000,00 ₽",
        )

        target = Path(self._tmp.name) / "c01-report.csv"
        self.addCleanup(target.unlink, missing_ok=True)

        def interact_export(dialog) -> None:
            dialog.path_edit.setText(str(target))
            dialog.primary_button.click()

        with auto_dialog(reports_page_module, "ExportDialog", interact_export):
            reports.open_export()
        self.process()

        self.assertTrue(target.is_file())
        csv_rows = list(
            csv.reader(
                io.StringIO(target.read_text(encoding="utf-8-sig")),
                delimiter=";",
            )
        )
        self.assertEqual(csv_rows[0], ["Р-1. Записи за период"])
        self.assertEqual(csv_rows[1], ["Период", "08.12.2026 — 08.12.2026"])
        self.assertEqual(csv_rows[3], [])
        self.assertEqual(tuple(csv_rows[4]), report_headers(REPORT_R1))
        csv_row = next(
            row for row in csv_rows[5 : 5 + result.total_count]
            if row[2] == "Сценариев Иван Петрович"
        )
        self.assertEqual(tuple(csv_row), row_cells)
        self.assertIn(["Количество", "2"], csv_rows)
        self.assertIn(["Σ стоимость", "23 000,00 ₽"], csv_rows)
        self.assertIn(["Σ оплачено", "10 000,00 ₽"], csv_rows)
        self.assertIn(["Σ остаток", "13 000,00 ₽"], csv_rows)


if __name__ == "__main__":
    unittest.main()
