"""AC-28, сценарий C-02: оплата 500,00 ₽, отмена с возвратом, поиск,
фильтры, сортировка и сохранность после перезапуска."""

from __future__ import annotations

import unittest

from PyQt6.QtCore import QDate, Qt

from arm_salon.services.catalog_service import CatalogService
from arm_salon.services.record_service import RecordService
from arm_salon.ui.dialogs.record_form import RecordFormDialog
from arm_salon.ui.pages import record_card_page
from tests.ui.support import SeededUiCase, auto_dialog


class Ac28ScenarioC02Test(SeededUiCase):
    def test_ac28_c02_payment_cancel_refund_search_and_restart(self) -> None:
        form = self.show_dialog(RecordFormDialog(self.catalog, self.records))
        form.client_combo.setCurrentIndex(
            form.client_combo.findText("Титова Алиса Дмитриевна")
        )
        form.service_combo.setCurrentIndex(form.service_combo.findText("Коррекция"))
        self.process()
        form.master_combo.setCurrentIndex(
            form.master_combo.findText("Ёлкин Артём Викторович")
        )
        form.start_edit.set_iso("2026-12-11T12:00:00")
        form.primary_button.click()
        self.process()
        self.assertEqual(form.result(), 1)
        record_id = form.card.record_id

        self.window.select_page(0)
        self.window.records_page.open_record(record_id)
        self.process()
        card_page = self.window.records_page.card_page
        self.assertEqual(card_page.status_badge.text(), "Запланирована")

        payment_seen = []

        def interact_payment(dialog) -> None:
            payment_seen.append(dialog)
            dialog.amount_edit.setText("500,00")
            dialog.primary_button.click()

        with auto_dialog(record_card_page, "PaymentDialog", interact_payment):
            card_page.payment_button.click()
            self.process()

        self.assertEqual(len(payment_seen), 1)
        self.assertEqual(payment_seen[0].payment.amount_kopecks, 50_000)
        card = self.records.get_card(record_id)
        self.assertEqual(card.net_paid_kopecks, 50_000)
        self.assertEqual(card_page.paid_value.text(), "500,00 ₽")
        self.assertEqual(card_page.remaining_value.text(), "4 500,00 ₽")

        cancel_seen = []

        def interact_cancel(dialog) -> None:
            cancel_seen.append(dialog)
            self.assertFalse(dialog.refund_box.isHidden())
            self.assertEqual(dialog.refund_box.text(), "Подтверждаю возврат 500,00 ₽")
            dialog.refund_box.setChecked(True)
            dialog.primary_button.click()

        with auto_dialog(record_card_page, "CancelDialog", interact_cancel):
            card_page.cancel_button.click()
            self.process()

        self.assertEqual(len(cancel_seen), 1)
        self.assertEqual(cancel_seen[0].result(), 1)
        card = self.records.get_card(record_id)
        self.assertEqual(card.status, "Отменена")
        self.assertEqual(card.net_paid_kopecks, 0)
        self.assertEqual(card.refund_kopecks, 50_000)
        self.assertEqual(card_page.status_badge.text(), "Отменена")
        self.assertEqual(card_page.history_model.rowCount(), 1)
        self.assertEqual(card_page.payments_model.rowCount(), 2)

        # После возврата дальнейшие действия по записи недоступны.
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

        payments = self.records.payments(record_id)
        self.assertEqual([payment.kind for payment in payments], ["payment", "refund"])
        self.assertEqual([payment.amount_kopecks for payment in payments], [50_000, 50_000])
        history = self.records.history(record_id)
        self.assertEqual(len(history), 1)
        self.assertEqual((history[0].from_status, history[0].to_status), ("Запланирована", "Отменена"))

        self.window.records_page.show_list()
        self.process()
        list_page = self.window.records_page.list_page
        for query in ("щукин", "999123", "ЩУКИН", "  999123  "):
            with self.subTest(query=query):
                list_page.search_edit.setText(query)
                self.process()
                ids = {
                    list_page.model.record_at(row).record_id
                    for row in range(list_page.model.rowCount())
                }
                self.assertEqual(ids, {1, 41})

        list_page.search_edit.setText("")
        list_page.status_combo.setCurrentIndex(
            list_page.status_combo.findText("Завершена")
        )
        self.process()
        self.assertEqual(list_page.model.rowCount(), 26)
        for row in range(list_page.model.rowCount()):
            self.assertEqual(list_page.model.record_at(row).status, "Завершена")

        header = list_page.table.horizontalHeader()
        header.sectionClicked.emit(5)
        self.process()
        self.assertEqual(header.sortIndicatorSection(), 5)
        self.assertEqual(header.sortIndicatorOrder(), Qt.SortOrder.AscendingOrder)
        prices = [
            list_page.model.record_at(row).price_kopecks
            for row in range(list_page.model.rowCount())
        ]
        self.assertEqual(prices, sorted(prices))

        header.sectionClicked.emit(5)
        self.process()
        self.assertEqual(header.sortIndicatorOrder(), Qt.SortOrder.DescendingOrder)
        prices = [
            list_page.model.record_at(row).price_kopecks
            for row in range(list_page.model.rowCount())
        ]
        self.assertEqual(prices, sorted(prices, reverse=True))
        self.assertEqual(prices[0], 2_500_000)

        list_page.reset_filters()
        list_page.search_edit.setText("нет-такой-записи")
        self.process()
        self.assertEqual(list_page.empty.title_label.text(), "Записей не найдено")
        self.assertEqual(
            list_page.empty.message_label.text(),
            "По заданным условиям записей нет. Сбросьте фильтры или измените запрос.",
        )
        list_page.empty.action_button.click()
        self.process()
        self.assertEqual(list_page.search_edit.text(), "")
        self.assertEqual(list_page.model.rowCount(), self.count("record"))

        period = list_page.period_filter
        period.enabled_box.setChecked(True)
        period.from_edit.setDate(QDate(2027, 1, 1))
        period.to_edit.setDate(QDate(2026, 1, 1))
        self.process()
        self.assertEqual(
            list_page.notice.text(),
            "Дата начала периода позже даты окончания.",
        )
        self.assertTrue(list_page.notice.isVisible())
        list_page.reset_filters()
        self.process()

        # «Перезапуск»: новые сервисы на том же файле БД.
        new_catalog = CatalogService(self.db_path, self.clock)
        new_records = RecordService(self.db_path, self.clock)
        restored = new_records.get_card(record_id)
        self.assertEqual(restored.status, "Отменена")
        self.assertEqual(restored.net_paid_kopecks, 0)
        self.assertEqual(restored.refund_kopecks, 50_000)
        self.assertEqual(len(new_catalog.list_clients()), 25)
        self.assertEqual(len(new_records.list_records(search="Щукин").rows), 2)
        self.assertEqual(
            self.scalar("SELECT COUNT(*) FROM record WHERE client_id = ?", (1,)),
            2,
        )
        self.assertEqual(
            [payment.kind for payment in new_records.payments(record_id)],
            ["payment", "refund"],
        )
        self.assertEqual(len(new_records.history(record_id)), 1)


if __name__ == "__main__":
    unittest.main()
