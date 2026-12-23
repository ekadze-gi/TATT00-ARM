"""AC-21: качество интерфейса, форматы, клавиатура и подтверждения."""

from __future__ import annotations

import re
import unittest
from unittest import mock

from PyQt6.QtCore import Qt
from PyQt6.QtTest import QTest
from PyQt6.QtWidgets import QLabel, QPushButton, QWidget

from arm_salon.ui.dialogs.cancel import CancelDialog
from arm_salon.ui.dialogs.client import ClientDialog
from arm_salon.ui.dialogs.completion import CompletionDialog
from arm_salon.ui.dialogs.material import MaterialDialog
from arm_salon.ui.dialogs.master import MasterDialog
from arm_salon.ui.dialogs.payment import PaymentDialog
from arm_salon.ui.dialogs.record_form import RecordFormDialog
from arm_salon.ui.dialogs.service import ServiceDialog
from arm_salon.ui.dialogs.sketch import SketchDialog
from arm_salon.ui.dialogs.start import StartDialog
from arm_salon.ui.pages import record_card_page
from tests.ui.support import (
    SeededUiCase,
    assert_buttons_have_handlers,
    assert_no_forbidden_text,
    assert_widget_inside_window,
)

MONEY_RE = re.compile(r"^-?\d{1,3}(?: \d{3})*,\d{2} ₽$")
DATETIME_RE = re.compile(r"^\d{2}\.\d{2}\.\d{4} \d{2}:\d{2}$")
PHONE_RE = re.compile(r"^\+7 \(\d{3}\) \d{3}-\d{2}-\d{2}$")
DURATION_RE = re.compile(r"^\d+ мин$")
QUANTITY_RE = re.compile(r"^-?\d+(?:,\d+)? (?:мл|шт|м)$")

STATUSES = {
    "Запланирована",
    "Подтверждена",
    "В работе",
    "Завершена",
    "Отменена",
    "Неявка",
}


