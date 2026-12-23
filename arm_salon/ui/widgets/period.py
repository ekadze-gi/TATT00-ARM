"""Фильтр периода с необязательным ограничением дат."""

from __future__ import annotations

from datetime import date, datetime, time, timedelta

from PyQt6.QtCore import QDate, pyqtSignal
from PyQt6.QtWidgets import QCheckBox, QDateEdit, QHBoxLayout, QLabel, QWidget

from arm_salon.domain.dates import to_iso


class PeriodFilter(QWidget):
    """Период по датам: границы включаются, следующий день исключается."""

    changed = pyqtSignal()

    def __init__(self, parent=None) -> None:
        super().__init__(parent)
        self.setObjectName("periodFilter")
        layout = QHBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(8)

        today = date.today()
        start = today - timedelta(days=30)
        end = today + timedelta(days=120)
        self.enabled_box = QCheckBox("Период")
        self.enabled_box.setObjectName("recordPeriodEnabled")
        self.from_edit = QDateEdit(QDate(start.year, start.month, start.day))
        self.from_edit.setObjectName("recordDateFrom")
        self.from_edit.setDisplayFormat("dd.MM.yyyy")
        self.from_edit.setCalendarPopup(True)
        self.from_edit.setAccessibleName("Дата начала периода")
        self.to_edit = QDateEdit(QDate(end.year, end.month, end.day))
        self.to_edit.setObjectName("recordDateTo")
        self.to_edit.setDisplayFormat("dd.MM.yyyy")
        self.to_edit.setCalendarPopup(True)
        self.to_edit.setAccessibleName("Дата окончания периода")

        from_label = QLabel("с")
        from_label.setObjectName("FieldLabel")
        to_label = QLabel("по")
        to_label.setObjectName("FieldLabel")

        layout.addWidget(self.enabled_box)
        layout.addWidget(from_label)
        layout.addWidget(self.from_edit)
        layout.addWidget(to_label)
        layout.addWidget(self.to_edit)
        layout.addStretch(1)

        self.from_edit.setEnabled(False)
        self.to_edit.setEnabled(False)
        self.enabled_box.toggled.connect(self._on_toggled)
        self.from_edit.dateChanged.connect(self._on_date_changed)
        self.to_edit.dateChanged.connect(self._on_date_changed)

    def set_reference_date(self, value: date) -> None:
        """Пересчитывает дефолтные границы от даты инжектированных часов."""

        start = value - timedelta(days=30)
        end = value + timedelta(days=120)
        self.from_edit.blockSignals(True)
        self.to_edit.blockSignals(True)
        self.from_edit.setDate(QDate(start.year, start.month, start.day))
        self.to_edit.setDate(QDate(end.year, end.month, end.day))
        self.from_edit.blockSignals(False)
        self.to_edit.blockSignals(False)

    def _on_toggled(self, checked: bool) -> None:
        self.from_edit.setEnabled(checked)
        self.to_edit.setEnabled(checked)
        self.changed.emit()

    def _on_date_changed(self, _value: QDate) -> None:
        if self.enabled_box.isChecked():
            self.changed.emit()

    def reset(self) -> None:
        self.blockSignals(True)
        self.enabled_box.setChecked(False)
        self.from_edit.setEnabled(False)
        self.to_edit.setEnabled(False)
        self.blockSignals(False)

    def validate(self) -> str | None:
        if not self.enabled_box.isChecked():
            return None
        start = self.from_edit.date().toPyDate()
        end = self.to_edit.date().toPyDate()
        if start > end:
            return "Дата начала периода позже даты окончания."
        return None

    def iso_range(self) -> tuple[str | None, str | None]:
        if not self.enabled_box.isChecked():
            return None, None
        start = self.from_edit.date().toPyDate()
        end = self.to_edit.date().toPyDate()
        start_dt = datetime.combine(start, time.min)
        end_dt = datetime.combine(end + timedelta(days=1), time.min)
        return to_iso(start_dt), to_iso(end_dt)
