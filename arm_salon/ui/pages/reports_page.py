"""Экран отчётов Р-1…Р-3 с формированием, пустыми состояниями и CSV."""

from __future__ import annotations

import logging
from datetime import date, datetime, time, timedelta
from typing import Any

from PyQt6.QtCore import QDate, Qt
from PyQt6.QtWidgets import (
    QComboBox,
    QDateEdit,
    QFrame,
    QGridLayout,
    QHeaderView,
    QLabel,
    QPushButton,
    QStackedWidget,
    QTableView,
    QVBoxLayout,
    QWidget,
)

from arm_salon.domain.dates import parse_iso, to_iso
from arm_salon.domain.enums import RecordStatus
from arm_salon.domain.errors import AppError, ErrorCode
from arm_salon.domain.formatting import format_money
from arm_salon.domain.models import RecordCard
from arm_salon.services.catalog_service import CatalogService
from arm_salon.services.export_service import ReportDocument
from arm_salon.services.record_service import RecordService
from arm_salon.services.report_service import ReportService
from arm_salon.ui.dialogs.export_dialog import ExportDialog
from arm_salon.ui.error_dialogs import message_for_error
from arm_salon.ui.models.report_table import (
    REPORT_R1,
    REPORT_R2,
    REPORT_R3,
    ReportR1Row,
    ReportR2Row,
    ReportR3Row,
    ReportTableModel,
    report_headers,
)
from arm_salon.ui.widgets.common import EmptyState, NoticeLabel, PageHeader
from arm_salon.ui.widgets.tables import configure_table

_LOG = logging.getLogger("arm_salon.ui")

PERIOD_ERROR = "Дата начала не может быть позже даты окончания."
R1_EMPTY = "За выбранный период записей нет. Измените период или фильтры."
R2_EMPTY = "За выбранный период завершённых записей нет."
R3_EMPTY = "Проблемных записей за выбранный период нет."

_REPORT_ITEMS = (
    (REPORT_R1, "Р-1. Записи за период"),
    (REPORT_R2, "Р-2. Сводка по мастерам и услугам"),
    (REPORT_R3, "Р-3. Проблемные записи"),
)

_SORT_ITEMS: dict[str, tuple[tuple[str, str], ...]] = {
    REPORT_R1: (
        ("planned_start", "Дата/время"),
        ("price_kopecks", "Сумма"),
        ("client_full_name", "Клиент"),
        ("master_name", "Мастер"),
    ),
    REPORT_R2: (
        ("revenue_kopecks", "Выручка"),
        ("group_name", "Название"),
        ("records_count", "Количество"),
    ),
    REPORT_R3: (
        ("issue_type", "Тип"),
        ("debt_kopecks", "Долг"),
        ("planned_start", "Дата"),
        ("client_name", "Клиент"),
    ),
}

_DEFAULT_DIRECTION: dict[str, dict[str, str]] = {
    REPORT_R1: {
        "planned_start": "asc",
        "price_kopecks": "asc",
        "client_full_name": "asc",
        "master_name": "asc",
    },
    REPORT_R2: {
        "revenue_kopecks": "desc",
        "group_name": "asc",
        "records_count": "asc",
    },
    REPORT_R3: {
        "issue_type": "asc",
        "debt_kopecks": "desc",
        "planned_start": "asc",
        "client_name": "asc",
    },
}

_DIRECTION_ITEMS = (("asc", "По возрастанию"), ("desc", "По убыванию"))

_R1_SORT_COLUMNS = {
    1: "planned_start",
    2: "client_full_name",
    4: "master_name",
    9: "price_kopecks",
}
_R2_SORT_COLUMNS = {0: "group_name", 1: "records_count", 2: "revenue_kopecks"}
_R3_SORT_COLUMNS = {
    0: "issue_type",
    1: "client_name",
    4: "planned_start",
    8: "debt_kopecks",
}

_TYPE_ORDER = {"Долг": 1, "Неявка": 2, "Просрочена": 3}


def records_word(count: int) -> str:
    if count % 10 == 1 and count % 100 != 11:
        return "запись"
    if count % 10 in (2, 3, 4) and count % 100 not in (12, 13, 14):
        return "записи"
    return "записей"


