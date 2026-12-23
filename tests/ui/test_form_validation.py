"""AC-18: валидация форм, отмена/Esc/X и сохранение после исправления."""

from __future__ import annotations

import unittest

from PyQt6.QtCore import Qt
from PyQt6.QtTest import QTest

from arm_salon.ui.dialogs.client import ClientDialog
from arm_salon.ui.dialogs.material import MaterialDialog
from arm_salon.ui.dialogs.record_form import RecordFormDialog
from arm_salon.ui.dialogs.service import ServiceDialog
from tests.ui.support import SeededUiCase


class Ac18FormValidationTest(SeededUiCase):
    def _assert_open_error(self, dialog, message: str, field) -> None:
        self.assertEqual(dialog.error_label.text(), message)
        self.assertTrue(dialog.isVisible(), "Форма должна остаться открытой после ошибки")
        self.assertEqual(dialog.result(), 0)
        self.assertIs(self.app.focusWidget(), field)

    def test_ac18_empty_required_client_fields_show_error_and_focus(self) -> None:
        before = self.count("client")
        dialog = self.show_dialog(ClientDialog(self.catalog))

        dialog.primary_button.click()
        self.process()
        self._assert_open_error(dialog, "Укажите фамилию.", dialog.last_name_edit)

        dialog.last_name_edit.setText("Новый")
        dialog.primary_button.click()
        self.process()
        self._assert_open_error(dialog, "Укажите имя.", dialog.first_name_edit)

        dialog.first_name_edit.setText("Клиент")
        dialog.primary_button.click()
        self.process()
        self._assert_open_error(dialog, "Укажите телефон.", dialog.phone_edit)

        self.assertEqual(self.count("client"), before)

        dialog.phone_edit.setText("+7 999 888-77-66")
        dialog.primary_button.click()
        self.process()
        self.assertEqual(dialog.result(), 1)
        self.assertEqual(self.count("client"), before + 1)

    def test_ac18_invalid_phone_shows_error_and_keeps_form_open(self) -> None:
        before = self.count("client")
        dialog = self.show_dialog(ClientDialog(self.catalog))
        dialog.last_name_edit.setText("Телефонов")
        dialog.first_name_edit.setText("Пётр")
        dialog.phone_edit.setText("123")

        dialog.primary_button.click()
        self.process()

        self._assert_open_error(
            dialog,
            "Телефон должен содержать 10 цифр (или 11 с кодом 7/8).",
            dialog.phone_edit,
        )
        self.assertEqual(self.count("client"), before)

    def test_ac18_duplicate_client_phone_shows_error_and_creates_nothing(self) -> None:
        before = self.count("client")
        dialog = self.show_dialog(ClientDialog(self.catalog))
        dialog.last_name_edit.setText("Дубль")
        dialog.first_name_edit.setText("Клиент")
        dialog.phone_edit.setText("+7 (999) 123-45-67")

        dialog.primary_button.click()
        self.process()

        self._assert_open_error(
            dialog,
            "Клиент с таким телефоном уже существует.",
            dialog.phone_edit,
        )
        self.assertEqual(self.count("client"), before)

    def test_ac18_service_price_and_duration_must_be_positive(self) -> None:
        before = self.count("service")
        dialog = self.show_dialog(ServiceDialog(self.catalog))
        dialog.name_edit.setText("Тестовая услуга валидации")

        dialog.price_edit.setText("0")
        dialog.duration_edit.setValue(60)
        dialog.primary_button.click()
        self.process()
        self._assert_open_error(
            dialog,
            "Цена услуги должна быть больше нуля.",
            dialog.price_edit,
        )
        self.assertEqual(self.count("service"), before)

        dialog.price_edit.setText("100,00")
        dialog.duration_edit.setValue(0)
        dialog.primary_button.click()
        self.process()
        self._assert_open_error(
            dialog,
            "Длительность должна быть больше нуля.",
            dialog.duration_edit,
        )
        self.assertEqual(self.count("service"), before)

        dialog.duration_edit.setValue(60)
        dialog.primary_button.click()
        self.process()
        self.assertEqual(dialog.result(), 1)
        self.assertEqual(self.count("service"), before + 1)

    def test_ac18_past_planned_start_is_rejected(self) -> None:
        before = self.count("record")
        dialog = self.show_dialog(RecordFormDialog(self.catalog, self.records))
        dialog.client_combo.setCurrentIndex(
            dialog.client_combo.findText("Титова Алиса Дмитриевна")
        )
        dialog.service_combo.setCurrentIndex(dialog.service_combo.findText("Коррекция"))
        self.process()
        dialog.master_combo.setCurrentIndex(
            dialog.master_combo.findText("Соколова Мария Игоревна")
        )
        dialog.start_edit.set_iso("2026-12-08T09:00:00")

        dialog.primary_button.click()
        self.process()

        self._assert_open_error(
            dialog,
            "Нельзя планировать запись в прошлом.",
            dialog.start_edit,
        )
        self.assertEqual(self.count("record"), before)

    def test_ac18_duplicate_service_name_is_rejected(self) -> None:
        before = self.count("service")
        dialog = self.show_dialog(ServiceDialog(self.catalog))
        dialog.name_edit.setText("Тату-реализм")
        dialog.price_edit.setText("100,00")
        dialog.duration_edit.setValue(60)

        dialog.primary_button.click()
        self.process()

        self._assert_open_error(
            dialog,
            "Услуга с таким названием уже существует.",
            dialog.name_edit,
        )
        self.assertEqual(self.count("service"), before)

    def test_ac18_duplicate_material_name_is_rejected(self) -> None:
        before = self.count("material")
        dialog = self.show_dialog(MaterialDialog(self.catalog))
        dialog.name_edit.setText("Краска чёрная")
        dialog.unit_edit.setText("мл")

        dialog.primary_button.click()
        self.process()

        self._assert_open_error(
            dialog,
            "Материал с таким названием уже существует.",
            dialog.name_edit,
        )
        self.assertEqual(self.count("material"), before)

    def test_ac18_overlapping_record_is_rejected(self) -> None:
        before = self.count("record")
        dialog = self.show_dialog(RecordFormDialog(self.catalog, self.records))
        dialog.client_combo.setCurrentIndex(
            dialog.client_combo.findText("Титова Алиса Дмитриевна")
        )
        dialog.service_combo.setCurrentIndex(
            dialog.service_combo.findText("Тату-минимализм")
        )
        self.process()
        dialog.master_combo.setCurrentIndex(
            dialog.master_combo.findText("Громов Илья Сергеевич")
        )
        dialog.start_edit.set_iso("2027-02-19T11:30:00")

        dialog.primary_button.click()
        self.process()

        self._assert_open_error(
            dialog,
            "Время пересекается с другой записью мастера.",
            dialog.start_edit,
        )
        self.assertEqual(self.count("record"), before)

    def test_ac18_cancel_button_does_not_save(self) -> None:
        before = self.count("client")
        dialog = self.show_dialog(ClientDialog(self.catalog))
        dialog.last_name_edit.setText("Отменённый")
        dialog.first_name_edit.setText("Клиент")
        dialog.phone_edit.setText("+7 999 888-77-55")

        dialog.cancel_button.click()
        self.process()

        self.assertEqual(dialog.result(), 0)
        self.assertEqual(self.count("client"), before)

    def test_ac18_escape_does_not_save(self) -> None:
        before = self.count("client")
        dialog = self.show_dialog(ClientDialog(self.catalog))
        dialog.last_name_edit.setText("Esc")
        dialog.first_name_edit.setText("Клиент")
        dialog.phone_edit.setText("+7 999 888-77-54")

        QTest.keyClick(dialog, Qt.Key.Key_Escape)
        self.process()

        self.assertEqual(dialog.result(), 0)
        self.assertFalse(dialog.isVisible())
        self.assertEqual(self.count("client"), before)

    def test_ac18_close_button_does_not_save(self) -> None:
        before = self.count("client")
        dialog = self.show_dialog(ClientDialog(self.catalog))
        dialog.last_name_edit.setText("Закрытый")
        dialog.first_name_edit.setText("Клиент")
        dialog.phone_edit.setText("+7 999 888-77-53")

        dialog.close()
        self.process()

        self.assertEqual(dialog.result(), 0)
        self.assertFalse(dialog.isVisible())
        self.assertEqual(self.count("client"), before)


if __name__ == "__main__":
    unittest.main()
