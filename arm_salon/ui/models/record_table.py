"""Таблица записей."""

from __future__ import annotations

from PyQt6.QtCore import QAbstractTableModel, QModelIndex, Qt
from PyQt6.QtGui import QBrush, QColor

from arm_salon.domain.enums import RecordStatus
from arm_salon.domain.formatting import format_datetime, format_money
from arm_salon.domain.models import RecordCard
from arm_salon.ui.theme import PALETTE

_HEADERS = (
    "Дата",
    "Клиент",
    "Мастер",
    "Услуга",
    "Статус",
    "Стоимость",
    "Оплачено",
    "Остаток",
)

_STATUS_BACKGROUND = {
    RecordStatus.PLANNED.value: PALETTE.paper_sunken,
    RecordStatus.CONFIRMED.value: PALETTE.info_soft,
    RecordStatus.IN_PROGRESS.value: PALETTE.warning_soft,
    RecordStatus.COMPLETED.value: PALETTE.success_soft,
    RecordStatus.CANCELLED.value: PALETTE.danger_soft,
    RecordStatus.NO_SHOW.value: PALETTE.accent_soft,
}

_STATUS_FOREGROUND = {
    RecordStatus.PLANNED.value: PALETTE.ink_soft,
    RecordStatus.CONFIRMED.value: PALETTE.info,
    RecordStatus.IN_PROGRESS.value: PALETTE.warning,
    RecordStatus.COMPLETED.value: PALETTE.success,
    RecordStatus.CANCELLED.value: PALETTE.danger,
    RecordStatus.NO_SHOW.value: PALETTE.accent_dark,
}


class RecordTableModel(QAbstractTableModel):
    def __init__(self, parent=None) -> None:
        super().__init__(parent)
        self._rows: tuple[RecordCard, ...] = ()

    def set_rows(self, rows: tuple[RecordCard, ...] | list[RecordCard]) -> None:
        self.beginResetModel()
        self._rows = tuple(rows)
        self.endResetModel()

    def record_at(self, row: int) -> RecordCard | None:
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
        return len(_HEADERS)

    def headerData(self, section: int, orientation: Qt.Orientation, role: int = 0):  # noqa: N802 - Qt API
        if role != Qt.ItemDataRole.DisplayRole:
            return None
        if orientation == Qt.Orientation.Horizontal and 0 <= section < len(_HEADERS):
            return _HEADERS[section]
        return None

    def data(self, index: QModelIndex, role: int = 0):  # noqa: N802 - Qt API
        if not index.isValid() or not (0 <= index.row() < len(self._rows)):
            return None
        card = self._rows[index.row()]
        column = index.column()

        if role == Qt.ItemDataRole.UserRole:
            return card.record_id

        if role == Qt.ItemDataRole.DisplayRole:
            return self._display(card, column)

        if role == Qt.ItemDataRole.TextAlignmentRole:
            if column in (4,):
                return int(Qt.AlignmentFlag.AlignCenter)
            if column in (5, 6, 7):
                return int(Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter)
            return int(Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter)

        if role == Qt.ItemDataRole.ForegroundRole:
            if column == 4:
                return QBrush(QColor(_STATUS_FOREGROUND.get(card.status, PALETTE.ink)))
            if column == 7 and (
                card.debt_kopecks > 0
                or (
                    card.status
                    in (
                        RecordStatus.PLANNED.value,
                        RecordStatus.CONFIRMED.value,
                        RecordStatus.IN_PROGRESS.value,
                    )
                    and card.remaining_kopecks > 0
                )
            ):
                return QBrush(QColor(PALETTE.danger))
            return QBrush(QColor(PALETTE.ink))

        if role == Qt.ItemDataRole.BackgroundRole and column == 4:
            return QBrush(QColor(_STATUS_BACKGROUND.get(card.status, PALETTE.paper_sunken)))

        if role == Qt.ItemDataRole.ToolTipRole:
            return (
                f"Запись №{card.record_id}\n"
                f"{card.client_full_name}, {card.client_phone}\n"
                f"{card.service_name}, мастер {card.master_name}\n"
                f"{format_datetime(card.planned_start)} — {format_datetime(card.planned_end)}"
            )
        return None

    @staticmethod
    def _display(card: RecordCard, column: int) -> str:
        if column == 0:
            return format_datetime(card.planned_start)
        if column == 1:
            return card.client_full_name
        if column == 2:
            return card.master_name
        if column == 3:
            return card.service_name
        if column == 4:
            return card.status
        if column == 5:
            return format_money(card.price_kopecks)
        if column == 6:
            return format_money(card.net_paid_kopecks)
        if column == 7:
            return format_money(card.remaining_kopecks)
        return ""