class Ac21InterfaceQualityTest(SeededUiCase):
    def _make_dialogs(self) -> list:
        dialogs = [
            ClientDialog(self.catalog),
            MasterDialog(self.catalog),
            ServiceDialog(self.catalog),
            MaterialDialog(self.catalog),
            SketchDialog(self.catalog),
            RecordFormDialog(self.catalog, self.records),
            PaymentDialog(self.records, self.records.get_card(43)),
            StartDialog(self.records, self.records.get_card(50)),
            CompletionDialog(self.catalog, self.records, self.records.get_card(55)),
            CancelDialog(self.records, self.records.get_card(41)),
        ]
        self.addCleanup(self._dispose_dialogs, dialogs)
        return dialogs

    def _dispose_dialogs(self, dialogs: list) -> None:
        for dialog in dialogs:
            if dialog.isVisible():
                dialog.reject()
            dialog.close()
            dialog.deleteLater()
        self.process()

    def test_ac21_no_forbidden_placeholder_or_debug_texts(self) -> None:
        for root in [self.window, *self._make_dialogs()]:
            assert_no_forbidden_text(self, root)

    def test_ac21_required_field_labels_have_asterisk(self) -> None:
        expected = {
            "clientDialog": {"Фамилия *", "Имя *", "Телефон *"},
            "masterDialog": {"Фамилия *", "Имя *"},
            "serviceDialog": {"Название *", "Цена, ₽ *", "Длительность *"},
            "materialDialog": {"Название *", "Единица измерения *"},
            "sketchDialog": {"Клиент *", "Название *"},
            "recordFormDialog": {
                "Клиент *",
                "Услуга *",
                "Мастер *",
                "Плановое начало *",
            },
            "paymentDialog": {"Сумма, ₽ *", "Дата операции *"},
            "startDialog": {"Фактическое начало *"},
            "completionDialog": {"Фактическое окончание *"},
            "cancelDialog": set(),
        }
        for dialog in self._make_dialogs():
            with self.subTest(dialog=dialog.objectName()):
                labels = {
                    label.text()
                    for label in dialog.findChildren(QLabel)
                    if label.objectName() == "FieldLabel"
                }
                self.assertTrue(
                    expected[dialog.objectName()].issubset(labels),
                    f"Нет обязательных ярлыков в {dialog.objectName()}: "
                    f"{expected[dialog.objectName()] - labels}",
                )
                for text in labels:
                    if "*" in text:
                        self.assertTrue(
                            text.endswith(" *"),
                            f"Ярлык {text!r} должен оканчиваться на ' *'",
                        )

    def test_ac21_no_idle_enabled_buttons_on_seven_pages(self) -> None:
        for index in range(7):
            with self.subTest(page=index):
                self.window.select_page(index)
                self.process()
                assert_buttons_have_handlers(self, self.window)

        for dialog in self._make_dialogs():
            with self.subTest(dialog=dialog.objectName()):
                dialog.show()
                dialog.activateWindow()
                self.process()
                assert_buttons_have_handlers(self, dialog)

    def test_ac21_main_window_is_1280x720_without_clipping(self) -> None:
        self.assertEqual(self.window.width(), 1280)
        self.assertEqual(self.window.height(), 720)
        self.window.resize(1280, 720)
        self.process()

        assert_widget_inside_window(self, self.window, self.window.navigation, label="Навигация")
        assert_widget_inside_window(self, self.window, self.window.stack, label="Стек страниц")

        for index in range(7):
            with self.subTest(page=index):
                self.window.select_page(index)
                self.process()
                page = self.window.stack.currentWidget()
                self.assertTrue(page.isVisibleTo(self.window))
                title = page.findChild(QLabel, "PageTitle")
                self.assertIsNotNone(title)
                assert_widget_inside_window(self, self.window, title, label="Заголовок страницы")

                primary = next(
                    (
                        button
                        for button in page.findChildren(QPushButton)
                        if button.objectName() == "PrimaryAction"
                        and button.isVisibleTo(self.window)
                    ),
                    None,
                )
                self.assertIsNotNone(primary, "Нет видимой основной кнопки страницы")
                assert_widget_inside_window(
                    self, self.window, primary, label="Основная кнопка страницы"
                )

    def test_ac21_unified_display_formats_and_text_statuses(self) -> None:
        records_page = self.window.records_page.list_page
        self.window.select_page(0)
        self.process()
        for row in range(records_page.model.rowCount()):
            with self.subTest(record_row=row):
                self.assertRegex(records_page.model.index(row, 0).data(), DATETIME_RE)
                self.assertIn(records_page.model.index(row, 4).data(), STATUSES)
                for column in (5, 6, 7):
                    self.assertRegex(records_page.model.index(row, column).data(), MONEY_RE)

        clients_page = self.window.clients_page
        self.window.select_page(1)
        self.process()
        for row in range(clients_page.model.rowCount()):
            self.assertRegex(clients_page.model.index(row, 1).data(), PHONE_RE)
            self.assertRegex(clients_page.model.index(row, 3).data(), MONEY_RE)

        masters_page = self.window.masters_page
        self.window.select_page(2)
        self.process()
        for row in range(masters_page.model.rowCount()):
            phone = masters_page.model.index(row, 1).data()
            if phone != "—":
                self.assertRegex(phone, PHONE_RE)
            self.assertIn(masters_page.model.index(row, 4).data(), {"Работает", "Неактивен"})

        services_page = self.window.services_page
        self.window.select_page(3)
        self.process()
        for row in range(services_page.model.rowCount()):
            self.assertRegex(services_page.model.index(row, 1).data(), MONEY_RE)
            self.assertRegex(services_page.model.index(row, 2).data(), DURATION_RE)
            self.assertIn(services_page.model.index(row, 3).data(), {"Активна", "Неактивна"})

        materials_page = self.window.materials_page
        self.window.select_page(4)
        self.process()
        for row in range(materials_page.model.rowCount()):
            self.assertRegex(materials_page.model.index(row, 2).data(), QUANTITY_RE)
            self.assertRegex(materials_page.model.index(row, 3).data(), MONEY_RE)

        card_page = self.window.records_page.card_page
        self.window.select_page(0)
        self.window.records_page.open_record(41)
        self.process()
        self.assertRegex(card_page.client_phone.text(), PHONE_RE)
        self.assertRegex(card_page.service_price.text(), MONEY_RE)
        self.assertRegex(card_page.planned_start.text(), DATETIME_RE)
        self.assertRegex(card_page.paid_value.text(), MONEY_RE)
        self.assertIn(card_page.status_badge.text(), STATUSES)

    def test_ac21_keyboard_tab_enter_and_escape(self) -> None:
        tab_dialog = self.show_dialog(ClientDialog(self.catalog))
        tab_dialog.last_name_edit.setFocus()
        self.process()
        self.assertIs(self.app.focusWidget(), tab_dialog.last_name_edit)
        QTest.keyClick(tab_dialog.last_name_edit, Qt.Key.Key_Tab)
        self.process()
        self.assertIs(self.app.focusWidget(), tab_dialog.first_name_edit)

        before = self.count("client")
        enter_dialog = self.show_dialog(ClientDialog(self.catalog))
        enter_dialog.last_name_edit.setText("Клавиатурный")
        enter_dialog.first_name_edit.setText("Enter")
        enter_dialog.phone_edit.setText("+7 999 888-77-51")
        enter_dialog.first_name_edit.setFocus()
        self.process()
        QTest.keyClick(enter_dialog.first_name_edit, Qt.Key.Key_Return)
        self.process()
        self.assertEqual(enter_dialog.result(), 1)
        self.assertEqual(self.count("client"), before + 1)

        escape_dialog = self.show_dialog(ClientDialog(self.catalog))
        escape_dialog.last_name_edit.setText("Клавиатурный")
        escape_dialog.first_name_edit.setText("Escape")
        escape_dialog.phone_edit.setText("+7 999 888-77-50")
        QTest.keyClick(escape_dialog, Qt.Key.Key_Escape)
        self.process()
        self.assertEqual(escape_dialog.result(), 0)
        self.assertEqual(self.count("client"), before + 1)

    def test_ac21_f5_refreshes_current_page(self) -> None:
        clients_page = self.window.clients_page
        self.window.select_page(1)
        self.window.activateWindow()
        self.process()
        before = clients_page.model.rowCount()

        created = self.create_client(last_name="Обновление", first_name="Клиент")
        self.assertGreater(created.id, 0)
        QTest.keyClick(self.window, Qt.Key.Key_F5)
        self.process()

        self.assertEqual(clients_page.model.rowCount(), before + 1)
        names = [
            clients_page.model.index(row, 0).data()
            for row in range(clients_page.model.rowCount())
        ]
        self.assertIn("Обновление Клиент", names)

    def test_ac21_delete_and_cancel_confirmations_are_shown(self) -> None:
        card_page = self.window.records_page.card_page
        self.window.select_page(0)
        self.window.records_page.open_record(43)
        self.process()

        with mock.patch.object(record_card_page, "ask_confirmation", return_value=False) as ask:
            card_page.delete_button.click()
            self.process()
        ask.assert_called_once()
        args, kwargs = ask.call_args
        self.assertEqual(args[1], "Удаление записи")
        self.assertEqual(args[2], "Удалить запись №43? Действие нельзя отменить.")
        self.assertEqual(kwargs["confirm_text"], "Удалить")
        self.assertEqual(self.records.get_card(43).record_id, 43)

        self.window.records_page.open_record(41)
        self.process()
        seen: list[CancelDialog] = []

        class SpyCancelDialog(CancelDialog):
            def exec(self) -> int:  # noqa: A003 - Qt API
                seen.append(self)
                return 0

        with mock.patch.object(record_card_page, "CancelDialog", SpyCancelDialog):
            card_page.cancel_button.click()
            self.process()

        self.assertEqual(len(seen), 1)
        dialog = seen[0]
        self.assertFalse(dialog.refund_box.isHidden())
        self.assertEqual(dialog.refund_box.text(), "Подтверждаю возврат 1 500,00 ₽")
        self.assertEqual(self.records.get_card(41).status, "Запланирована")


if __name__ == "__main__":
    unittest.main()
