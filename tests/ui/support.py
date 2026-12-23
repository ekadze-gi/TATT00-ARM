"""Общие помощники UI-тестов среза 2.

QApplication создаётся один раз на процесс тестов. Все окна работают в
offscreen-режиме, БД — временная, часы — ``FixedClock("2026-12-08T10:00:00")``.
"""

from __future__ import annotations

import os

# Платформа Qt задаётся до первого импорта PyQt6. В прод-код это не попадает.
os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

import tempfile
import unittest
from contextlib import contextmanager
from pathlib import Path
from typing import Iterator

from PyQt6.QtCore import QPoint, QRect, Qt
from PyQt6.QtWidgets import (
    QAbstractButton,
    QApplication,
    QComboBox,
    QDialog,
    QGroupBox,
    QLabel,
    QLineEdit,
    QListWidget,
    QMainWindow,
    QPlainTextEdit,
    QPushButton,
    QTabWidget,
    QTableView,
    QTextEdit,
    QWidget,
)

from tests.support import DatabaseTestCase

from arm_salon.db.connection import create_database
from arm_salon.domain.clock import FixedClock
from arm_salon.services.catalog_service import CatalogService
from arm_salon.services.record_service import RecordService
from arm_salon.ui.main_window import MainWindow

FIXED_NOW = "2026-12-08T10:00:00"

# Запрещённые «нейрослопные» строки из AC-21.
FORBIDDEN_TEXT = (
    "TODO",
    "Lorem ipsum",
    "Button",
    "Button1",
    "label_",
    "textEdit",
    "Not implemented",
    "Ошибка 0x",
)

# Признаки технического текста/стектрейса в интерфейсе.
TRACE_MARKERS = (
    "Traceback (most recent call last)",
    'File "',
    "ErrorCode",
    "AppError(",
)

_APP: QApplication | None = None


def get_app() -> QApplication:
    """Возвращает единственный QApplication на весь процесс тестов."""

    global _APP
    if _APP is None:
        existing = QApplication.instance()
        _APP = existing if existing is not None else QApplication(["tattoo-arm-ui-tests"])
    return _APP


def process_events() -> None:
    get_app().processEvents()


def iter_ui_texts(root: QWidget) -> Iterator[str]:
    """Все человекочитаемые строки виджетов (без служебных имён классов)."""

    if isinstance(root, (QDialog, QMainWindow)):
        yield root.windowTitle()

    for widget in root.findChildren(QWidget):
        if isinstance(widget, QLabel):
            yield widget.text()
        elif isinstance(widget, QAbstractButton):
            yield widget.text()
        elif isinstance(widget, QLineEdit):
            yield widget.text()
            yield widget.placeholderText()
        elif isinstance(widget, QPlainTextEdit):
            yield widget.toPlainText()
        elif isinstance(widget, QTextEdit):
            yield widget.toPlainText()
        elif isinstance(widget, QComboBox):
            yield widget.currentText()
            for index in range(widget.count()):
                yield widget.itemText(index)
        elif isinstance(widget, QGroupBox):
            yield widget.title()
        elif isinstance(widget, QTabWidget):
            for index in range(widget.count()):
                yield widget.tabText(index)
        elif isinstance(widget, QListWidget):
            for index in range(widget.count()):
                yield widget.item(index).text()
        elif isinstance(widget, QTableView):
            model = widget.model()
            if model is None:
                continue
            for column in range(model.columnCount()):
                header = model.headerData(column, Qt.Orientation.Horizontal)
                if header is not None:
                    yield str(header)
            for row in range(model.rowCount()):
                for column in range(model.columnCount()):
                    value = model.index(row, column).data()
                    if value is not None:
                        yield str(value)


def visible_enabled_buttons(root: QWidget) -> list[QPushButton]:
    return [
        button
        for button in root.findChildren(QPushButton)
        if button.isVisibleTo(root) and button.isEnabled()
    ]


def assert_no_forbidden_text(test: unittest.TestCase, root: QWidget) -> None:
    for text in iter_ui_texts(root):
        for forbidden in FORBIDDEN_TEXT:
            test.assertNotIn(
                forbidden,
                text,
                f"Запрещённая строка {forbidden!r} найдена в тексте {text!r}",
            )
        for marker in TRACE_MARKERS:
            test.assertNotIn(
                marker,
                text,
                f"Технический след {marker!r} найден в тексте {text!r}",
            )


