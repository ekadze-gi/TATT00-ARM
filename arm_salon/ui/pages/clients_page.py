"""Экран клиентов."""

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
from arm_salon.domain.formatting import format_money
from arm_salon.domain.models import ClientListItem
from arm_salon.services.catalog_service import CatalogService
from arm_salon.ui.dialogs.client import ClientDialog
from arm_salon.ui.error_dialogs import ask_confirmation, message_for_error
from arm_salon.ui.models.catalog_table import CatalogTableModel, ColumnSpec
from arm_salon.ui.widgets.common import EmptyState, NoticeLabel, PageHeader
from arm_salon.ui.widgets.search import matches_tokens, search_tokens
from arm_salon.ui.widgets.tables import configure_table, fit_columns, selected_row, stretch_columns

_LOG = logging.getLogger("arm_salon.ui")


class ClientsPage(QWidget):
    def __init__(self, catalog: CatalogService, parent=None) -> None:
        super().__init__(parent)
        self.setObjectName("clientsPage")
        self.catalog = catalog
        self._all_rows: list[ClientListItem] = []
        self._empty_action = self.refresh

        root = QVBoxLayout(self)
        root.setContentsMargins(24, 20, 24, 20)
        root.setSpacing(14)

        header = PageHeader("Клиенты", "Картотека клиентов и задолженность")
        self.new_button = QPushButton("Новый клиент")
        self.new_button.setObjectName("PrimaryAction")
        self.edit_button = QPushButton("Редактировать")
        self.edit_button.setObjectName("editClientAction")
        self.delete_button = QPushButton("Удалить")
        self.delete_button.setObjectName("deleteClientAction")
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
        self.search_edit.setObjectName("clientsSearch")
        self.search_edit.setAccessibleName("Поиск клиентов")
        search_label.setBuddy(self.search_edit)
        self.reset_button = QPushButton("Сбросить поиск")
        self.reset_button.setObjectName("resetClientSearch")
        filter_layout.addWidget(search_label)
        filter_layout.addWidget(self.search_edit, 1)
        filter_layout.addWidget(self.reset_button)
        root.addWidget(filter_card)

        self.model = CatalogTableModel(
            [
                ColumnSpec("ФИО", lambda row: row.full_name),
                ColumnSpec("Телефон", lambda row: row.phone),
                ColumnSpec(
                    "Записей",
                    lambda row: str(row.record_count),
                    alignment=Qt.AlignmentFlag.AlignCenter,
                ),
                ColumnSpec(
                    "Долг",
                    lambda row: format_money(row.debt_kopecks),
                    alignment=Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter,
                    danger=lambda row: row.debt_kopecks > 0,
                ),
            ]
        )
        self.table = QTableView()
        self.table.setObjectName("clientsTable")
        self.table.setModel(self.model)
        self.table.setAccessibleName("Список клиентов")
        configure_table(self.table)
        stretch_columns(self.table, [0])
        fit_columns(self.table, [1, 2, 3])
        self.table.doubleClicked.connect(lambda _index: self.edit_selected())

        self.empty = EmptyState()
        self.empty.action_triggered.connect(self._run_empty_action)
        self.stack = QStackedWidget()
        self.stack.setObjectName("clientsContent")
        self.stack.addWidget(self.table)
        self.stack.addWidget(self.empty)
        root.addWidget(self.stack, 1)

        self.new_button.clicked.connect(self.create_client)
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
            self._all_rows = self.catalog.list_clients()
        except AppError as exc:
            self._load_error(message_for_error(exc))
            return
        except Exception:  # noqa: BLE001 - граница экрана
            _LOG.exception("Не удалось загрузить клиентов")
            self._load_error("Не удалось загрузить клиентов. Попробуйте ещё раз.")
            return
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
                    (row.full_name, row.display_name, row.phone),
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
                "Клиенты не найдены",
                "По заданному запросу клиентов нет. Сбросьте поиск или измените его.",
                "Сбросить поиск",
            )
            self._empty_action = self._reset_search
        else:
            self.empty.set_state(
                "Клиентов пока нет",
                "Добавьте первого клиента, чтобы начать работу.",
                "Добавить клиента",
            )
            self._empty_action = self.create_client
        self.stack.setCurrentWidget(self.empty)

    def _load_error(self, text: str) -> None:
        self.notice.show_message(text)
        self.model.set_rows([])
        self.empty.set_state(
            "Не удалось загрузить клиентов",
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

    def _selected_client(self) -> ClientListItem | None:
        row = selected_row(self.table)
        if row is None:
            return None
        return self.model.row_at(row)

    def _update_buttons(self) -> None:
        has_selection = self._selected_client() is not None
        self.edit_button.setEnabled(has_selection)
        self.delete_button.setEnabled(has_selection)

    def create_client(self) -> None:
        try:
            dialog = ClientDialog(self.catalog, parent=self)
        except AppError as exc:
            self.notice.show_message(message_for_error(exc))
            return
        if dialog.exec():
            self.notice.clear_message()
            self.refresh()

    def edit_selected(self) -> None:
        item = self._selected_client()
        if item is None:
            return
        try:
            client = self.catalog.get_client(item.client_id)
            dialog = ClientDialog(self.catalog, client=client, parent=self)
        except AppError as exc:
            self.refresh()
            self.notice.show_message(message_for_error(exc))
            return
        if dialog.exec():
            self.notice.clear_message()
            self.refresh()

    def delete_selected(self) -> None:
        item = self._selected_client()
        if item is None:
            return
        confirmed = ask_confirmation(
            self,
            "Удаление клиента",
            f"Удалить клиента «{item.full_name}»? Действие нельзя отменить.",
            confirm_text="Удалить",
        )
        if not confirmed:
            return
        try:
            self.catalog.delete_client(item.client_id)
        except AppError as exc:
            self.notice.show_message(message_for_error(exc))
            return
        self.notice.clear_message()
        self.refresh()