def _actual_minutes(card: RecordCard) -> int | None:
    if not card.actual_start or not card.actual_end:
        return None
    delta = parse_iso(card.actual_end) - parse_iso(card.actual_start)
    return int(delta.total_seconds() // 60)


def _average_check(revenue: int, count: int) -> int:
    return (revenue + count // 2) // count if count else 0


class ReportsPage(QWidget):
    """Раздел «Отчёты»: Р-1, Р-2, Р-3 и выгрузка сформированного результата."""

    def __init__(
        self,
        reports: ReportService,
        records: RecordService,
        catalog: CatalogService | None = None,
        parent=None,
    ) -> None:
        super().__init__(parent)
        self.setObjectName("reportsPage")
        self.reports = reports
        self.records = records
        self.catalog = catalog or CatalogService(reports.db_path, reports.clock)
        self._document: ReportDocument | None = None
        self._suppress = False

        today = self.reports.clock.now().date()
        self._default_from = today.replace(day=1)
        self._default_to = today

        root = QVBoxLayout(self)
        root.setContentsMargins(24, 20, 24, 20)
        root.setSpacing(12)

        header = PageHeader("Отчёты", "Формирование Р-1, Р-2, Р-3 и экспорт в CSV")
        header.setFixedHeight(56)
        self.reset_button = QPushButton("Сбросить")
        self.reset_button.setObjectName("resetReportAction")
        self.generate_button = QPushButton("Сформировать")
        self.generate_button.setObjectName("PrimaryAction")
        self.export_button = QPushButton("Экспорт CSV")
        self.export_button.setObjectName("exportReportAction")
        self.export_button.setEnabled(False)
        header.add_action(self.reset_button)
        header.add_action(self.generate_button)
        header.add_action(self.export_button)
        root.addWidget(header)

        self.notice = NoticeLabel("pageNotice")
        root.addWidget(self.notice)
        self.info_label = QLabel()
        self.info_label.setObjectName("InfoText")
        self.info_label.setWordWrap(True)
        self.info_label.setVisible(False)
        root.addWidget(self.info_label)

        filter_card = QFrame()
        filter_card.setObjectName("FilterCard")
        filter_layout = QGridLayout(filter_card)
        filter_layout.setContentsMargins(14, 10, 14, 10)
        filter_layout.setHorizontalSpacing(10)
        filter_layout.setVerticalSpacing(6)

        type_label = QLabel("Тип отчёта *")
        type_label.setObjectName("FieldLabel")
        self.kind_combo = QComboBox()
        self.kind_combo.setObjectName("reportType")
        self.kind_combo.setAccessibleName("Тип отчёта")
        type_label.setBuddy(self.kind_combo)
        for kind, text in _REPORT_ITEMS:
            self.kind_combo.addItem(text, kind)

        from_label = QLabel("Дата с *")
        from_label.setObjectName("FieldLabel")
        self.from_edit = QDateEdit()
        self.from_edit.setObjectName("reportDateFrom")
        self.from_edit.setDisplayFormat("dd.MM.yyyy")
        self.from_edit.setCalendarPopup(True)
        self.from_edit.setAccessibleName("Начало периода отчёта")
        self.from_edit.setDate(self._qdate(self._default_from))
        from_label.setBuddy(self.from_edit)

        to_label = QLabel("Дата по *")
        to_label.setObjectName("FieldLabel")
        self.to_edit = QDateEdit()
        self.to_edit.setObjectName("reportDateTo")
        self.to_edit.setDisplayFormat("dd.MM.yyyy")
        self.to_edit.setCalendarPopup(True)
        self.to_edit.setAccessibleName("Окончание периода отчёта")
        self.to_edit.setDate(self._qdate(self._default_to))
        to_label.setBuddy(self.to_edit)

        filter_layout.addWidget(type_label, 0, 0)
        filter_layout.addWidget(self.kind_combo, 0, 1)
        filter_layout.addWidget(from_label, 0, 2)
        filter_layout.addWidget(self.from_edit, 0, 3)
        filter_layout.addWidget(to_label, 0, 4)
        filter_layout.addWidget(self.to_edit, 0, 5)
        filter_layout.setColumnStretch(1, 2)
        filter_layout.setColumnStretch(3, 1)
        filter_layout.setColumnStretch(5, 1)

        params = QWidget()
        params_layout = QGridLayout(params)
        params_layout.setContentsMargins(0, 0, 0, 0)
        params_layout.setHorizontalSpacing(8)
        params_layout.setVerticalSpacing(5)

        self.master_label = QLabel("Мастер")
        self.master_label.setObjectName("FieldLabel")
        self.master_combo = QComboBox()
        self.master_combo.setObjectName("reportMasterFilter")
        self.master_combo.setAccessibleName("Фильтр отчёта по мастеру")
        self.master_combo.setMinimumWidth(170)
        self.master_label.setBuddy(self.master_combo)

        self.status_label = QLabel("Статус")
        self.status_label.setObjectName("FieldLabel")
        self.status_combo = QComboBox()
        self.status_combo.setObjectName("reportStatusFilter")
        self.status_combo.setAccessibleName("Фильтр Р-1 по статусу")
        self.status_label.setBuddy(self.status_combo)

        self.grouping_label = QLabel("Группировка")
        self.grouping_label.setObjectName("FieldLabel")
        self.grouping_combo = QComboBox()
        self.grouping_combo.setObjectName("reportGrouping")
        self.grouping_combo.setAccessibleName("Группировка Р-2")
        self.grouping_label.setBuddy(self.grouping_combo)

        self.issue_type_label = QLabel("Тип")
        self.issue_type_label.setObjectName("FieldLabel")
        self.issue_type_combo = QComboBox()
        self.issue_type_combo.setObjectName("reportIssueType")
        self.issue_type_combo.setAccessibleName("Тип проблемной записи Р-3")
        self.issue_type_label.setBuddy(self.issue_type_combo)

        self.sort_label = QLabel("Сортировка")
        self.sort_label.setObjectName("FieldLabel")
        self.sort_combo = QComboBox()
        self.sort_combo.setObjectName("reportSort")
        self.sort_combo.setAccessibleName("Сортировка отчёта")
        self.sort_label.setBuddy(self.sort_combo)

        self.direction_label = QLabel("Направление")
        self.direction_label.setObjectName("FieldLabel")
        self.direction_combo = QComboBox()
        self.direction_combo.setObjectName("reportDirection")
        self.direction_combo.setAccessibleName("Направление сортировки отчёта")
        self.direction_label.setBuddy(self.direction_combo)
        for value, text in _DIRECTION_ITEMS:
            self.direction_combo.addItem(text, value)

        params_layout.addWidget(self.master_label, 0, 0)
        params_layout.addWidget(self.master_combo, 0, 1)
        params_layout.addWidget(self.status_label, 0, 2)
        params_layout.addWidget(self.status_combo, 0, 3)
        params_layout.addWidget(self.grouping_label, 0, 4)
        params_layout.addWidget(self.grouping_combo, 0, 5)
        params_layout.addWidget(self.issue_type_label, 0, 6)
        params_layout.addWidget(self.issue_type_combo, 0, 7)
        params_layout.addWidget(self.sort_label, 1, 0)
        params_layout.addWidget(self.sort_combo, 1, 1, 1, 3)
        params_layout.addWidget(self.direction_label, 1, 4)
        params_layout.addWidget(self.direction_combo, 1, 5, 1, 3)
        filter_layout.addWidget(params, 1, 0, 1, 6)
        root.addWidget(filter_card)

        self.model = ReportTableModel()
        self.table = QTableView()
        self.table.setObjectName("reportsTable")
        self.table.setModel(self.model)
        self.table.setAccessibleName("Таблица сформированного отчёта")
        configure_table(self.table, sortable=True)
        self.table.setStyleSheet(
            "QTableView { font-size: 9pt; } QHeaderView::section { font-size: 9pt; }"
        )
        self.table.verticalHeader().setDefaultSectionSize(28)
        self.table.horizontalHeader().setFixedHeight(32)
        self.table.horizontalHeader().setMinimumSectionSize(36)
        self.table.horizontalHeader().sectionClicked.connect(self._on_header_clicked)

        self.totals_label = QLabel()
        self.totals_label.setObjectName("reportsTotals")
        self.totals_label.setWordWrap(True)
        self.totals_label.setMinimumHeight(24)

        table_page = QWidget()
        table_layout = QVBoxLayout(table_page)
        table_layout.setContentsMargins(0, 0, 0, 0)
        table_layout.setSpacing(6)
        table_layout.addWidget(self.table, 1)
        table_layout.addWidget(self.totals_label)

        self.empty = EmptyState()
        self.stack = QStackedWidget()
        self.stack.setObjectName("reportsContent")
        self.stack.addWidget(table_page)
        self.stack.addWidget(self.empty)
        root.addWidget(self.stack, 1)

        self._fill_status_combo()
        self._fill_grouping_combo()
        self._fill_issue_type_combo()
        self._apply_report_controls(REPORT_R1)
        self._reset_sort_options(REPORT_R1)
        self._configure_columns(REPORT_R1)

        # Псевдонимы для внешних вызовов и тестов: имена полей очевидны.
        self.report_type = self.kind_combo
        self.report_type_combo = self.kind_combo
        self.report_kind = self.kind_combo
        self.report_kind_combo = self.kind_combo
        self.report_from = self.from_edit
        self.from_date = self.from_edit
        self.report_to = self.to_edit
        self.to_date = self.to_edit
        self.report_master = self.master_combo
        self.master_filter = self.master_combo
        self.report_status = self.status_combo
        self.status_filter = self.status_combo
        self.report_grouping = self.grouping_combo
        self.report_issue_type = self.issue_type_combo
        self.report_sort = self.sort_combo
        self.report_direction = self.direction_combo
        self.report_model = self.model
        self.table_model = self.model
        self.report_table = self.table
        self.empty_state = self.empty
        self.form_button = self.generate_button
        self.report_export_button = self.export_button

        self.kind_combo.currentIndexChanged.connect(self._on_kind_changed)
        self.master_combo.currentIndexChanged.connect(self._on_filter_changed)
        self.status_combo.currentIndexChanged.connect(self._on_filter_changed)
        self.grouping_combo.currentIndexChanged.connect(self._on_filter_changed)
        self.issue_type_combo.currentIndexChanged.connect(self._on_filter_changed)
        self.sort_combo.currentIndexChanged.connect(self._on_sort_changed)
        self.direction_combo.currentIndexChanged.connect(self._on_direction_changed)
        self.from_edit.dateChanged.connect(self._on_filter_changed)
        self.to_edit.dateChanged.connect(self._on_filter_changed)
        self.generate_button.clicked.connect(self.refresh)
        self.reset_button.clicked.connect(self.reset)
        self.export_button.clicked.connect(self.open_export)

        self.refresh()

    # --- настройка -------------------------------------------------------
    @staticmethod
    def _qdate(value: date) -> QDate:
        return QDate(value.year, value.month, value.day)

    def _kind(self) -> str:
        return str(self.kind_combo.currentData())

    def _fill_status_combo(self) -> None:
        self.status_combo.blockSignals(True)
        self.status_combo.clear()
        self.status_combo.addItem("Все статусы", None)
        for status in RecordStatus:
            self.status_combo.addItem(status.value, status.value)
        self.status_combo.blockSignals(False)

    def _fill_grouping_combo(self) -> None:
        self.grouping_combo.blockSignals(True)
        self.grouping_combo.clear()
        self.grouping_combo.addItem("По мастерам", "master")
        self.grouping_combo.addItem("По услугам", "service")
        self.grouping_combo.blockSignals(False)

    def _fill_issue_type_combo(self) -> None:
        self.issue_type_combo.blockSignals(True)
        self.issue_type_combo.clear()
        self.issue_type_combo.addItem("Все типы", None)
        for issue_type in ("Долг", "Неявка", "Просрочена"):
            self.issue_type_combo.addItem(issue_type, issue_type)
        self.issue_type_combo.blockSignals(False)

    def _fill_master_combo(self) -> None:
        masters = self.catalog.list_masters()
        previous = self.master_combo.currentData()
        self.master_combo.blockSignals(True)
        self.master_combo.clear()
        self.master_combo.addItem("Все мастера", None)
        for master in masters:
            text = master.full_name + ("" if master.is_active else " — неактивен")
            self.master_combo.addItem(text, master.id)
        if previous is not None:
            index = self.master_combo.findData(previous)
            if index >= 0:
                self.master_combo.setCurrentIndex(index)
        self.master_combo.blockSignals(False)

    def _apply_report_controls(self, kind: str) -> None:
        is_r1 = kind == REPORT_R1
        is_r2 = kind == REPORT_R2
        is_r3 = kind == REPORT_R3
        for widget in (self.status_label, self.status_combo):
            widget.setVisible(is_r1)
        for widget in (self.grouping_label, self.grouping_combo):
            widget.setVisible(is_r2)
        for widget in (self.issue_type_label, self.issue_type_combo):
            widget.setVisible(is_r3)

    def _reset_sort_options(self, kind: str) -> None:
        self._suppress = True
        self.sort_combo.blockSignals(True)
        self.sort_combo.clear()
        for key, text in _SORT_ITEMS[kind]:
            self.sort_combo.addItem(text, key)
        self.sort_combo.setCurrentIndex(0)
        self.sort_combo.blockSignals(False)
        direction = _DEFAULT_DIRECTION[kind][_SORT_ITEMS[kind][0][0]]
        self.direction_combo.blockSignals(True)
        index = self.direction_combo.findData(direction)
        self.direction_combo.setCurrentIndex(index if index >= 0 else 0)
        self.direction_combo.blockSignals(False)
        self._suppress = False

    def _configure_columns(self, kind: str) -> None:
        header = self.table.horizontalHeader()
        if kind == REPORT_R1:
            stretch = {2, 4, 5}
        elif kind == REPORT_R2:
            stretch = {0}
        else:
            stretch = {1, 3}
        for column in range(len(report_headers(kind))):
            mode = (
                QHeaderView.ResizeMode.Stretch
                if column in stretch
                else QHeaderView.ResizeMode.ResizeToContents
            )
            header.setSectionResizeMode(column, mode)

    # --- сигналы ---------------------------------------------------------
    def _on_kind_changed(self, *_args) -> None:
        if self._suppress:
            return
        kind = self._kind()
        self._apply_report_controls(kind)
        self._reset_sort_options(kind)
        self._configure_columns(kind)
        self.refresh()

    def _on_filter_changed(self, *_args) -> None:
        if not self._suppress:
            self.refresh()

    def _on_sort_changed(self, *_args) -> None:
        if self._suppress:
            return
        kind = self._kind()
        key = self.sort_combo.currentData()
        direction = _DEFAULT_DIRECTION[kind].get(str(key), "asc")
        self._suppress = True
        index = self.direction_combo.findData(direction)
        self.direction_combo.setCurrentIndex(index if index >= 0 else 0)
        self._suppress = False
        self.refresh()

    def _on_direction_changed(self, *_args) -> None:
        if not self._suppress:
            self.refresh()

    def _on_header_clicked(self, section: int) -> None:
        kind = self._kind()
        mapping = {
            REPORT_R1: _R1_SORT_COLUMNS,
            REPORT_R2: _R2_SORT_COLUMNS,
            REPORT_R3: _R3_SORT_COLUMNS,
        }[kind]
        key = mapping.get(section)
        if key is None:
            return
        current = str(self.sort_combo.currentData())
        if key == current:
            new_direction = (
                "desc" if self.direction_combo.currentData() == "asc" else "asc"
            )
        else:
            new_direction = _DEFAULT_DIRECTION[kind][key]
        self._suppress = True
        sort_index = self.sort_combo.findData(key)
        self.sort_combo.setCurrentIndex(sort_index if sort_index >= 0 else 0)
        direction_index = self.direction_combo.findData(new_direction)
        self.direction_combo.setCurrentIndex(
            direction_index if direction_index >= 0 else 0
        )
        self._suppress = False
        self.refresh()

    # --- формирование ----------------------------------------------------
    def refresh(self, *_args) -> None:
        """Пересобирает текущий отчёт (кнопка и F5)."""

        self.notice.clear_message()
        self.info_label.clear()
        self.info_label.setVisible(False)
        kind = self._kind()

        period = self._period_iso()
        if period is None:
            self._show_period_error(kind)
            return
        date_from, date_to, from_date, to_date = period

        try:
            self._fill_master_combo()
        except AppError as exc:
            self._load_error(kind, message_for_error(exc))
            return
        except Exception:  # noqa: BLE001 - граница экрана
            _LOG.exception("Не удалось загрузить мастеров для отчёта")
            self._load_error(
                kind, "Не удалось загрузить список мастеров. Попробуйте ещё раз."
            )
            return

        master_id = self.master_combo.currentData()
        master_id = int(master_id) if master_id is not None else None
        filters = self._filters_text(kind)

        try:
            if kind == REPORT_R1:
                rows, totals, text = self._build_r1(
                    date_from, date_to, master_id
                )
                empty_message = R1_EMPTY
                title = "Р-1. Записи за период"
            elif kind == REPORT_R2:
                rows, totals, text = self._build_r2(
                    date_from, date_to, master_id
                )
                empty_message = R2_EMPTY
                grouping = self._grouping_name()
                title = f"Р-2. Сводка {grouping}"
            else:
                rows, totals, text = self._build_r3(
                    date_from, date_to, master_id
                )
                empty_message = R3_EMPTY
                title = "Р-3. Проблемные записи"
        except AppError as exc:
            message = (
                exc.message
                if exc.code == ErrorCode.REPORT_PERIOD_INVALID
                else message_for_error(exc)
            )
            self._load_error(kind, message)
            return
        except Exception:  # noqa: BLE001 - граница экрана
            _LOG.exception("Не удалось сформировать отчёт %s", kind)
            self._load_error(
                kind, "Не удалось сформировать отчёт. Попробуйте ещё раз."
            )
            return

        self.model.set_report(kind, rows)
        self._configure_columns(kind)
        self._sync_sort_indicator()

        if not rows:
            self.totals_label.clear()
            self.empty.set_state("Отчёт пуст", empty_message, "")
            self.stack.setCurrentIndex(1)
            self._document = None
            self.export_button.setEnabled(False)
            return

        period_text = self._period_text(from_date, to_date)
        try:
            formatted_rows = self.model.formatted_rows()
        except Exception:  # noqa: BLE001 - граница отображения отчёта
            _LOG.exception("Не удалось подготовить строки отчёта %s", kind)
            self._load_error(
                kind, "Не удалось подготовить отчёт. Попробуйте ещё раз."
            )
            return
        self.totals_label.setText(text)
        self.stack.setCurrentIndex(0)
        self._document = ReportDocument(
            title=title,
            period=period_text,
            filters=filters,
            columns=report_headers(kind),
            rows=formatted_rows,
            totals=totals,
        )
        self.export_button.setEnabled(True)

    def generate(self, *_args) -> None:
        """Псевдоним кнопки «Сформировать» для внешних вызовов."""

        self.refresh()

    def reset(self) -> None:
        """Сбрасывает параметры текущего отчёта и формирует его заново."""

        self._suppress = True
        self.from_edit.setDate(self._qdate(self._default_from))
        self.to_edit.setDate(self._qdate(self._default_to))
        self.master_combo.setCurrentIndex(0)
        self.status_combo.setCurrentIndex(0)
        self.grouping_combo.setCurrentIndex(0)
        self.issue_type_combo.setCurrentIndex(0)
        self._suppress = False
        self._reset_sort_options(self._kind())
        self.refresh()

    def _period_iso(self) -> tuple[str, str, date, date] | None:
        start = self.from_edit.date().toPyDate()
        end = self.to_edit.date().toPyDate()
        if start > end:
            return None
        start_dt = datetime.combine(start, time.min)
        end_dt = datetime.combine(end + timedelta(days=1), time.min)
        return to_iso(start_dt), to_iso(end_dt), start, end

    def _show_period_error(self, kind: str) -> None:
        self.notice.show_message(PERIOD_ERROR)
        self.model.set_report(kind, ())
        self._configure_columns(kind)
        self.totals_label.clear()
        self.empty.set_state("Проверьте период", PERIOD_ERROR, "")
        self.stack.setCurrentIndex(1)
        self._document = None
        self.export_button.setEnabled(False)

    def _load_error(self, kind: str, message: str) -> None:
        self.notice.show_message(message)
        self.model.set_report(kind, ())
        self._configure_columns(kind)
        self.totals_label.clear()
        self.empty.set_state("Не удалось сформировать отчёт", message, "")
        self.stack.setCurrentIndex(1)
        self._document = None
        self.export_button.setEnabled(False)

    def _filters_text(self, kind: str) -> tuple[str, ...]:
        values: list[str] = [f"Мастер: {self.master_combo.currentText()}"]
        if kind == REPORT_R1:
            values.append(f"Статус: {self.status_combo.currentText()}")
        elif kind == REPORT_R2:
            values.append(f"Группировка: {self._grouping_name()}")
        else:
            values.append(f"Тип: {self.issue_type_combo.currentText()}")
        values.append(
            "Сортировка: "
            f"{self.sort_combo.currentText()}, "
            f"{self.direction_combo.currentText().lower()}"
        )
        return tuple(values)

    def _grouping_name(self) -> str:
        if self.grouping_combo.currentData() == "service":
            return "по услугам"
        return "по мастерам"

    def _period_text(self, start: date, end: date) -> str:
        return f"{start:%d.%m.%Y} — {end:%d.%m.%Y}"

    def _build_r1(
        self, date_from: str, date_to: str, master_id: int | None
    ) -> tuple[list[ReportR1Row], tuple[tuple[str, str], ...], str]:
        status = self.status_combo.currentData()
        sort_key = str(self.sort_combo.currentData() or "planned_start")
        direction = str(self.direction_combo.currentData() or "asc")
        result = self.reports.record_report(
            status=str(status) if status is not None else None,
            master_id=master_id,
            date_from=date_from,
            date_to=date_to,
            sort=sort_key,
            direction=direction,
        )
        rows: list[ReportR1Row] = []
        for number, card in enumerate(result.rows, start=1):
            rows.append(
                ReportR1Row(
                    number=number,
                    record_id=card.record_id,
                    planned_start=card.planned_start,
                    client_name=card.client_full_name,
                    client_phone=card.client_phone,
                    master_name=card.master_name,
                    service_name=card.service_name,
                    status=card.status,
                    planned_minutes=card.duration_minutes,
                    actual_minutes=_actual_minutes(card),
                    price_kopecks=card.price_kopecks,
                    paid_kopecks=card.net_paid_kopecks,
                    remaining_kopecks=card.remaining_kopecks,
                )
            )
        count = len(rows)
        plan = sum(row.planned_minutes for row in rows)
        fact = sum(row.actual_minutes or 0 for row in rows)
        price = sum(row.price_kopecks for row in rows)
        paid = sum(row.paid_kopecks for row in rows)
        remaining = sum(row.remaining_kopecks for row in rows)
        totals = (
            ("Количество", str(count)),
            ("Σ план, мин", str(plan)),
            ("Σ факт, мин", str(fact)),
            ("Σ стоимость", format_money(price)),
            ("Σ оплачено", format_money(paid)),
            ("Σ остаток", format_money(remaining)),
        )
        text = (
            f"Итого: {count} {records_word(count)} · "
            f"Σ план: {plan} мин · Σ факт: {fact} мин · "
            f"Стоимость: {format_money(price)} · "
            f"Оплачено: {format_money(paid)} · "
            f"Остаток: {format_money(remaining)}"
        )
        return rows, totals, text

    def _build_r2(
        self, date_from: str, date_to: str, master_id: int | None
    ) -> tuple[list[ReportR2Row], tuple[tuple[str, str], ...], str]:
        grouping = self.grouping_combo.currentData()
        rows: list[ReportR2Row] = []
        if grouping == "service" and master_id is not None:
            rows = self._service_rows_for_master(date_from, date_to, master_id)
        elif grouping == "service":
            result = self.reports.by_service(date_from=date_from, date_to=date_to)
            rows = [
                ReportR2Row(
                    group_id=row.service_id,
                    group_name=row.service_name,
                    records_count=row.records_count,
                    revenue_kopecks=row.revenue_kopecks,
                    average_check_kopecks=row.average_check_kopecks,
                    materials_cost_kopecks=row.materials_cost_kopecks,
                    margin_kopecks=row.margin_kopecks,
                )
                for row in result.rows
            ]
        else:
            result = self.reports.by_master(date_from=date_from, date_to=date_to)
            rows = [
                ReportR2Row(
                    group_id=row.master_id,
                    group_name=row.master_name,
                    records_count=row.records_count,
                    revenue_kopecks=row.revenue_kopecks,
                    average_check_kopecks=row.average_check_kopecks,
                    materials_cost_kopecks=row.materials_cost_kopecks,
                    margin_kopecks=row.margin_kopecks,
                )
                for row in result.rows
                if master_id is None or row.master_id == master_id
            ]

        rows = self._sort_r2(rows)
        count = sum(row.records_count for row in rows)
        revenue = sum(row.revenue_kopecks for row in rows)
        materials = sum(row.materials_cost_kopecks for row in rows)
        margin = revenue - materials
        average = _average_check(revenue, count)
        totals = (
            ("Количество", str(count)),
            ("Σ выручка", format_money(revenue)),
            ("Средний чек", format_money(average)),
            ("Σ себестоимость", format_money(materials)),
            ("Σ маржа", format_money(margin)),
        )
        text = (
            f"Итого: {count} {records_word(count)} · "
            f"Выручка: {format_money(revenue)} · "
            f"Средний чек: {format_money(average)} · "
            f"Себестоимость: {format_money(materials)} · "
            f"Маржа: {format_money(margin)}"
        )
        return rows, totals, text

    def _service_rows_for_master(
        self, date_from: str, date_to: str, master_id: int
    ) -> list[ReportR2Row]:
        result = self.reports.record_report(
            status=RecordStatus.COMPLETED.value,
            master_id=master_id,
            date_from=date_from,
            date_to=date_to,
            sort="planned_start",
            direction="asc",
        )
        groups: dict[int, dict[str, Any]] = {}
        for card in result.rows:
            group = groups.setdefault(
                card.service_id,
                {
                    "name": card.service_name,
                    "count": 0,
                    "revenue": 0,
                    "materials": 0,
                },
            )
            group["count"] += 1
            group["revenue"] += card.price_kopecks
            group["materials"] += sum(
                expense.total_cost_kopecks
                for expense in self.records.materials(card.record_id)
            )
        rows: list[ReportR2Row] = []
        for service_id, group in groups.items():
            count = int(group["count"])
            revenue = int(group["revenue"])
            materials = int(group["materials"])
            rows.append(
                ReportR2Row(
                    group_id=service_id,
                    group_name=str(group["name"]),
                    records_count=count,
                    revenue_kopecks=revenue,
                    average_check_kopecks=_average_check(revenue, count),
                    materials_cost_kopecks=materials,
                    margin_kopecks=revenue - materials,
                )
            )
        return rows

    def _sort_r2(self, rows: list[ReportR2Row]) -> list[ReportR2Row]:
        key = str(self.sort_combo.currentData() or "revenue_kopecks")
        direction = str(self.direction_combo.currentData() or "desc")
        reverse = direction == "desc"
        if key == "group_name":
            rows.sort(
                key=lambda row: (row.group_name.casefold(), row.group_id),
                reverse=reverse,
            )
        elif key == "records_count":
            rows.sort(
                key=lambda row: (
                    -row.records_count if reverse else row.records_count,
                    row.group_name.casefold(),
                    row.group_id,
                )
            )
        else:
            rows.sort(
                key=lambda row: (
                    -row.revenue_kopecks if reverse else row.revenue_kopecks,
                    row.group_name.casefold(),
                    row.group_id,
                )
            )
        return rows

    def _build_r3(
        self, date_from: str, date_to: str, master_id: int | None
    ) -> tuple[list[ReportR3Row], tuple[tuple[str, str], ...], str]:
        issue_type = self.issue_type_combo.currentData()
        result = self.reports.issues()
        cards = {
            card.record_id: card for card in self.records.list_records().rows
        }
        rows: list[ReportR3Row] = []
        for issue in result.rows:
            if issue_type is not None and issue.issue_type != issue_type:
                continue
            card = cards.get(issue.record_id)
            if card is None:
                continue
            if not (date_from <= card.planned_start < date_to):
                continue
            if master_id is not None and card.master_id != master_id:
                continue
            rows.append(
                ReportR3Row(
                    issue_type=issue.issue_type,
                    record_id=issue.record_id,
                    client_name=card.client_full_name,
                    client_phone=card.client_phone,
                    master_name=card.master_name,
                    planned_start=card.planned_start,
                    status=card.status,
                    price_kopecks=card.price_kopecks,
                    paid_kopecks=card.net_paid_kopecks,
                    debt_kopecks=issue.debt_kopecks,
                    days=issue.days,
                )
            )
        rows = self._sort_r3(rows)
        counts = {"Долг": 0, "Неявка": 0, "Просрочена": 0}
        for row in rows:
            counts[row.issue_type] = counts.get(row.issue_type, 0) + 1
        total_debt = sum(row.debt_kopecks for row in rows)
        totals = (
            ("Количество: Долг", str(counts["Долг"])),
            ("Количество: Неявка", str(counts["Неявка"])),
            ("Количество: Просрочена", str(counts["Просрочена"])),
            ("Σ долг", format_money(total_debt)),
        )
        text = (
            f"Итого: {len(rows)} {records_word(len(rows))} · "
            f"Долг: {counts['Долг']} · Неявка: {counts['Неявка']} · "
            f"Просрочена: {counts['Просрочена']} · "
            f"Σ долг: {format_money(total_debt)}"
        )
        return rows, totals, text

    def _sort_r3(self, rows: list[ReportR3Row]) -> list[ReportR3Row]:
        key = str(self.sort_combo.currentData() or "issue_type")
        direction = str(self.direction_combo.currentData() or "asc")
        reverse = direction == "desc"
        if key == "debt_kopecks":
            rows.sort(
                key=lambda row: (
                    -row.debt_kopecks if reverse else row.debt_kopecks,
                    row.planned_start,
                    row.record_id,
                )
            )
        elif key == "planned_start":
            rows.sort(key=lambda row: (row.planned_start, row.record_id), reverse=reverse)
        elif key == "client_name":
            rows.sort(
                key=lambda row: (
                    row.client_name.casefold(),
                    row.planned_start,
                    row.record_id,
                ),
                reverse=reverse,
            )
        else:
            rows.sort(
                key=lambda row: (
                    _TYPE_ORDER.get(row.issue_type, 9),
                    row.planned_start,
                    row.record_id,
                ),
                reverse=reverse,
            )
        return rows

    def _sync_sort_indicator(self) -> None:
        kind = self._kind()
        mapping = {
            REPORT_R1: _R1_SORT_COLUMNS,
            REPORT_R2: _R2_SORT_COLUMNS,
            REPORT_R3: _R3_SORT_COLUMNS,
        }[kind]
        current = str(self.sort_combo.currentData())
        section = next(
            (column for column, key in mapping.items() if key == current), None
        )
        if section is None:
            return
        order = (
            Qt.SortOrder.AscendingOrder
            if self.direction_combo.currentData() == "asc"
            else Qt.SortOrder.DescendingOrder
        )
        self.table.horizontalHeader().setSortIndicator(section, order)

    # --- экспорт ---------------------------------------------------------
    def open_export(self) -> None:
        if self._document is None:
            return
        dialog = ExportDialog(self._document, parent=self)
        if dialog.exec():
            path = getattr(dialog, "exported_path", None)
            if path is not None:
                self.info_label.setText(f"Отчёт сохранён: {path}")
                self.info_label.setVisible(True)
