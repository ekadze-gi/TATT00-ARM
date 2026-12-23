"""Экран записей: поиск, фильтры, сортировка и переход в карточку."""

from __future__ import annotations

import logging

from PyQt6.QtCore import Qt, pyqtSignal
from PyQt6.QtWidgets import (
    QComboBox,
    QFrame,
    QGridLayout,
    QLabel,
    QLineEdit,
    QPushButton,
    QStackedWidget,
    QTableView,
    QVBoxLayout,
    QWidget,
)

from arm_salon.domain.enums import RecordStatus
from arm_salon.domain.errors import AppError
from arm_salon.domain.formatting import format_money
from arm_salon.domain.models import RecordCard
from arm_salon.services.catalog_service import CatalogService
from arm_salon.services.record_service import RecordService
from arm_salon.ui.dialogs.record_form import RecordFormDialog
from arm_salon.ui.error_dialogs import message_for_error
from arm_salon.ui.models.record_table import RecordTableModel
from arm_salon.ui.pages.record_card_page import RecordCardPage
from arm_salon.ui.widgets.common import EmptyState, NoticeLabel, PageHeader
from arm_salon.ui.widgets.controls import fill_combo
from arm_salon.ui.widgets.period import PeriodFilter
from arm_salon.ui.widgets.search import matches_tokens, search_tokens
from arm_salon.ui.widgets.tables import configure_table, fit_columns, selected_row, stretch_columns

_LOG = logging.getLogger("arm_salon.ui")


def records_word(count: int) -> str:
    if count % 10 == 1 and count % 100 != 11:
        return "запись"
    if count % 10 in (2, 3, 4) and count % 100 not in (12, 13, 14):
        return "записи"
    return "записей"


