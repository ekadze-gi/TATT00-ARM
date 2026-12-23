"""A17 (U-1, U-2): русский fallback списков и стоимость материала по вводу."""

from __future__ import annotations

import unittest
from unittest import mock

from PyQt6.QtWidgets import QLabel, QPushButton

from arm_salon.ui.dialogs.completion import CompletionDialog, MaterialRow
from tests.ui.support import SeededUiCase


class U1ListFailureFallbackTest(SeededUiCase):
    def test_four_catalog_pages_show_russian_fallback_on_list_failure(self) -> None:
        cases = (
            (1, self.window.clients_page, "list_clients", "клиентов"),
            (2, self.window.masters_page, "list_masters", "мастеров"),
            (3, self.window.services_page, "list_services", "услуги"),
            (4, self.window.materials_page, "list_materials", "материалы"),
        )
        for index, page, method_name, entity in cases:
            with self.subTest(page=page.objectName()):
                self.window.select_page(index)
                self.process()
                title = f"Не удалось загрузить {entity}"
                message = f"{title}. Попробуйте ещё раз."

                with mock.patch.object(
                    page.catalog, method_name, side_effect=RuntimeError("boom")
                ), self.assertLogs("arm_salon.ui", level="ERROR"):
                    page.refresh()
                self.process()

                self.assertTrue(page.notice.isVisible())
                self.assertEqual(page.notice.text(), message)
                self.assertEqual(page.empty.title_label.text(), title)
                self.assertEqual(page.empty.message_label.text(), message)
                self.assertEqual(page.empty.action_button.text(), "Повторить")
                self.assertEqual(page.model.rowCount(), 0)

                for label in page.findChildren(QLabel):
                    if not label.isVisible():
                        continue
                    text = label.text()
                    self.assertNotIn("?", text)
                    self.assertNotIn("Traceback", text)
                    self.assertNotIn("boom", text)


class U2MaterialCostByTypedNameTest(SeededUiCase):
    def setUp(self) -> None:
        super().setUp()
        self.dialog = CompletionDialog(
            self.catalog,
            self.records,
            self.records.get_card(55),
        )
        self.dialog.show()
        self.dialog.activateWindow()
        self.process()
        self.addCleanup(self._dispose_dialog)

        add_button = self.dialog.findChild(QPushButton, "addMaterialAction")
        self.assertIsNotNone(add_button)
        add_button.click()
        self.process()

        rows = self.dialog.findChildren(MaterialRow)
        self.assertEqual(len(rows), 1)
        self.row = rows[0]

    def _dispose_dialog(self) -> None:
        if self.dialog.isVisible():
            self.dialog.reject()
        self.dialog.close()
        self.dialog.deleteLater()
        self.process()

    def _type_material(self, text: str) -> None:
        self.row.material_combo.setCurrentIndex(-1)
        self.row.material_combo.setEditText(text)
        self.process()

    def test_exact_name_without_selection_shows_paint_cost(self) -> None:
        self._type_material("Краска чёрная")
        self.assertEqual(self.row.material_combo.currentIndex(), -1)
        self.assertEqual(self.row.cost_label.text(), "8,50 ₽")
        self.assertEqual(
            self.dialog.total_label.text(),
            "Итого по материалам: 8,50 ₽",
        )

    def test_name_with_unit_without_selection_shows_paint_cost(self) -> None:
        self._type_material("Краска чёрная (мл)")
        self.assertEqual(self.row.material_combo.currentIndex(), -1)
        self.assertEqual(self.row.cost_label.text(), "8,50 ₽")
        self.assertEqual(
            self.dialog.total_label.text(),
            "Итого по материалам: 8,50 ₽",
        )

    def test_exact_needle_without_selection_shows_needle_cost(self) -> None:
        self._type_material("Игла")
        self.assertEqual(self.row.material_combo.currentIndex(), -1)
        self.assertEqual(self.row.cost_label.text(), "150,00 ₽")
        self.assertEqual(
            self.dialog.total_label.text(),
            "Итого по материалам: 150,00 ₽",
        )

    def test_partial_name_without_selection_shows_zero_cost(self) -> None:
        self._type_material("Краска")
        self.assertEqual(self.row.material_combo.currentIndex(), -1)
        self.assertEqual(self.row.cost_label.text(), "0,00 ₽")
        self.assertEqual(
            self.dialog.total_label.text(),
            "Итого по материалам: 0,00 ₽",
        )


if __name__ == "__main__":
    unittest.main()
