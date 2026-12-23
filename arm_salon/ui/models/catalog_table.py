"""Универсальная таблица каталожных разделов."""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any, Callable, Sequence

from PyQt6.QtCore import QAbstractTableModel, QModelIndex, Qt
from PyQt6.QtGui import QBrush, QColor

from arm_salon.ui.theme import PALETTE


@dataclass(frozen=True)
class ColumnSpec:
    title: str
    value: Callable[[Any], str]
    alignment: Qt.AlignmentFlag = Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter
    danger: Callable[[Any], bool] | None = None


class CatalogTableModel(QAbstractTableModel):
    def __init__(self, columns: Sequence[ColumnSpec], parent=None) -> None:
        super().__init__(parent)
        self._columns = tuple(columns)
        self._rows: tuple[Any, ...] = ()

    def set_rows(self, rows: Sequence[Any]) -> None:
        self.beginResetModel()
        self._rows = tuple(rows)
        self.endResetModel()

    def row_at(self, row: int) -> Any | None:
        if 0 <= row < len(self._rows):
            return self._rows[row]
        return None

    def rowCount(self, parent: QModelIndex = QModelIndex()) -> int:  # noqa: N802 - Qt API
        if parent.isValid():
            return 0
        return len(self._rows)

    def columnCount(self, parent: QModelIndex = QModelIndex()) -> int:  # noqa: N802 - Qt API
        if parent.isValid():
            return 0
        return len(self._columns)

    def headerData(self, section: int, orientation: Qt.Orientation, role: int = 0):  # noqa: N802 - Qt API
        if role != Qt.ItemDataRole.DisplayRole:
            return None
        if orientation == Qt.Orientation.Horizontal and 0 <= section < len(self._columns):
            return self._columns[section].title
        return None

    def data(self, index: QModelIndex, role: int = 0):  # noqa: N802 - Qt API
        if not index.isValid() or not (0 <= index.row() < len(self._rows)):
            return None
        row = self._rows[index.row()]
        column = index.column()
        spec = self._columns[column]

        if role == Qt.ItemDataRole.UserRole:
            return row
        if role == Qt.ItemDataRole.DisplayRole:
            return spec.value(row)
        if role == Qt.ItemDataRole.TextAlignmentRole:
            return int(spec.alignment)
        if role == Qt.ItemDataRole.ForegroundRole:
            if spec.danger is not None and spec.danger(row):
                return QBrush(QColor(PALETTE.danger))
            return QBrush(QColor(PALETTE.ink))
        if role == Qt.ItemDataRole.ToolTipRole:
            return spec.value(row)
        return None
