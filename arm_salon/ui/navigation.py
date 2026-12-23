"""Боковая навигация главного окна."""

from __future__ import annotations

from PyQt6.QtCore import pyqtSignal
from PyQt6.QtWidgets import (
    QButtonGroup,
    QLabel,
    QPushButton,
    QVBoxLayout,
    QWidget,
)

from arm_salon.ui.widgets.common import horizontal_rule

NAV_ITEMS = (
    ("Записи", "navRecords", True),
    ("Клиенты", "navClients", True),
    ("Мастера", "navMasters", True),
    ("Услуги", "navServices", True),
    ("Материалы", "navMaterials", True),
    ("Эскизы", "navSketches", True),
    ("Отчёты", "navReports", False),
)


class NavigationList(QWidget):
    navigate = pyqtSignal(int)

    def __init__(self, parent=None) -> None:
        super().__init__(parent)
        self.setObjectName("navigationList")
        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(4)

        brand = QLabel("АРМ тату-салона")
        brand.setObjectName("Brand")
        brand.setContentsMargins(16, 18, 16, 0)
        hint = QLabel("Рабочее место администратора")
        hint.setObjectName("BrandHint")
        hint.setContentsMargins(16, 0, 16, 10)
        layout.addWidget(brand)
        layout.addWidget(hint)
        layout.addWidget(horizontal_rule())
        layout.addSpacing(8)

        self.group = QButtonGroup(self)
        self.group.setExclusive(True)
        self.buttons: list[QPushButton] = []
        for index, (title, object_name, enabled) in enumerate(NAV_ITEMS):
            button = QPushButton(title)
            button.setObjectName(object_name)
            button.setCheckable(True)
            button.setEnabled(enabled)
            button.setProperty("navItem", True)
            button.setAccessibleName(title)
            if not enabled:
                button.setToolTip("Раздел отключён")
                button.setProperty("disabledText", True)
            button.clicked.connect(lambda _checked=False, i=index: self._on_clicked(i))
            self.group.addButton(button)
            self.buttons.append(button)
            layout.addWidget(button)
        layout.addStretch(1)

    def _on_clicked(self, index: int) -> None:
        if self.buttons[index].isEnabled():
            self.navigate.emit(index)

    def set_current(self, index: int) -> None:
        if 0 <= index < len(self.buttons):
            self.buttons[index].setChecked(True)
