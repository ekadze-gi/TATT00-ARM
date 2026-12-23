"""AC-19: пустые состояния, отсутствие результатов и ошибки БД."""

from __future__ import annotations

import unittest
from unittest import mock

from PyQt6.QtWidgets import QLabel, QWidget

from arm_salon.domain.errors import AppError, ErrorCode
from arm_salon.services.catalog_service import CatalogService
from arm_salon.ui import error_dialogs
from arm_salon.ui.dialogs.client import ClientDialog
from tests.ui.support import EmptyUiCase, SeededUiCase


class Ac19EmptyStatesTest(EmptyUiCase):
    def test_ac19_empty_catalog_pages_show_handoff_empty_states(self) -> None:
        expected = [
            (
                "clientsPage",
                "Клиентов пока нет",
                "Добавьте первого клиента, чтобы начать работу.",
                "Добавить клиента",
            ),
            (
                "mastersPage",
                "Мастеров пока нет",
                "Добавьте первого мастера и укажите его допуски к услугам.",
                "Добавить мастера",
            ),
            (
                "servicesPage",
                "Услуг пока нет",
                "Добавьте первую услугу, чтобы принимать записи.",
                "Добавить услугу",
            ),
            (
                "materialsPage",
                "Материалов пока нет",
                "Добавьте первый материал, чтобы учитывать расход при завершении.",
                "Добавить материал",
            ),
            (
                "sketchesPage",
                "Клиентов пока нет",
                "Сначала добавьте клиента в разделе «Клиенты», затем создайте эскиз.",
                "Перейти к клиентам",
            ),
        ]
        for page_name, title, message, action in expected:
            with self.subTest(page=page_name):
                page = self.window.findChild(QWidget, page_name)
                self.assertIsNotNone(page)
                self.window.select_page(
                    [
                        "recordsPage",
                        "clientsPage",
                        "mastersPage",
                        "servicesPage",
                        "materialsPage",
                        "sketchesPage",
                    ].index(page_name)
                )
                self.process()
                self.assertEqual(page.empty.title_label.text(), title)
                self.assertEqual(page.empty.message_label.text(), message)
                self.assertEqual(page.empty.action_button.text(), action)
                self.assertTrue(page.empty.action_button.isVisible())

        sketches_page = self.window.sketches_page
        self.window.select_page(5)
        self.process()
        self.assertFalse(sketches_page.new_button.isEnabled())

        sketches_page.empty.action_button.click()
        self.process()
        self.assertEqual(self.window.stack.currentIndex(), 1)

    def test_ac19_empty_records_page_offers_creation(self) -> None:
        self.window.select_page(0)
        self.process()
        page = self.window.records_page.list_page
        self.assertEqual(page.stack.currentIndex(), 1)
        self.assertEqual(page.empty.title_label.text(), "Записей пока нет")
        self.assertEqual(
            page.empty.message_label.text(),
            "Создайте первую запись, чтобы начать работу.",
        )
        self.assertEqual(page.empty.action_button.text(), "Создать запись")
        self.assertTrue(page.empty.action_button.isVisible())


