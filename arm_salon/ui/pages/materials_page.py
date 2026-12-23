"""Экран материалов."""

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
from arm_salon.domain.formatting import format_money, format_quantity
from arm_salon.domain.models import Material
from arm_salon.services.catalog_service import CatalogService
from arm_salon.ui.dialogs.material import MaterialDialog
from arm_salon.ui.error_dialogs import ask_confirmation, message_for_error
from arm_salon.ui.models.catalog_table import CatalogTableModel, ColumnSpec
from arm_salon.ui.widgets.common import EmptyState, NoticeLabel, PageHeader
from arm_salon.ui.widgets.tables import configure_table, fit_columns, selected_row, stretch_columns

_LOG = logging.getLogger("arm_salon.ui")


class MaterialsPage(QWidget):
    def __init__(self, catalog: CatalogService, parent=None) -> None:
        super().__init__(parent)
        self.setObjectName("materialsPage")
        self.catalog = catalog
        self._all_rows: list[Material] = []
        self._empty_action = self.refresh

        root = QVBoxLayout(self)
        root.setContentsMargins(24, 20, 24, 20)
        root.setSpacing(14)

        header = PageHeader("Материалы", "Складской учёт и стоимость расходников")
        self.new_button = QPushButton("Новый материал")
        self.new_button.setObjectName("PrimaryAction")
        self.edit_button = QPushButton("Редактировать")
        self.edit_button.setObjectName("editMaterialAction")
        self.delete_button = QPushButton("Удалить")
        self.delete_button.setObjectName("deleteMaterialAction")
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
        self.search_edit.setObjectName("materialsSearch")
        self.search_edit.setAccessibleName("Поиск материалов")
        search_label.setBuddy(self.search_edit)
        self.reset_button = QPushButton("Сбросить поиск")
        self.reset_button.setObjectName("resetMaterialSearch")
        filter_layout.addWidget(search_label)
        filter_layout.addWidget(self.search_edit, 1)
        filter_layout.addWidget(self.reset_button)
        root.addWidget(filter_card)

        self.model = CatalogTableModel(
            [
                ColumnSpec("Название", lambda row: row.name),
                ColumnSpec(
                    "Единица",
                    lambda row: row.unit,
                    alignment=Qt.AlignmentFlag.AlignCenter,
                ),
                ColumnSpec(
                    "Остаток",
                    lambda row: f"{format_quantity(row.stock_thousandths)} {row.unit}",
                    alignment=Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter,
                    danger=lambda row: row.stock_thousandths <= 0,
                ),
                ColumnSpec(
                    "Цена",
                    lambda row: format_money(row.cost_per_unit_kopecks),
                    alignment=Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter,
                ),
                ColumnSpec(
                    "Статус",
                    lambda row: "Активен" if row.is_active else "Неактивен",
                    alignment=Qt.AlignmentFlag.AlignCenter,
                ),
            ]
        )
        self.table = QTableView()
        self.table.setObjectName("materialsTable")
        self.table.setModel(self.model)
        self.table.setAccessibleName("Список материалов")
        configure_table(self.table)
        stretch_columns(self.table, [0])
        fit_columns(self.table, [1, 2, 3, 4])
        self.table.doubleClicked.connect(lambda _index: self.edit_selected())

        self.empty = EmptyState()
        self.empty.action_triggered.connect(self._run_empty_action)
        self.stack = QStackedWidget()
        self.stack.setObjectName("materialsContent")
        self.stack.addWidget(self.table)
        self.stack.addWidget(self.empty)
        root.addWidget(self.stack, 1)

        self.new_button.clicked.connect(self.create_material)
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
            self._all_rows = self.catalog.list_materials()
        except AppError as exc:
            self._load_error(message_for_error(exc))
            return
        except Exception:  # noqa: BLE001 - граница экрана
            _LOG.exception("Не удалось загрузить материалы")
            self._load_error("Не удалось загрузить материалы. Попробуйте ещё раз.")
            return
        self._apply_filter()

    def _apply_filter(self, *_args) -> None:
        needle = self.search_edit.text().strip().casefold()
        rows = self._all_rows
        if needle:
            rows = [
                row
                for row in rows
                if needle in row.name.casefold() or needle in row.unit.casefold()
            ]
        self.model.set_rows(rows)
        self._update_buttons()
        if rows:
            self.stack.setCurrentWidget(self.table)
            return
        if needle:
            self.empty.set_state(
                "Материалы не найдены",
                "По заданному запросу материалов нет. Сбросьте поиск или измените его.",
                "Сбросить поиск",
            )
            self._empty_action = self._reset_search
        else:
            self.empty.set_state(
                "Материалов пока нет",
                "Добавьте первый материал, чтобы учитывать расход при завершении.",
                "Добавить материал",
            )
            self._empty_action = self.create_material
        self.stack.setCurrentWidget(self.empty)

    def _load_error(self, text: str) -> None:
        self.notice.show_message(text)
        self.model.set_rows([])
        self.empty.set_state(
            "Не удалось загрузить материалы",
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

    def _selected_material(self) -> Material | None:
        row = selected_row(self.table)
        if row is None:
            return None
        return self.model.row_at(row)

    def _update_buttons(self) -> None:
        has_selection = self._selected_material() is not None
        self.edit_button.setEnabled(has_selection)
        self.delete_button.setEnabled(has_selection)

    def create_material(self) -> None:
        try:
            dialog = MaterialDialog(self.catalog, parent=self)
        except AppError as exc:
            self.notice.show_message(message_for_error(exc))
            return
        if dialog.exec():
            self.notice.clear_message()
            self.refresh()

    def edit_selected(self) -> None:
        material = self._selected_material()
        if material is None:
            return
        try:
            dialog = MaterialDialog(self.catalog, material=material, parent=self)
        except AppError as exc:
            self.notice.show_message(message_for_error(exc))
            return
        if dialog.exec():
            self.notice.clear_message()
            self.refresh()

    def delete_selected(self) -> None:
        material = self._selected_material()
        if material is None:
            return
        confirmed = ask_confirmation(
            self,
            "Удаление материала",
            f"Удалить материал «{material.name}»? Действие нельзя отменить.",
            confirm_text="Удалить",
        )
        if not confirmed:
            return
        try:
            self.catalog.delete_material(material.id)
        except AppError as exc:
            self.notice.show_message(message_for_error(exc))
            return
        self.notice.clear_message()
        self.refresh()