class RecordsListPage(QWidget):
    record_open_requested = pyqtSignal(int)

    _SORT_COLUMNS = {0: "planned_start", 1: "client_full_name", 5: "price_kopecks"}

    def __init__(self, catalog: CatalogService, records: RecordService, parent=None) -> None:
        super().__init__(parent)
        self.setObjectName("recordsListPage")
        self.catalog = catalog
        self.records = records
        self._sort_key = "planned_start"
        self._sort_direction = "asc"
        self._empty_action = self.refresh

        root = QVBoxLayout(self)
        root.setContentsMargins(24, 20, 24, 20)
        root.setSpacing(12)

        header = PageHeader("Записи", "Расписание, статусы и оплаты")
        self.open_button = QPushButton("Открыть")
        self.open_button.setObjectName("openRecordAction")
        self.new_button = QPushButton("Новая запись")
        self.new_button.setObjectName("PrimaryAction")
        header.add_action(self.open_button)
        header.add_action(self.new_button)
        root.addWidget(header)

        self.notice = NoticeLabel("pageNotice")
        root.addWidget(self.notice)

        filter_card = QFrame()
        filter_card.setObjectName("FilterCard")
        filter_layout = QGridLayout(filter_card)
        filter_layout.setContentsMargins(14, 10, 14, 10)
        filter_layout.setHorizontalSpacing(10)
        filter_layout.setVerticalSpacing(5)

        search_label = QLabel("Поиск")
        search_label.setObjectName("FieldLabel")
        self.search_edit = QLineEdit()
        self.search_edit.setObjectName("recordsSearch")
        self.search_edit.setAccessibleName("Поиск по клиенту, телефону или мастеру")
        search_label.setBuddy(self.search_edit)

        status_label = QLabel("Статус")
        status_label.setObjectName("FieldLabel")
        self.status_combo = QComboBox()
        self.status_combo.setObjectName("recordStatusFilter")
        self.status_combo.setAccessibleName("Фильтр по статусу")
        status_label.setBuddy(self.status_combo)

        master_label = QLabel("Мастер")
        master_label.setObjectName("FieldLabel")
        self.master_combo = QComboBox()
        self.master_combo.setObjectName("recordMasterFilter")
        self.master_combo.setAccessibleName("Фильтр по мастеру")
        master_label.setBuddy(self.master_combo)

        service_label = QLabel("Услуга")
        service_label.setObjectName("FieldLabel")
        self.service_combo = QComboBox()
        self.service_combo.setObjectName("recordServiceFilter")
        self.service_combo.setAccessibleName("Фильтр по услуге")
        service_label.setBuddy(self.service_combo)

        filter_layout.addWidget(search_label, 0, 0)
        filter_layout.addWidget(status_label, 0, 1)
        filter_layout.addWidget(master_label, 0, 2)
        filter_layout.addWidget(service_label, 0, 3)
        filter_layout.addWidget(self.search_edit, 1, 0)
        filter_layout.addWidget(self.status_combo, 1, 1)
        filter_layout.addWidget(self.master_combo, 1, 2)
        filter_layout.addWidget(self.service_combo, 1, 3)
        filter_layout.setColumnStretch(0, 2)
        filter_layout.setColumnStretch(1, 1)
        filter_layout.setColumnStretch(2, 1)
        filter_layout.setColumnStretch(3, 1)

        self.period_filter = PeriodFilter()
        self.period_filter.set_reference_date(self.records.clock.now().date())
        filter_layout.addWidget(self.period_filter, 2, 0, 1, 3)
        self.reset_button = QPushButton("Сбросить фильтры")
        self.reset_button.setObjectName("resetRecordFilters")
        filter_layout.addWidget(self.reset_button, 2, 3, Qt.AlignmentFlag.AlignRight)
        root.addWidget(filter_card)

        self.model = RecordTableModel()
        self.table = QTableView()
        self.table.setObjectName("recordsTable")
        self.table.setModel(self.model)
        self.table.setAccessibleName("Список записей")
        configure_table(self.table, sortable=True)
        stretch_columns(self.table, [1, 2, 3])
        fit_columns(self.table, [0, 4, 5, 6, 7])
        header_view = self.table.horizontalHeader()
        header_view.setSortIndicator(0, Qt.SortOrder.AscendingOrder)
        header_view.sectionClicked.connect(self._on_header_clicked)
        self.table.doubleClicked.connect(lambda _index: self.open_selected())
        self.table.activated.connect(lambda _index: self.open_selected())

        self.totals_label = QLabel()
        self.totals_label.setObjectName("recordsTotals")
        self.totals_label.setWordWrap(True)

        table_page = QWidget()
        table_layout = QVBoxLayout(table_page)
        table_layout.setContentsMargins(0, 0, 0, 0)
        table_layout.setSpacing(6)
        table_layout.addWidget(self.table, 1)
        table_layout.addWidget(self.totals_label)

        self.empty = EmptyState()
        self.empty.action_triggered.connect(self._run_empty_action)
        self.stack = QStackedWidget()
        self.stack.setObjectName("recordsContent")
        self.stack.addWidget(table_page)
        self.stack.addWidget(self.empty)
        root.addWidget(self.stack, 1)

        self.open_button.clicked.connect(self.open_selected)
        self.new_button.clicked.connect(self.create_record)
        self.reset_button.clicked.connect(self.reset_filters)
        self.search_edit.textChanged.connect(self.refresh)
        self.status_combo.currentIndexChanged.connect(self.refresh)
        self.master_combo.currentIndexChanged.connect(self.refresh)
        self.service_combo.currentIndexChanged.connect(self.refresh)
        self.period_filter.changed.connect(self.refresh)
        self.table.selectionModel().selectionChanged.connect(self._update_buttons)

        self._update_buttons()
        self.refresh()

    def refresh(self, *_args) -> None:
        self.notice.clear_message()
        try:
            self._fill_filters()
        except AppError as exc:
            self._load_error(message_for_error(exc))
            return
        except Exception:  # noqa: BLE001 - граница экрана
            _LOG.exception("Не удалось загрузить фильтры записей")
            self._load_error("Не удалось загрузить фильтры. Попробуйте ещё раз.")
            return
        period_error = self.period_filter.validate()
        if period_error:
            self.notice.show_message(period_error)
            self.model.set_rows(())
            self.totals_label.clear()
            self._update_buttons()
            return
        date_from, date_to = self.period_filter.iso_range()
        status = self.status_combo.currentData()
        master_id = self.master_combo.currentData()
        service_id = self.service_combo.currentData()
        try:
            result = self.records.list_records(
                status=str(status) if status is not None else None,
                master_id=int(master_id) if master_id is not None else None,
                date_from=date_from,
                date_to=date_to,
                sort=self._sort_key,
                direction=self._sort_direction,
            )
        except AppError as exc:
            self._load_error(message_for_error(exc))
            return
        except Exception:  # noqa: BLE001 - граница экрана
            _LOG.exception("Не удалось загрузить записи")
            self._load_error("Не удалось загрузить записи. Попробуйте ещё раз.")
            return

        tokens = search_tokens(self.search_edit.text())
        rows = result.rows
        if tokens:
            rows = tuple(
                row
                for row in rows
                if matches_tokens(
                    (row.client_full_name, row.client_name, row.client_phone, row.master_name),
                    tokens,
                    phone=row.client_phone,
                )
            )
        if service_id is not None:
            rows = tuple(row for row in rows if row.service_id == int(service_id))
        client_side_filter = bool(tokens) or service_id is not None
        self.model.set_rows(rows)
        self._update_buttons()

        if rows:
            self.stack.setCurrentIndex(0)
            if client_side_filter:
                total_price = sum(row.price_kopecks for row in rows)
                total_paid = sum(row.net_paid_kopecks for row in rows)
                total_debt = sum(row.debt_kopecks for row in rows)
            else:
                total_price = result.total_price_kopecks
                total_paid = result.total_paid_kopecks
                total_debt = result.total_debt_kopecks
            self.totals_label.setText(
                f"Итого: {len(rows)} {records_word(len(rows))} · "
                f"Стоимость {format_money(total_price)} · "
                f"Оплачено {format_money(total_paid)} · "
                f"Долг {format_money(total_debt)}"
            )
            return

        self.totals_label.clear()
        if self._has_filters():
            self.empty.set_state(
                "Записей не найдено",
                "По заданным условиям записей нет. Сбросьте фильтры или измените запрос.",
                "Сбросить фильтры",
            )
            self._empty_action = self.reset_filters
        else:
            self.empty.set_state(
                "Записей пока нет",
                "Создайте первую запись, чтобы начать работу.",
                "Создать запись",
            )
            self._empty_action = self.create_record
        self.stack.setCurrentIndex(1)

    def _fill_filters(self) -> None:
        fill_combo(
            self.status_combo,
            [(status.value, status.value) for status in RecordStatus],
            "Все статусы",
        )
        masters = self.catalog.list_masters()
        fill_combo(
            self.master_combo,
            [
                (master.full_name + ("" if master.is_active else " — неактивен"), master.id)
                for master in masters
            ],
            "Все мастера",
        )
        services = self.catalog.list_services()
        fill_combo(
            self.service_combo,
            [
                (service.name + ("" if service.is_active else " — неактивна"), service.id)
                for service in services
            ],
            "Все услуги",
        )

    def _has_filters(self) -> bool:
        return bool(
            self.search_edit.text().strip()
            or self.period_filter.enabled_box.isChecked()
            or self.status_combo.currentData() is not None
            or self.master_combo.currentData() is not None
            or self.service_combo.currentData() is not None
        )

    def _on_header_clicked(self, section: int) -> None:
        key = self._SORT_COLUMNS.get(section)
        if key is None:
            return
        if key == self._sort_key:
            self._sort_direction = "desc" if self._sort_direction == "asc" else "asc"
        else:
            self._sort_key = key
            self._sort_direction = "asc"
        order = (
            Qt.SortOrder.AscendingOrder
            if self._sort_direction == "asc"
            else Qt.SortOrder.DescendingOrder
        )
        self.table.horizontalHeader().setSortIndicator(section, order)
        self.refresh()

    def _load_error(self, text: str) -> None:
        self.notice.show_message(text)
        self.model.set_rows(())
        self.totals_label.clear()
        self.empty.set_state(
            "Не удалось загрузить записи",
            text,
            "Повторить",
        )
        self._empty_action = self.refresh
        self.stack.setCurrentIndex(1)
        self._update_buttons()

    def _run_empty_action(self) -> None:
        self._empty_action()

    def reset_filters(self) -> None:
        for widget in (
            self.search_edit,
            self.status_combo,
            self.master_combo,
            self.service_combo,
        ):
            widget.blockSignals(True)
        self.search_edit.clear()
        self.status_combo.setCurrentIndex(0)
        self.master_combo.setCurrentIndex(0)
        self.service_combo.setCurrentIndex(0)
        for widget in (
            self.search_edit,
            self.status_combo,
            self.master_combo,
            self.service_combo,
        ):
            widget.blockSignals(False)
        self.period_filter.reset()
        self.refresh()

    def _selected_record(self) -> RecordCard | None:
        row = selected_row(self.table)
        if row is None:
            return None
        return self.model.record_at(row)

    def _update_buttons(self) -> None:
        self.open_button.setEnabled(self._selected_record() is not None)

    def create_record(self) -> None:
        try:
            dialog = RecordFormDialog(self.catalog, self.records, parent=self)
        except AppError as exc:
            self.notice.show_message(message_for_error(exc))
            return
        if dialog.exec():
            self.notice.clear_message()
            self.refresh()

    def open_selected(self) -> None:
        card = self._selected_record()
        if card is None:
            return
        self.record_open_requested.emit(card.record_id)


class RecordsPage(QStackedWidget):
    def __init__(self, catalog: CatalogService, records: RecordService, parent=None) -> None:
        super().__init__(parent)
        self.setObjectName("recordsPage")
        self.catalog = catalog
        self.records = records
        self.list_page = RecordsListPage(catalog, records)
        self.card_page = RecordCardPage(catalog, records)
        self.addWidget(self.list_page)
        self.addWidget(self.card_page)

        self.list_page.record_open_requested.connect(self.open_record)
        self.card_page.back_requested.connect(self.show_list)
        self.card_page.record_changed.connect(self.list_page.refresh)
        self.card_page.record_deleted.connect(self.on_record_deleted)

    def open_record(self, record_id: int) -> None:
        self.card_page.open_record(record_id)
        self.setCurrentWidget(self.card_page)

    def show_list(self) -> None:
        self.list_page.refresh()
        self.setCurrentWidget(self.list_page)

    def on_record_deleted(self) -> None:
        self.list_page.refresh()
        self.setCurrentWidget(self.list_page)

    def refresh(self) -> None:
        if self.currentWidget() is self.card_page:
            self.card_page.refresh()
        else:
            self.list_page.refresh()
