"""Таблицы отчётов Р-1…Р-3.

Строки моделей хранят сырые значения (копейки, ISO-даты, минуты), а
форматирование выполняется только при отображении и выгрузке. Благодаря
этому экран и CSV используют одни и те же ``domain.formatting``.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Sequence, Union

from PyQt6.QtCore import QAbstractTableModel, QModelIndex, Qt
from PyQt6.QtGui import QBrush, QColor

from arm_salon.domain.formatting import format_datetime, format_money, format_phone
from arm_salon.ui.theme import PALETTE

REPORT_R1 = "r1"
REPORT_R2 = "r2"
REPORT_R3 = "r3"

REPORT_KINDS = (REPORT_R1, REPORT_R2, REPORT_R3)


@dataclass(frozen=True)
class ReportR1Row:
    """Строка оперативного отчёта Р-1 (сырые значения)."""

    number: int
    record_id: int
    planned_start: str
    client_name: str
    client_phone: str
    master_name: str
    service_name: str
    status: str
    planned_minutes: int
    actual_minutes: int | None
    price_kopecks: int
    paid_kopecks: int
    remaining_kopecks: int


@dataclass(frozen=True)
class ReportR2Row:
    """Строка сводного отчёта Р-2 (сырые значения)."""

    group_id: int
    group_name: str
    records_count: int
    revenue_kopecks: int
    average_check_kopecks: int
    materials_cost_kopecks: int
    margin_kopecks: int


@dataclass(frozen=True)
class ReportR3Row:
    """Строка проблемного отчёта Р-3 (сырые значения)."""

    issue_type: str
    record_id: int
    client_name: str
    client_phone: str
    master_name: str
    planned_start: str
    status: str
    price_kopecks: int
    paid_kopecks: int
    debt_kopecks: int
    days: int


ReportRow = Union[ReportR1Row, ReportR2Row, ReportR3Row]

_R1_HEADERS = (
    "№",
    "Дата/время",
    "Клиент",
    "Телефон",
    "Мастер",
    "Услуга",
    "Статус",
    "Длит. план, мин",
    "Длит. факт, мин",
    "Стоимость",
    "Оплачено",
    "Остаток",
)

_R2_HEADERS = (
    "Группа",
    "Количество",
    "Выручка",
    "Средний чек",
    "Себестоимость материалов",
    "Маржа",
)

_R3_HEADERS = (
    "Тип",
    "Клиент",
    "Телефон",
    "Мастер",
    "Плановая дата/время",
    "Статус",
    "Стоимость",
    "Оплачено",
    "Долг",
    "Дней",
)

_HEADERS = {
    REPORT_R1: _R1_HEADERS,
    REPORT_R2: _R2_HEADERS,
    REPORT_R3: _R3_HEADERS,
}

_R1_CENTER = frozenset({0})
_R1_RIGHT = frozenset({7, 8, 9, 10, 11})
_R2_CENTER = frozenset()
_R2_RIGHT = frozenset({1, 2, 3, 4, 5})
_R3_CENTER = frozenset({0, 5, 9})
_R3_RIGHT = frozenset({6, 7, 8})


def report_headers(kind: str) -> tuple[str, ...]:
    """Заголовки колонок отчёта выбранного вида."""

    return _HEADERS[kind]


def format_report_cell(kind: str, row: ReportRow, column: int) -> str:
    """Отображаемое значение ячейки; используется и таблицей, и CSV."""

    if kind == REPORT_R1:
        assert isinstance(row, ReportR1Row)
        if column == 0:
            return str(row.number)
        if column == 1:
            return format_datetime(row.planned_start)
        if column == 2:
            return row.client_name
        if column == 3:
            return format_phone(row.client_phone)
        if column == 4:
            return row.master_name
        if column == 5:
            return row.service_name
        if column == 6:
            return row.status
        if column == 7:
            return f"{row.planned_minutes} мин"
        if column == 8:
            return "—" if row.actual_minutes is None else f"{row.actual_minutes} мин"
        if column == 9:
            return format_money(row.price_kopecks)
        if column == 10:
            return format_money(row.paid_kopecks)
        if column == 11:
            return format_money(row.remaining_kopecks)

    if kind == REPORT_R2:
        assert isinstance(row, ReportR2Row)
        if column == 0:
            return row.group_name
        if column == 1:
            return str(row.records_count)
        if column == 2:
            return format_money(row.revenue_kopecks)
        if column == 3:
            return format_money(row.average_check_kopecks)
        if column == 4:
            return format_money(row.materials_cost_kopecks)
        if column == 5:
            return format_money(row.margin_kopecks)

    if kind == REPORT_R3:
        assert isinstance(row, ReportR3Row)
        if column == 0:
            return row.issue_type
        if column == 1:
            return row.client_name
        if column == 2:
            return format_phone(row.client_phone)
        if column == 3:
            return row.master_name
        if column == 4:
            return format_datetime(row.planned_start)
        if column == 5:
            return row.status
        if column == 6:
            return format_money(row.price_kopecks)
        if column == 7:
            return format_money(row.paid_kopecks)
        if column == 8:
            return format_money(row.debt_kopecks)
        if column == 9:
            return str(row.days)

    return ""


class ReportTableModel(QAbstractTableModel):
    """Модель одной из трёх таблиц отчётов."""

    def __init__(self, parent=None) -> None:
        super().__init__(parent)
        self._kind = REPORT_R1
        self._rows: tuple[ReportRow, ...] = ()

    @property
    def kind(self) -> str:
        return self._kind

    @property
    def rows(self) -> tuple[ReportRow, ...]:
        return self._rows

    def set_report(self, kind: str, rows: Sequence[ReportRow]) -> None:
        if kind not in REPORT_KINDS:
            raise ValueError(f"Неизвестный вид отчёта: {kind!r}.")
        self.beginResetModel()
        self._kind = kind
        self._rows = tuple(rows)
        self.endResetModel()

    def set_rows(self, rows: Sequence[ReportRow]) -> None:
        """Сохраняет текущий вид отчёта и заменяет строки."""

        self.set_report(self._kind, rows)

    def row_at(self, row: int) -> ReportRow | None:
        if 0 <= row < len(self._rows):
            return self._rows[row]
        return None

    def record_at(self, row: int) -> ReportRow | None:
        """Совместимый псевдоним для таблиц-списков."""

        return self.row_at(row)

    def formatted_rows(self) -> tuple[tuple[str, ...], ...]:
        return tuple(
            tuple(
                format_report_cell(self._kind, row, column)
                for column in range(len(_HEADERS[self._kind]))
            )
            for row in self._rows
        )

    def rowCount(self, parent: QModelIndex = QModelIndex()) -> int:  # noqa: N802 - Qt API
        if parent.isValid():
            return 0
        return len(self._rows)

    def columnCount(self, parent: QModelIndex = QModelIndex()) -> int:  # noqa: N802 - Qt API
        if parent.isValid():
            return 0
        return len(_HEADERS[self._kind])

    def headerData(self, section: int, orientation: Qt.Orientation, role: int = 0):  # noqa: N802 - Qt API
        if role != Qt.ItemDataRole.DisplayRole:
            return None
        if orientation == Qt.Orientation.Horizontal:
            headers = _HEADERS[self._kind]
            if 0 <= section < len(headers):
                return headers[section]
        return None

    def data(self, index: QModelIndex, role: int = 0):  # noqa: N802 - Qt API
        if not index.isValid() or not (0 <= index.row() < len(self._rows)):
            return None
        row = self._rows[index.row()]
        column = index.column()

        if role == Qt.ItemDataRole.UserRole:
            return row

        if role == Qt.ItemDataRole.DisplayRole:
            return format_report_cell(self._kind, row, column)

        if role == Qt.ItemDataRole.TextAlignmentRole:
            if column in self._center_columns():
                return int(Qt.AlignmentFlag.AlignCenter)
            if column in self._right_columns():
                return int(Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter)
            return int(Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter)

        if role == Qt.ItemDataRole.ForegroundRole:
            return QBrush(QColor(self._foreground(row, column)))

        if role == Qt.ItemDataRole.ToolTipRole:
            return " · ".join(
                format_report_cell(self._kind, row, item)
                for item in range(len(_HEADERS[self._kind]))
            )
        return None

    def _center_columns(self) -> frozenset[int]:
        if self._kind == REPORT_R1:
            return _R1_CENTER
        if self._kind == REPORT_R2:
            return _R2_CENTER
        return _R3_CENTER

    def _right_columns(self) -> frozenset[int]:
        if self._kind == REPORT_R1:
            return _R1_RIGHT
        if self._kind == REPORT_R2:
            return _R2_RIGHT
        return _R3_RIGHT

    def _foreground(self, row: ReportRow, column: int) -> str:
        if self._kind == REPORT_R2 and isinstance(row, ReportR2Row):
            if column == 5 and row.margin_kopecks < 0:
                return PALETTE.danger
        if self._kind == REPORT_R3 and isinstance(row, ReportR3Row):
            if column == 8 and row.debt_kopecks > 0:
                return PALETTE.danger
        return PALETTE.ink
