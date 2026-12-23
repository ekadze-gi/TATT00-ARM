"""Экран эскизов клиентов."""

from __future__ import annotations

import logging
from contextlib import closing

from PyQt6.QtCore import pyqtSignal
from PyQt6.QtWidgets import (
    QFrame,
    QHBoxLayout,
    QLabel,
    QPushButton,
    QStackedWidget,
    QTableView,
    QVBoxLayout,
    QWidget,
)

from arm_salon.db.connection import open_db
from arm_salon.domain.errors import AppError
from arm_salon.domain.formatting import format_datetime
from arm_salon.domain.models import ClientListItem, Sketch
from arm_salon.repositories.catalog_repo import CatalogRepository
from arm_salon.services.catalog_service import CatalogService
from arm_salon.ui.dialogs.sketch import SketchDialog
from arm_salon.ui.error_dialogs import message_for_error
from arm_salon.ui.models.catalog_table import CatalogTableModel, ColumnSpec
from arm_salon.ui.widgets.common import EmptyState, NoticeLabel, PageHeader
from arm_salon.ui.widgets.controls import SearchableComboBox
from arm_salon.ui.widgets.tables import configure_table, fit_columns, stretch_columns

_LOG = logging.getLogger("arm_salon.ui")


class SketchesPage(QWidget):
    open_clients_requested = pyqtSignal()

    def __init__(self, catalog: CatalogService, parent=None) -> None:
        super().__init__(parent)
        self.setObjectName("sketchesPage")
        self.catalog = catalog
        self._clients: list[ClientListItem] = []
        self._empty_action = self.refresh

        root = QVBoxLayout(self)
        root.setContentsMargins(24, 20, 24, 20)
        root.setSpacing(14)

        header = PageHeader("Эскизы", "Эскизы и референсы клиентов")
        self.new_button = QPushButton("Новый эскиз")
        self.new_button.setObjectName("PrimaryAction")
        header.add_action(self.new_button)
        root.addWidget(header)

        self.notice = NoticeLabel("pageNotice")
        root.addWidget(self.notice)

        filter_card = QFrame()
        filter_card.setObjectName("FilterCard")
        filter_layout = QHBoxLayout(filter_card)
        filter_layout.setContentsMargins(14, 10, 14, 10)
        filter_layout.setSpacing(8)
        client_label = QLabel("Клиент")
        client_label.setObjectName("FieldLabel")
        self.client_combo = SearchableComboBox()
        self.client_combo.setObjectName("sketchClientCombo")
        self.client_combo.setAccessibleName("Клиент для эскизов")
        self.client_combo.setMinimumWidth(320)
        client_label.setBuddy(self.client_combo)
        filter_layout.addWidget(client_label)
        filter_layout.addWidget(self.client_combo, 1)
        root.addWidget(filter_card)

        self.model = CatalogTableModel(
            [
                ColumnSpec("Название", lambda row: row.title),
                ColumnSpec("Описание", lambda row: row.description or "—"),
                ColumnSpec("Создан", lambda row: format_datetime(row.created_at)),
            ]
        )
        self.table = QTableView()
        self.table.setObjectName("sketchesTable")
        self.table.setModel(self.model)
        self.table.setAccessibleName("Список эскизов")
        configure_table(self.table)
        stretch_columns(self.table, [0, 1])
        fit_columns(self.table, [2])

        self.empty = EmptyState()
        self.empty.action_triggered.connect(self._run_empty_action)
        self.stack = QStackedWidget()
        self.stack.setObjectName("sketchesContent")
        self.stack.addWidget(self.table)
        self.stack.addWidget(self.empty)
        root.addWidget(self.stack, 1)

        self.new_button.clicked.connect(self.create_sketch)
        self.client_combo.currentIndexChanged.connect(lambda _index: self._load_selected_client())

        self.refresh()

    def refresh(self) -> None:
        self.notice.clear_message()
        try:
            self._clients = self.catalog.list_clients()
        except AppError as exc:
            self._load_error(message_for_error(exc))
            return
        except Exception:  # noqa: BLE001 - граница экрана
            _LOG.exception("Не удалось загрузить клиентов для эскизов")
            self._load_error("Не удалось загрузить клиентов. Попробуйте ещё раз.")
            return
        previous = self.client_combo.selected_data()
        self.client_combo.set_items(
            [(item.full_name, item.client_id) for item in self._clients],
            placeholder="Выберите клиента",
        )
        if previous is not None:
            self.client_combo.select_data(previous)
        if not self._clients:
            self.model.set_rows([])
            self.empty.set_state(
                "Клиентов пока нет",
                "Сначала добавьте клиента в разделе «Клиенты», затем создайте эскиз.",
                "Перейти к клиентам",
            )
            self._empty_action = self.open_clients_requested.emit
            self.new_button.setEnabled(False)
            self.stack.setCurrentWidget(self.empty)
            return
        self.new_button.setEnabled(True)
        if self.client_combo.selected_data() is None:
            candidate = self._clients[0]
            for item in self._clients:
                try:
                    if self._load_sketches(item.client_id):
                        candidate = item
                        break
                except AppError as exc:
                    self._load_error(message_for_error(exc))
                    return
                except Exception:  # noqa: BLE001 - граница экрана
                    _LOG.exception("Не удалось прочитать эскизы")
                    self._load_error("Не удалось загрузить эскизы. Попробуйте ещё раз.")
                    return
            self.client_combo.blockSignals(True)
            self.client_combo.select_data(candidate.client_id)
            self.client_combo.blockSignals(False)
        self._load_selected_client()

    def _load_selected_client(self) -> None:
        client_id = self.client_combo.selected_data()
        if client_id is None:
            self.model.set_rows([])
            self.empty.set_state(
                "Выберите клиента",
                "Выберите клиента в списке, чтобы увидеть его эскизы.",
                "Выбрать клиента",
            )
            self._empty_action = self.client_combo.setFocus
            self.stack.setCurrentWidget(self.empty)
            return
        try:
            sketches = self._load_sketches(int(client_id))
        except AppError as exc:
            self._load_error(message_for_error(exc))
            return
        except Exception as exc:  # noqa: BLE001 - граница экрана
            _LOG.exception("Не удалось прочитать эскизы")
            self._load_error("Не удалось загрузить эскизы. Попробуйте ещё раз.")
            return
        self.notice.clear_message()
        self.model.set_rows(sketches)
        if sketches:
            self.stack.setCurrentWidget(self.table)
            return
        self.empty.set_state(
            "Эскизов пока нет",
            "У выбранного клиента ещё нет эскизов.",
            "Добавить эскиз",
        )
        self._empty_action = self.create_sketch
        self.stack.setCurrentWidget(self.empty)

    def _load_sketches(self, client_id: int) -> list[Sketch]:
        # CatalogService среза 1 не содержит чтения списка эскизов; используется
        # существующий read-only метод репозитория без новых SQL-запросов.
        with closing(open_db(self.catalog.db_path)) as conn:
            return CatalogRepository(conn).list_sketches(client_id)

    def _load_error(self, text: str) -> None:
        self.notice.show_message(text)
        self.model.set_rows([])
        self.empty.set_state(
            "Не удалось загрузить эскизы",
            text,
            "Повторить",
        )
        self._empty_action = self.refresh
        self.stack.setCurrentWidget(self.empty)

    def _run_empty_action(self) -> None:
        self._empty_action()

    def create_sketch(self) -> None:
        client_id = self.client_combo.selected_data()
        try:
            dialog = SketchDialog(
                self.catalog,
                client_id=int(client_id) if client_id is not None else None,
                parent=self,
            )
        except AppError as exc:
            self.notice.show_message(message_for_error(exc))
            return
        if dialog.exec():
            self.notice.clear_message()
            self.refresh()
