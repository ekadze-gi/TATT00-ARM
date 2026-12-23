"""Экран мастеров."""

from __future__ import annotations

import logging

from PyQt6.QtCore import Qt
from PyQt6.QtWidgets import (
    QFrame,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QPushButton,
    QStackedWidget,
    QTableView,
    QVBoxLayout,
    QWidget,
)

from arm_salon.domain.errors import AppError
from arm_salon.domain.models import Master
from arm_salon.services.catalog_service import CatalogService
from arm_salon.ui.dialogs.master import MasterDialog
from arm_salon.ui.error_dialogs import ask_confirmation, message_for_error
from arm_salon.ui.models.catalog_table import CatalogTableModel, ColumnSpec
from arm_salon.ui.widgets.common import EmptyState, NoticeLabel, PageHeader
from arm_salon.ui.widgets.search import matches_tokens, search_tokens
from arm_salon.ui.widgets.tables import configure_table, fit_columns, selected_row, stretch_columns

_LOG = logging.getLogger("arm_salon.ui")


class MastersPage(QWidget):
    def __init__(self, catalog: CatalogService, parent=None) -> None:
        super().__init__(parent)
        self.setObjectName("mastersPage")
        self.catalog = catalog
        self._all_rows: list[Master] = []
        self._service_counts: dict[int, int] = {}
        self._empty_action = self.refresh

        root = QVBoxLayout(self)
        root.setContentsMargins(24, 20, 24, 20)
        root.setSpacing(14)

        header = PageHeader("Мастера", "Сотрудники и допуски к услугам")
        self.new_button = QPushButton("Новый мастер")
        self.new_button.setObjectName("PrimaryAction")
        self.edit_button = QPushButton("Редактировать")
        self.edit_button.setObjectName("editMasterAction")
        self.delete_button = QPushButton("Удалить")
        self.delete_button.setObjectName("deleteMasterAction")
        self.delete_button.setProperty("danger", True)
        header.add_action(self.new_button)
        header.add_action(self.edit_button)
        header.add_action(self.delete_button)
        root.addWidget(header)

        self.notice = NoticeLabel("pageNotice")
        root.addWidget(self.notice)

        filter_card = QFrame()
        filter_card.setObjectName("FilterCard")
        filter_layout = QHBoxLayout(filter_card)
        filter_layout.setContentsMargins(14, 10, 14, 10)
        filter_layout.setSpacing(8)
        search_label = QLabel("Поиск")
        search_label.setObjectName("FieldLabel")
        self.search_edit = QLineEdit()
        self.search_edit.setObjectName("mastersSearch")
        self.search_edit.setAccessibleName("Поиск мастеров")
        search_label.setBuddy(self.search_edit)
        self.reset_button = QPushButton("Сбросить поиск")
        self.reset_button.setObjectName("resetMasterSearch")
        filter_layout.addWidget(search_label)
        filter_layout.addWidget(self.search_edit, 1)
        filter_layout.addWidget(self.reset_button)
        root.addWidget(filter_card)

        self.model = CatalogTableModel(
            [
                ColumnSpec("ФИО", lambda row: row.full_name),
                ColumnSpec("Телефон", lambda row: row.phone or "—"),
                ColumnSpec("Специализация", lambda row: row.specialization or "—"),
                ColumnSpec(
                    "Услуг",
                    lambda row: str(self._service_counts.get(row.id, 0)),
                    alignment=Qt.AlignmentFlag.AlignCenter,
                ),
                ColumnSpec(
                    "Статус",
                    lambda row: "Работает" if row.is_active else "Неактивен",
                    alignment=Qt.AlignmentFlag.AlignCenter,
                ),
            ]
        )
        self.table = QTableView()
        self.table.setObjectName("mastersTable")
        self.table.setModel(self.model)
        self.table.setAccessibleName("Список мастеров")
        configure_table(self.table)
        stretch_columns(self.table, [0, 2])
        fit_columns(self.table, [1, 3, 4])
        self.table.doubleClicked.connect(lambda _index: self.edit_selected())

        self.empty = EmptyState()
        self.empty.action_triggered.connect(self._run_empty_action)
        self.stack = QStackedWidget()
        self.stack.setObjectName("mastersContent")
        self.stack.addWidget(self.table)
        self.stack.addWidget(self.empty)
        root.addWidget(self.stack, 1)

        self.new_button.clicked.connect(self.create_master)
        self.edit_button.clicked.connect(self.edit_selected)
        self.delete_button.clicked.connect(self.delete_selected)
        self.reset_button.clicked.connect(self._reset_search)
        self.search_edit.textChanged.connect(self._apply_filter)
        self.table.selectionModel().selectionChanged.connect(self._update_buttons)

        self._update_buttons()
        self.refresh()

    def refresh(self) -> None:
        self.notice.clear_message()
        try:
            masters = self.catalog.list_masters()
            self._service_counts = {
                master.id: len(self.catalog.list_master_services(master.id))
                for master in masters
            }
        except AppError as exc:
            self._load_error(message_for_error(exc))
            return
        except Exception:  # noqa: BLE001 - граница экрана
            _LOG.exception("Не удалось загрузить мастеров")
            self._load_error("Не удалось загрузить мастеров. Попробуйте ещё раз.")
            return
        self._all_rows = masters
        self._apply_filter()

    def _apply_filter(self, *_args) -> None:
        tokens = search_tokens(self.search_edit.text())
        needle = bool(tokens)
        rows = self._all_rows
        if tokens:
            rows = [
                row
                for row in rows
                if matches_tokens(
                    (row.full_name, row.phone, row.specialization),
                    tokens,
                    phone=row.phone,
                )
            ]
        self.model.set_rows(rows)
        self._update_buttons()
        if rows:
            self.stack.setCurrentWidget(self.table)
            return
        if needle:
            self.empty.set_state(
                "Мастера не найдены",
                "По заданному запросу мастеров нет. Сбросьте поиск или измените его.",
                "Сбросить поиск",
            )
            self._empty_action = self._reset_search
        else:
            self.empty.set_state(
                "Мастеров пока нет",
                "Добавьте первого мастера и укажите его допуски к услугам.",
                "Добавить мастера",
            )
            self._empty_action = self.create_master
        self.stack.setCurrentWidget(self.empty)

    def _load_error(self, text: str) -> None:
        self.notice.show_message(text)
        self.model.set_rows([])
        self.empty.set_state(
            "Не удалось загрузить мастеров",
            text,
            "Повторить",
        )
        self._empty_action = self.refresh
        self.stack.setCurrentWidget(self.empty)
        self._update_buttons()

    def _run_empty_action(self) -> None:
        self._empty_action()

    def _reset_search(self) -> None:
        self.search_edit.clear()
        self._apply_filter()

    def _selected_master(self) -> Master | None:
        row = selected_row(self.table)
        if row is None:
            return None
        return self.model.row_at(row)

    def _update_buttons(self) -> None:
        has_selection = self._selected_master() is not None
        self.edit_button.setEnabled(has_selection)
        self.delete_button.setEnabled(has_selection)

    def create_master(self) -> None:
        try:
            dialog = MasterDialog(self.catalog, parent=self)
        except AppError as exc:
            self.notice.show_message(message_for_error(exc))
            return
        if dialog.exec():
            self.notice.clear_message()
            self.refresh()

    def edit_selected(self) -> None:
        master = self._selected_master()
        if master is None:
            return
        try:
            dialog = MasterDialog(self.catalog, master=master, parent=self)
        except AppError as exc:
            self.notice.show_message(message_for_error(exc))
            return
        if dialog.exec():
            self.notice.clear_message()
            self.refresh()

    def delete_selected(self) -> None:
        master = self._selected_master()
        if master is None:
            return
        confirmed = ask_confirmation(
            self,
            "Удаление мастера",
            f"Удалить мастера «{master.full_name}»? Действие нельзя отменить.",
            confirm_text="Удалить",
        )
        if not confirmed:
            return
        try:
            self.catalog.delete_master(master.id)
        except AppError as exc:
            self.notice.show_message(message_for_error(exc))
            return
        self.notice.clear_message()
        self.refresh()
