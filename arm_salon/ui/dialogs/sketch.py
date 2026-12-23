"""Форма эскиза."""

from __future__ import annotations

from PyQt6.QtWidgets import QLineEdit, QPlainTextEdit

from arm_salon.domain.commands import CreateSketchCommand
from arm_salon.domain.errors import AppError, ErrorCode
from arm_salon.domain.models import Sketch
from arm_salon.services.catalog_service import CatalogService
from arm_salon.ui.widgets.controls import SearchableComboBox
from arm_salon.ui.widgets.form import FormDialog


class SketchDialog(FormDialog):
    def __init__(
        self,
        catalog: CatalogService,
        *,
        client_id: int | None = None,
        parent=None,
    ) -> None:
        super().__init__("Новый эскиз", parent)
        self.setObjectName("sketchDialog")
        self.catalog = catalog
        self.sketch: Sketch | None = None

        self.client_combo = SearchableComboBox()
        self.client_combo.setObjectName("clientCombo")
        self.client_combo.setAccessibleName("Клиент")
        self.client_combo.set_items(
            [(item.full_name, item.client_id) for item in catalog.list_clients()],
            placeholder="Выберите клиента",
        )
        if client_id is not None:
            self.client_combo.select_data(client_id)

        self.title_edit = QLineEdit()
        self.title_edit.setObjectName("titleEdit")
        self.description_edit = QPlainTextEdit()
        self.description_edit.setObjectName("descriptionEdit")
        self.description_edit.setMaximumHeight(100)

        self.add_row("Клиент", self.client_combo, required=True)
        self.add_row("Название", self.title_edit, required=True)
        self.add_row("Описание", self.description_edit)

        self.set_primary_text("Добавить")
        self.title_edit.setFocus()
        self.resize(560, 440)

    def save(self) -> bool:
        client_id = self.client_combo.selected_data()
        if client_id is None:
            return self.fail("Выберите клиента.", self.client_combo)
        title = self.title_edit.text().strip()
        if not title:
            return self.fail("Укажите название эскиза.", self.title_edit)
        description = self.description_edit.toPlainText().strip() or None
        self.sketch = self.catalog.create_sketch(
            CreateSketchCommand(
                client_id=int(client_id),
                title=title,
                description=description,
            )
        )
        return True

    def focus_for_error(self, error: AppError):
        if error.code == ErrorCode.FK_MISSING:
            return self.client_combo
        if error.code == ErrorCode.VALIDATION:
            if "Название" in error.message:
                return self.title_edit
        return None