def assert_buttons_have_handlers(test: unittest.TestCase, root: QWidget) -> None:
    for button in visible_enabled_buttons(root):
        receivers = button.receivers(button.clicked)
        test.assertGreater(
            receivers,
            0,
            f"Кнопка {button.objectName()!r} ({button.text()!r}) видима, "
            "включена, но не имеет обработчика clicked",
        )


def assert_widget_inside_window(
    test: unittest.TestCase,
    window: QWidget,
    widget: QWidget,
    *,
    label: str,
) -> None:
    test.assertTrue(widget.isVisibleTo(window), f"{label} не видим внутри окна")
    top_left = widget.mapTo(window, QPoint(0, 0))
    bottom_right = widget.mapTo(
        window, QPoint(max(widget.width() - 1, 0), max(widget.height() - 1, 0))
    )
    rect = QRect(top_left, bottom_right)
    test.assertTrue(
        window.rect().contains(rect),
        f"{label} выходит за границы окна: {rect} vs {window.rect()}",
    )


class UiCase(unittest.TestCase):
    """Базовый класс для тестов, которым нужен только QApplication."""

    def setUp(self) -> None:
        super().setUp()
        self.app = get_app()

    def process(self) -> None:
        self.app.processEvents()


class SeededUiCase(DatabaseTestCase):
    """Временная БД с seed_demo + главное окно на FixedClock."""

    def setUp(self) -> None:
        super().setUp()
        self.app = get_app()
        self.window = MainWindow(self.catalog, self.records)
        self.window.show()
        self.app.processEvents()
        self.addCleanup(self._dispose_window)

    def _dispose_window(self) -> None:
        self.window.close()
        self.window.deleteLater()
        self.app.processEvents()

    def process(self) -> None:
        self.app.processEvents()

    def show_dialog(self, dialog: QDialog) -> QDialog:
        dialog.show()
        dialog.activateWindow()
        self.app.processEvents()
        self.addCleanup(self._dispose_dialog, dialog)
        return dialog

    def _dispose_dialog(self, dialog: QDialog) -> None:
        if dialog.isVisible():
            dialog.reject()
        dialog.close()
        dialog.deleteLater()
        self.app.processEvents()

    def select_page(self, index: int) -> QWidget:
        self.window.select_page(index)
        self.app.processEvents()
        return self.window.stack.currentWidget()


class EmptyUiCase(UiCase):
    """Временная схема без демо-данных + главное окно."""

    def setUp(self) -> None:
        super().setUp()
        self._tmp = tempfile.TemporaryDirectory(prefix="tattoo-arm-ui-empty-")
        self.addCleanup(self._tmp.cleanup)
        self.db_path = Path(self._tmp.name) / "salon.db"
        create_database(self.db_path)
        self.clock = FixedClock(FIXED_NOW)
        self.catalog = CatalogService(self.db_path, self.clock)
        self.records = RecordService(self.db_path, self.clock)
        self.window = MainWindow(self.catalog, self.records)
        self.window.show()
        self.app.processEvents()
        self.addCleanup(self._dispose_window)

    def _dispose_window(self) -> None:
        self.window.close()
        self.window.deleteLater()
        self.app.processEvents()

    def process(self) -> None:
        self.app.processEvents()

    def select_page(self, index: int) -> QWidget:
        self.window.select_page(index)
        self.app.processEvents()
        return self.window.stack.currentWidget()


@contextmanager
def auto_dialog(module, name: str, interact) -> Iterator[None]:
    """Подменяет класс диалога в модуле страницы, не открывая реальный modal loop.

    Реальный диалог всё равно создаётся (со всеми objectName и текстами);
    ``interact`` получает его, заполняет и нажимает кнопки. ``exec`` возвращает
    результат диалога, поэтому страница ведёт себя как после модального окна.
    """

    original = getattr(module, name)

    class AutoDialog(original):  # type: ignore[misc, valid-type]
        def exec(self) -> int:  # noqa: A003 - Qt API
            interact(self)
            return int(self.result())

    setattr(module, name, AutoDialog)
    try:
        yield
    finally:
        setattr(module, name, original)


def card_for(page, record_id: int):
    """Открывает карточку записи на странице записей и возвращает виджет карточки."""

    page.open_record(record_id)
    process_events()
    return page.card_page
