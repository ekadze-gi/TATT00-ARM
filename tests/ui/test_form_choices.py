"""AC-17: выбор связанных объектов по названиям, без ввода идентификаторов."""

from __future__ import annotations

import unittest

from PyQt6.QtWidgets import QComboBox, QLabel, QLineEdit, QPushButton

from arm_salon.ui.dialogs.completion import CompletionDialog
from arm_salon.ui.dialogs.record_form import RecordFormDialog
from arm_salon.ui.dialogs.sketch import SketchDialog
from tests.ui.support import SeededUiCase


class Ac17RelatedChoicesTest(SeededUiCase):
    def test_ac17_record_form_selects_client_service_master_by_name(self) -> None:
        before = self.count("record")
        dialog = self.show_dialog(RecordFormDialog(self.catalog, self.records))

        self.assertTrue(dialog.client_combo.isEditable())
        self.assertTrue(dialog.service_combo.isEditable())
        self.assertTrue(dialog.master_combo.isEditable())

        dialog.client_combo.setCurrentText("Титова Алиса Дмитриевна")
        self.assertEqual(dialog.client_combo.selected_data(), 24)
        dialog.service_combo.setCurrentIndex(dialog.service_combo.findText("Коррекция"))
        self.process()
        self.assertTrue(dialog.master_combo.isEnabled())
        dialog.master_combo.setCurrentText("Соколова Мария Игоревна")
        self.assertEqual(dialog.master_combo.selected_data(), 2)
        dialog.start_edit.set_iso("2026-12-09T12:00:00")

        dialog.primary_button.click()
        self.process()

        self.assertEqual(dialog.result(), 1)
        self.assertIsNotNone(dialog.card)
        card = self.records.get_card(dialog.card.record_id)
        self.assertEqual(card.client_id, 24)
        self.assertEqual(card.service_id, 5)
        self.assertEqual(card.master_id, 2)
        self.assertEqual(card.status, "Запланирована")
        self.assertEqual(card.planned_end, "2026-12-09T13:00:00")
        self.assertEqual(self.count("record"), before + 1)

    def test_ac17_missing_allowed_master_is_reported(self) -> None:
        service = self.create_service(
            name="Услуга без допусков",
            price_kopecks=100_000,
            duration_minutes=30,
        )
        self.assertEqual(self.catalog.list_allowed_masters(service.id), [])
        before = self.count("record")

        dialog = self.show_dialog(RecordFormDialog(self.catalog, self.records))
        dialog.client_combo.setCurrentIndex(
            dialog.client_combo.findText("Титова Алиса Дмитриевна")
        )
        dialog.service_combo.setCurrentIndex(dialog.service_combo.findText("Услуга без допусков"))
        self.process()

        self.assertTrue(dialog.master_hint.isVisible())
        self.assertEqual(
            dialog.master_hint.text(),
            "К выбранной услуге нет допущенных мастеров.",
        )
        self.assertEqual(dialog.master_combo.count(), 1)

        dialog.primary_button.click()
        self.process()

        self.assertEqual(
            dialog.error_label.text(),
            "К выбранной услуге нет допущенных мастеров.",
        )
        self.assertEqual(dialog.result(), 0)
        self.assertTrue(dialog.isVisible())
        self.assertEqual(self.count("record"), before)

    def test_ac17_sketch_dialog_selects_client_by_name(self) -> None:
        before = self.count("sketch")
        dialog = self.show_dialog(SketchDialog(self.catalog))

        dialog.client_combo.setCurrentText("Щукин Пётр Андреевич")
        self.assertEqual(dialog.client_combo.selected_data(), 1)
        dialog.title_edit.setText("Тестовая роза")
        dialog.description_edit.setPlainText("Эскиз для проверки выбора клиента")

        dialog.primary_button.click()
        self.process()

        self.assertEqual(dialog.result(), 1)
        self.assertEqual(self.count("sketch"), before + 1)
        self.assertEqual(
            self.scalar("SELECT client_id FROM sketch WHERE title = ?", ("Тестовая роза",)),
            1,
        )

        sketches_page = self.window.sketches_page
        self.window.select_page(5)
        self.process()
        sketches_page.client_combo.select_data(1)
        self.process()
        titles = [
            sketches_page.model.row_at(row).title
            for row in range(sketches_page.model.rowCount())
        ]
        self.assertIn("Тестовая роза", titles)

    def test_ac17_completion_dialog_selects_material_by_name(self) -> None:
        card = self.records.get_card(55)
        stock_before = self.scalar(
            "SELECT stock_thousandths FROM material WHERE id = ?", (1,)
        )
        dialog = self.show_dialog(CompletionDialog(self.catalog, self.records, card))

        add_button = dialog.findChild(QPushButton, "addMaterialAction")
        self.assertIsNotNone(add_button)
        add_button.click()
        self.process()

        pickers = dialog.findChildren(QComboBox, "materialPicker")
        self.assertEqual(len(pickers), 1)
        picker = pickers[0]
        self.assertIn("Краска чёрная (мл)", [picker.itemText(i) for i in range(picker.count())])
        picker.setCurrentIndex(picker.findText("Краска чёрная (мл)"))
        quantity = dialog.findChild(QLineEdit, "quantityEdit")
        self.assertIsNotNone(quantity)
        quantity.setText("1")
        self.process()

        total = dialog.findChild(QLabel, "TotalsText")
        self.assertIsNotNone(total)
        self.assertEqual(total.text(), "Итого по материалам: 8,50 ₽")

        dialog.actual_end_edit.set_iso("2026-12-08T10:30:00")
        dialog.primary_button.click()
        self.process()

        self.assertEqual(dialog.result(), 1)
        completed = self.records.get_card(55)
        self.assertEqual(completed.status, "Завершена")
        expenses = self.records.materials(55)
        self.assertEqual(len(expenses), 1)
        self.assertEqual(expenses[0].material_id, 1)
        self.assertEqual(expenses[0].quantity_thousandths, 1_000)
        self.assertEqual(expenses[0].total_cost_kopecks, 850)
        self.assertEqual(
            self.scalar("SELECT stock_thousandths FROM material WHERE id = ?", (1,)),
            stock_before - 1_000,
        )

    def test_ac17_forms_do_not_require_numeric_identifiers(self) -> None:
        dialogs = [
            RecordFormDialog(self.catalog, self.records),
            SketchDialog(self.catalog),
        ]
        for dialog in dialogs:
            self.addCleanup(dialog.deleteLater)
            with self.subTest(dialog=dialog.objectName()):
                for label in dialog.findChildren(QLabel):
                    self.assertNotIn("ID", label.text())
                    self.assertNotIn("id", label.text())
                for line_edit in dialog.findChildren(QLineEdit):
                    self.assertNotIn("id", line_edit.objectName().lower())


if __name__ == "__main__":
    unittest.main()