class Ac19SeededEmptyStatesTest(SeededUiCase):
    def _assert_nonempty(self, page) -> None:
        self.assertGreater(page.model.rowCount(), 0)

    def test_ac19_no_results_states_offer_reset(self) -> None:
        cases = [
            (
                self.window.clients_page,
                "Клиенты не найдены",
                "По заданному запросу клиентов нет. Сбросьте поиск или измените его.",
                "Сбросить поиск",
            ),
            (
                self.window.masters_page,
                "Мастера не найдены",
                "По заданному запросу мастеров нет. Сбросьте поиск или измените его.",
                "Сбросить поиск",
            ),
            (
                self.window.services_page,
                "Услуги не найдены",
                "По заданному запросу услуг нет. Сбросьте поиск или измените его.",
                "Сбросить поиск",
            ),
            (
                self.window.materials_page,
                "Материалы не найдены",
                "По заданному запросу материалов нет. Сбросьте поиск или измените его.",
                "Сбросить поиск",
            ),
        ]
        for page, title, message, action in cases:
            with self.subTest(page=page.objectName()):
                self.window.select_page(
                    [
                        "recordsPage",
                        "clientsPage",
                        "mastersPage",
                        "servicesPage",
                        "materialsPage",
                        "sketchesPage",
                    ].index(page.objectName())
                )
                self.process()
                page.search_edit.setText("нет-такого-объекта")
                self.process()
                self.assertEqual(page.empty.title_label.text(), title)
                self.assertEqual(page.empty.message_label.text(), message)
                self.assertEqual(page.empty.action_button.text(), action)
                self.assertTrue(page.empty.action_button.isVisible())
                page.empty.action_button.click()
                self.process()
                self.assertEqual(page.search_edit.text(), "")
                self._assert_nonempty(page)

        self.window.select_page(0)
        self.process()
        records_page = self.window.records_page.list_page
        records_page.search_edit.setText("нет-такой-записи")
        self.process()
        self.assertEqual(records_page.empty.title_label.text(), "Записей не найдено")
        self.assertEqual(
            records_page.empty.message_label.text(),
            "По заданным условиям записей нет. Сбросьте фильтры или измените запрос.",
        )
        self.assertEqual(records_page.empty.action_button.text(), "Сбросить фильтры")
        records_page.empty.action_button.click()
        self.process()
        self.assertEqual(records_page.search_edit.text(), "")
        self.assertGreater(records_page.model.rowCount(), 0)

    def test_ac19_sketches_page_distinguishes_no_sketches_for_client(self) -> None:
        page = self.window.sketches_page
        self.window.select_page(5)
        self.process()
        page.client_combo.select_data(2)
        self.process()

        self.assertEqual(page.empty.title_label.text(), "Эскизов пока нет")
        self.assertEqual(
            page.empty.message_label.text(),
            "У выбранного клиента ещё нет эскизов.",
        )
        self.assertEqual(page.empty.action_button.text(), "Добавить эскиз")
        self.assertTrue(page.empty.action_button.isVisible())
        self.assertTrue(page.new_button.isEnabled())

    def test_ac19_database_error_on_list_shows_russian_message(self) -> None:
        class BrokenListCatalog(CatalogService):
            def list_clients(self, **kwargs):  # noqa: ANN003 - тестовый дубль
                raise AppError(ErrorCode.DB_UNAVAILABLE, "raw technical detail")

        page = self.window.clients_page
        self.window.select_page(1)
        self.process()
        page.catalog = BrokenListCatalog(self.db_path, self.clock)
        page.refresh()
        self.process()

        expected = "База данных недоступна. Проверьте файл базы данных и повторите попытку."
        self.assertTrue(page.notice.isVisible())
        self.assertEqual(page.notice.text(), expected)
        self.assertEqual(page.empty.title_label.text(), "Не удалось загрузить клиентов")
        self.assertEqual(page.empty.message_label.text(), expected)
        self.assertEqual(page.empty.action_button.text(), "Повторить")
        self.assertEqual(page.model.rowCount(), 0)

    def test_ac19_database_error_on_save_keeps_form_open(self) -> None:
        class BrokenSaveCatalog(CatalogService):
            def create_client(self, cmd):  # noqa: ANN001 - тестовый дубль
                raise AppError(ErrorCode.DB_UNAVAILABLE, "raw technical detail")

        before = self.count("client")
        dialog = self.show_dialog(ClientDialog(BrokenSaveCatalog(self.db_path, self.clock)))
        dialog.last_name_edit.setText("Ошибочнов")
        dialog.first_name_edit.setText("Сервер")
        dialog.phone_edit.setText("+7 999 888-77-52")

        dialog.primary_button.click()
        self.process()

        self.assertEqual(
            dialog.error_label.text(),
            "База данных недоступна. Проверьте файл базы данных и повторите попытку.",
        )
        self.assertEqual(dialog.result(), 0)
        self.assertTrue(dialog.isVisible())
        self.assertEqual(self.count("client"), before)

    def test_ac19_unexpected_error_is_routed_to_ui_boundary(self) -> None:
        def boom() -> None:
            raise RuntimeError("boom")

        with self.assertLogs("arm_salon.ui", level="ERROR"), mock.patch.object(
            error_dialogs, "show_unexpected"
        ) as show_unexpected:
            result = error_dialogs.run_guarded(None, boom)

        self.assertIsNone(result)
        show_unexpected.assert_called_once()
        self.assertIsInstance(show_unexpected.call_args.args[1], RuntimeError)

    def test_ac19_error_text_has_no_traceback(self) -> None:
        class BrokenListCatalog(CatalogService):
            def list_clients(self, **kwargs):  # noqa: ANN003 - тестовый дубль
                raise AppError(ErrorCode.DB_UNAVAILABLE, "Traceback (most recent call last)")

        page = self.window.clients_page
        self.window.select_page(1)
        self.process()
        page.catalog = BrokenListCatalog(self.db_path, self.clock)
        page.refresh()
        self.process()
        for label in page.findChildren(QLabel):
            if label.isVisible():
                self.assertNotIn("Traceback", label.text())


if __name__ == "__main__":
    unittest.main()
