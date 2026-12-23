"""Поля ввода с целочисленной денежной и количественной точностью."""

from __future__ import annotations

from datetime import datetime
from typing import Any, Iterable

from PyQt6.QtCore import QDateTime, Qt
from PyQt6.QtGui import QFocusEvent
from PyQt6.QtWidgets import QComboBox, QCompleter, QDateTimeEdit, QLineEdit

from arm_salon.domain.dates import parse_iso, to_iso
from arm_salon.domain.errors import AppError, ErrorCode, validation_error
from arm_salon.domain.formatting import format_quantity
from arm_salon.domain.money import (
    format_kopecks_plain,
    money_to_kopecks,
    quantity_to_thousandths,
)


class MoneyEdit(QLineEdit):
    """Ввод рублей с хранением целых копеек.

    На экране — ``1 234,56``. При разборе используется ``money_to_kopecks``
    (Decimal, half-up), поэтому float не участвует.
    """

    def __init__(self, parent=None) -> None:
        super().__init__(parent)
        self.setAlignment(Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter)
        self.setAccessibleName("Денежная сумма")
        self.setToolTip("Сумма в рублях, например 1 234,56")

    def set_kopecks(self, kopecks: int) -> None:
        self.setText(format_kopecks_plain(int(kopecks)))

    def kopecks(self) -> int:
        return money_to_kopecks(self.text())

    def focusOutEvent(self, event: QFocusEvent) -> None:  # noqa: N802 - Qt API
        text = self.text().strip()
        if text:
            try:
                self.setText(format_kopecks_plain(self.kopecks()))
            except AppError:
                # Некорректный ввод остаётся видимым до сообщения при сохранении.
                pass
        super().focusOutEvent(event)


class QuantityEdit(QLineEdit):
    """Ввод количества с хранением целых тысячных."""

    def __init__(self, parent=None) -> None:
        super().__init__(parent)
        self.setAlignment(Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter)
        self.setAccessibleName("Количество")
        self.setToolTip("Количество с точностью до 0,001")

    def set_thousandths(self, thousandths: int) -> None:
        self.setText(format_quantity(int(thousandths)))

    def thousandths(self) -> int:
        return quantity_to_thousandths(self.text())

    def focusOutEvent(self, event: QFocusEvent) -> None:  # noqa: N802 - Qt API
        text = self.text().strip()
        if text:
            try:
                self.setText(format_quantity(self.thousandths()))
            except AppError:
                pass
        super().focusOutEvent(event)


class DateTimeEdit(QDateTimeEdit):
    """Дата-время в локальном времени, отображение ``дд.мм.гггг чч:мм``."""

    def __init__(self, parent=None) -> None:
        super().__init__(parent)
        self.setDisplayFormat("dd.MM.yyyy HH:mm")
        self.setCalendarPopup(True)
        self.setTimeSpec(Qt.TimeSpec.LocalTime)
        self.setAccessibleName("Дата и время")
        self.setDateTime(QDateTime.currentDateTime())

    def set_iso(self, value: str) -> None:
        self.setDateTime(QDateTime(parse_iso(value)))

    def set_python_datetime(self, value: datetime) -> None:
        self.setDateTime(QDateTime(value))

    def iso_value(self) -> str:
        return to_iso(self.dateTime().toPyDateTime())

    def current_iso(self) -> str:
        return to_iso(QDateTime.currentDateTime().toPyDateTime())

    def set_now(self) -> None:
        self.setDateTime(QDateTime.currentDateTime())


class SearchableComboBox(QComboBox):
    """Список с поиском по названию и произвольным значением строки."""

    def __init__(self, parent=None) -> None:
        super().__init__(parent)
        self.setEditable(True)
        self.setInsertPolicy(QComboBox.InsertPolicy.NoInsert)
        self.setMaxVisibleItems(14)
        self.setSizeAdjustPolicy(
            QComboBox.SizeAdjustPolicy.AdjustToMinimumContentsLengthWithIcon
        )
        self.setMinimumContentsLength(8)
        self.setMinimumWidth(200)
        line = self.lineEdit()
        if line is not None:
            line.setClearButtonEnabled(False)
        completer = self.completer()
        if completer is not None:
            completer.setCompletionMode(QCompleter.CompletionMode.PopupCompletion)
            completer.setFilterMode(Qt.MatchFlag.MatchContains)
            completer.setCaseSensitivity(Qt.CaseSensitivity.CaseInsensitive)
        self.setCurrentIndex(-1)

    def set_items(
        self,
        items: Iterable[tuple[str, Any]],
        *,
        placeholder: str | None = None,
    ) -> None:
        previous = self.selected_data()
        self.blockSignals(True)
        self.clear()
        if placeholder is not None:
            self.addItem(placeholder, None)
        for text, value in items:
            self.addItem(text, value)
        if previous is not None:
            index = self.findData(previous)
            self.setCurrentIndex(index if index >= 0 else -1)
        elif placeholder is not None:
            self.setCurrentIndex(0)
        else:
            self.setCurrentIndex(-1)
        self.blockSignals(False)

    def selected_data(self) -> Any:
        text = self.currentText().strip()
        if not text:
            return None
        index = self.currentIndex()
        if 0 <= index < self.count() and self.itemText(index).strip() == text:
            return self.itemData(index)
        # Редактируемое поле может содержать точное название, набранное вручную.
        normalized = text.casefold().replace("ё", "е")
        for item_index in range(self.count()):
            item_text = self.itemText(item_index).strip()
            if item_text.casefold().replace("ё", "е") == normalized:
                return self.itemData(item_index)
        return None

    def select_data(self, value: Any) -> None:
        index = self.findData(value)
        self.setCurrentIndex(index if index >= 0 else -1)

    def require_selection(self, field_name: str) -> Any:
        value = self.selected_data()
        if value is None:
            raise validation_error(f"Выберите: {field_name}.")
        return value


def fill_combo(combo: QComboBox, items: Iterable[tuple[str, Any]], placeholder: str) -> None:
    """Заполняет обычный (нередактируемый) список, сохраняя выбранное значение."""

    previous = combo.currentData()
    combo.blockSignals(True)
    combo.clear()
    combo.addItem(placeholder, None)
    for text, value in items:
        combo.addItem(text, value)
    if previous is not None:
        index = combo.findData(previous)
        if index >= 0:
            combo.setCurrentIndex(index)
    combo.blockSignals(False)


def error_text(error: AppError) -> str:
    """Сообщение для локальных проверок формы."""

    if error.code == ErrorCode.VALIDATION and error.message:
        return error.message
    return error.message or "Проверьте введённые данные."
