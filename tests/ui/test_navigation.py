"""AC-15: главное окно, семь пунктов навигации и каркас разделов."""

from __future__ import annotations

import sys
import unittest
from unittest import mock

from PyQt6.QtWidgets import QApplication, QPushButton, QTableView, QWidget

from arm_salon.ui import app as app_module
from arm_salon.ui.main_window import MainWindow
from tests.ui.support import SeededUiCase


class Ac15NavigationTest(SeededUiCase):
    def test_ac15_seven_navigation_items_with_reports_enabled(self) -> None:
        expected = [
            ("navRecords", "Записи", True),
            ("navClients", "Клиенты", True),
            ("navMasters", "Мастера", True),
            ("navServices", "Услуги", True),
            ("navMaterials", "Материалы", True),
            ("navSketches", "Эскизы", True),
            ("navReports", "Отчёты", True),
        ]
        actual = [
            (button.objectName(), button.text(), button.isEnabled())
            for button in self.window.navigation.buttons
        ]
        self.assertEqual(actual, expected)

        reports = self.window.findChild(QPushButton, "navReports")
        self.assertIsNotNone(reports)
        self.assertTrue(reports.isEnabled())
        self.assertEqual(reports.toolTip(), "")

        self.window.select_page(0)
        self.process()
        reports.click()
        self.process()
        self.assertEqual(self.window.stack.currentIndex(), 6)
        self.assertEqual(self.window.stack.currentWidget().objectName(), "reportsPage")
        self.assertTrue(reports.isChecked())

        self.window.select_page(0)
        self.process()
        self.window.select_page(6)
        self.process()
        self.assertEqual(self.window.stack.currentIndex(), 6)
        self.assertIs(self.window.stack.currentWidget(), self.window.reports_page)

    def test_ac15_six_working_navigation_buttons_open_their_pages(self) -> None:
        expected = [
            ("navRecords", "recordsPage"),
            ("navClients", "clientsPage"),
            ("navMasters", "mastersPage"),
            ("navServices", "servicesPage"),
            ("navMaterials", "materialsPage"),
            ("navSketches", "sketchesPage"),
        ]
        for index, (button_name, page_name) in enumerate(expected):
            with self.subTest(nav=button_name):
                button = self.window.findChild(QPushButton, button_name)
                self.assertIsNotNone(button)
                self.assertTrue(button.isEnabled())
                button.click()
                self.process()
                self.assertEqual(self.window.stack.currentIndex(), index)
                self.assertEqual(self.window.stack.currentWidget().objectName(), page_name)
                self.assertTrue(button.isChecked())

    def test_ac15_select_page_opens_all_six_sections(self) -> None:
        expected = [
            "recordsPage",
            "clientsPage",
            "mastersPage",
            "servicesPage",
            "materialsPage",
            "sketchesPage",
        ]
        for index, page_name in enumerate(expected):
            with self.subTest(index=index):
                self.window.select_page(index)
                self.process()
                widget = self.window.stack.currentWidget()
                self.assertEqual(widget.objectName(), page_name)
                self.assertEqual(self.window.stack.currentIndex(), index)

    def test_ac15_records_page_contains_list_and_card_and_catalog_tables(self) -> None:
        records_page = self.window.findChild(QWidget, "recordsPage")
        self.assertIsNotNone(records_page)
        self.assertIsNotNone(records_page.findChild(QWidget, "recordsListPage"))
        self.assertIsNotNone(records_page.findChild(QWidget, "recordCardPage"))
        self.assertEqual(records_page.count(), 2)

        for page_name in (
            "clientsPage",
            "mastersPage",
            "servicesPage",
            "materialsPage",
            "sketchesPage",
        ):
            with self.subTest(page=page_name):
                page = self.window.findChild(QWidget, page_name)
                self.assertIsNotNone(page)
                self.assertGreaterEqual(len(page.findChildren(QTableView)), 1)
                self.assertIsNotNone(page.findChild(QWidget, "emptyState"))

    def test_ac15_record_card_actions_follow_statuses(self) -> None:
        expected = {
            # Плановая запись без подтверждения: подтверждение, правка,
            # отмена, платёж и удаление.
            43: {
                "cardConfirmAction",
                "cardEditAction",
                "cardCancelAction",
                "cardPaymentAction",
                "cardDeleteAction",
            },
            # Подтверждённая: начало работы, неявка, правка, отмена, платёж.
            50: {
                "cardEditAction",
                "cardStartAction",
                "cardCancelAction",
                "cardNoShowAction",
                "cardPaymentAction",
            },
            # В работе: завершение и платёж.
            55: {"cardCompleteAction", "cardPaymentAction"},
            # Завершённая с долгом: только платёж.
            14: {"cardPaymentAction"},
            # Завершённая и полностью оплаченная: действий нет.
            1: set(),
            # Отменённая с закрытым возвратом: действий нет.
            27: set(),
            # Неявка: действий нет.
            35: set(),
        }
        card_page = self.window.records_page.card_page
        buttons = (
            card_page.confirm_button,
            card_page.edit_button,
            card_page.start_button,
            card_page.complete_button,
            card_page.cancel_button,
            card_page.no_show_button,
            card_page.payment_button,
            card_page.refund_button,
            card_page.delete_button,
        )
        for record_id, visible_names in expected.items():
            with self.subTest(record_id=record_id):
                self.window.records_page.open_record(record_id)
                self.process()
                actual = {button.objectName() for button in buttons if button.isVisible()}
                self.assertEqual(actual, visible_names)

    def test_ac15_application_opens_main_window_without_login(self) -> None:
        created: list[MainWindow] = []

        class SpyWindow(MainWindow):
            def __init__(self, *args, **kwargs) -> None:
                super().__init__(*args, **kwargs)
                created.append(self)

        old_hook = sys.excepthook
        self.addCleanup(setattr, sys, "excepthook", old_hook)
        with mock.patch.object(app_module, "MainWindow", SpyWindow), mock.patch.object(
            QApplication, "exec", return_value=0
        ):
            code = app_module.run(argv=[], db_path=self.db_path)

        self.assertEqual(code, 0)
        self.assertEqual(len(created), 1)
        window = created[0]
        self.assertTrue(window.isVisible())
        self.assertEqual(window.objectName(), "mainWindow")
        names = [widget.objectName().lower() for widget in window.findChildren(QWidget)]
        self.assertFalse(
            any("login" in name or "password" in name or "auth" in name for name in names)
        )


if __name__ == "__main__":
    unittest.main()
