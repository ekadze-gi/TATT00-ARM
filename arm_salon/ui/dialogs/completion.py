"""Завершение записи с расходом материалов."""

from __future__ import annotations

from PyQt6.QtCore import QDateTime, Qt, pyqtSignal
from PyQt6.QtWidgets import (
    QFrame,
    QHBoxLayout,
    QLabel,
    QPushButton,
    QSizePolicy,
    QVBoxLayout,
    QWidget,
)

from arm_salon.domain.commands import CompleteRecordCommand, MaterialUsage
from arm_salon.domain.dates import parse_iso
from arm_salon.domain.errors import AppError, ErrorCode
from arm_salon.domain.formatting import format_datetime, format_money
from arm_salon.domain.money import material_cost_kopecks
from arm_salon.domain.models import CompletionResult, Material, RecordCard
from arm_salon.services.catalog_service import CatalogService
from arm_salon.services.record_service import RecordService
from arm_salon.ui.widgets.common import NoticeLabel
from arm_salon.ui.widgets.controls import DateTimeEdit, QuantityEdit, SearchableComboBox
from arm_salon.ui.widgets.form import FormDialog


class MaterialRow(QFrame):
    changed = pyqtSignal()
    removed = pyqtSignal(object)

    def __init__(self, materials: dict[int, Material], parent=None) -> None:
        super().__init__(parent)
        self.setObjectName("Card")
        self._materials = materials
        layout = QHBoxLayout(self)
        layout.setContentsMargins(10, 8, 10, 8)
        layout.setSpacing(8)

        self.material_combo = SearchableComboBox()
        self.material_combo.setObjectName("materialPicker")
        self.material_combo.setAccessibleName("Материал")
        self.material_combo.set_items(
            [
                (f"{material.name} ({material.unit})", material.id)
                for material in materials.values()
            ],
            placeholder="Выберите материал",
        )
        self.material_combo.setMinimumWidth(230)
        self.quantity_edit = QuantityEdit()
        self.quantity_edit.setObjectName("quantityEdit")
        self.quantity_edit.setAccessibleName("Количество материала")
        self.quantity_edit.set_thousandths(1000)
        self.quantity_edit.setMaximumWidth(90)
        self.cost_label = QLabel("0,00 ₽")
        self.cost_label.setObjectName("ValueText")
        self.cost_label.setMinimumWidth(90)
        remove_button = QPushButton("Убрать")
        remove_button.setObjectName("DangerAction")
        remove_button.clicked.connect(lambda: self.removed.emit(self))

        layout.addWidget(self.material_combo, 1)
        layout.addWidget(self.quantity_edit)
        layout.addWidget(self.cost_label)
        layout.addWidget(remove_button)

        self.material_combo.editTextChanged.connect(self._on_changed)
        self.material_combo.currentIndexChanged.connect(self._on_changed)
        self.quantity_edit.textChanged.connect(self._on_changed)
        self._update_cost()

    def _on_changed(self, *_args) -> None:
        self._update_cost()
        self.changed.emit()

    def selected_material(self) -> Material | None:
        material_id = self.material_combo.selected_data()
        if material_id is not None:
            return self._materials.get(int(material_id))
        text = self.material_combo.currentText().strip().casefold().replace("ё", "е")
        if not text:
            return None
        for material in self._materials.values():
            name = material.name.casefold().replace("ё", "е")
            label = f"{material.name} ({material.unit})".casefold().replace("ё", "е")
            if text in (name, label):
                return material
        return None

    def quantity_thousandths(self) -> int | None:
        try:
            return self.quantity_edit.thousandths()
        except AppError:
            return None

    def _update_cost(self) -> None:
        material = self.selected_material()
        quantity = self.quantity_thousandths()
        if material is None or quantity is None or quantity <= 0:
            self.cost_label.setText("0,00 ₽")
            return
        self.cost_label.setText(
            format_money(material_cost_kopecks(quantity, material.cost_per_unit_kopecks))
        )

    def focus(self) -> None:
        self.material_combo.setFocus()


class CompletionDialog(FormDialog):
    def __init__(
        self,
        catalog: CatalogService,
        records: RecordService,
        card: RecordCard,
        parent=None,
    ) -> None:
        super().__init__("Завершение записи", parent)
        self.setObjectName("completionDialog")
        self.catalog = catalog
        self.records = records
        self.card = card
        self.completion_result: CompletionResult | None = None
        materials = catalog.list_materials(only_active=True)
        self._materials: dict[int, Material] = {material.id: material for material in materials}
        self._rows: list[MaterialRow] = []

        summary = QLabel()
        summary.setObjectName("InfoText")
        summary.setWordWrap(True)
        summary.setTextFormat(Qt.TextFormat.PlainText)
        summary.setText(
            f"Запись №{card.record_id}: {card.client_full_name}, {card.service_name}.\n"
            f"Фактическое начало: {format_datetime(card.actual_start)}. "
            f"Стоимость: {format_money(card.price_kopecks)}."
        )
        self.body_layout.insertWidget(0, summary)

        self.actual_end_edit = DateTimeEdit()
        self.actual_end_edit.setObjectName("actualEndEdit")
        self.actual_end_edit.setAccessibleName("Фактическое окончание")
        self.actual_end_edit.set_python_datetime(
            self.records.clock.now().replace(second=0, microsecond=0)
        )
        if card.actual_start:
            self.actual_end_edit.setMinimumDateTime(QDateTime(parse_iso(card.actual_start)))
        self.add_row("Фактическое окончание", self.actual_end_edit, required=True)

        self.add_section("Материалы")
        self.materials_hint = NoticeLabel("InfoText")
        self.materials_hint.show_message("Материалы не добавлены.")
        self.body_layout.addWidget(self.materials_hint)

        self.materials_header = QWidget()
        header_layout = QHBoxLayout(self.materials_header)
        header_layout.setContentsMargins(10, 0, 10, 0)
        header_layout.setSpacing(8)
        material_caption = QLabel("Материал")
        material_caption.setObjectName("FieldLabel")
        quantity_caption = QLabel("Количество")
        quantity_caption.setObjectName("FieldLabel")
        quantity_caption.setMinimumWidth(90)
        cost_caption = QLabel("Стоимость")
        cost_caption.setObjectName("FieldLabel")
        cost_caption.setMinimumWidth(90)
        header_layout.addWidget(material_caption, 1)
        header_layout.addWidget(quantity_caption)
        header_layout.addWidget(cost_caption)
        header_layout.addSpacing(70)
        self.materials_header.setVisible(False)
        self.body_layout.addWidget(self.materials_header)

        self.rows_widget = QWidget()
        self.rows_widget.setSizePolicy(
            QSizePolicy.Policy.Preferred,
            QSizePolicy.Policy.Maximum,
        )
        self.rows_layout = QVBoxLayout(self.rows_widget)
        self.rows_layout.setContentsMargins(0, 0, 0, 0)
        self.rows_layout.setSpacing(6)
        self.body_layout.addWidget(self.rows_widget)

        add_row = QPushButton("Добавить материал")
        add_row.setObjectName("addMaterialAction")
        add_row.clicked.connect(self._add_row)
        add_row.setEnabled(bool(self._materials))
        self.body_layout.addWidget(add_row, 0)
        if not self._materials:
            self.materials_hint.show_message("Нет доступных материалов.")

        self.total_label = QLabel("Итого по материалам: 0,00 ₽")
        self.total_label.setObjectName("TotalsText")
        self.body_layout.addWidget(self.total_label)

        self.set_primary_text("Завершить запись")
        self.actual_end_edit.setFocus()
        self.resize(720, 620)

    def _add_row(self) -> None:
        row = MaterialRow(self._materials)
        row.changed.connect(self._update_total)
        row.removed.connect(self._remove_row)
        self._rows.append(row)
        self.rows_layout.addWidget(row)
        row.material_combo.setFocus()
        self.materials_hint.setVisible(False)
        self.materials_header.setVisible(True)
        self._update_total()

    def _remove_row(self, row: MaterialRow) -> None:
        if row in self._rows:
            self._rows.remove(row)
        row.setParent(None)
        row.deleteLater()
        if not self._rows:
            self.materials_hint.show_message("Материалы не добавлены.")
            self.materials_header.setVisible(False)
        self._update_total()

    def _update_total(self) -> None:
        total = 0
        for row in self._rows:
            material = row.selected_material()
            quantity = row.quantity_thousandths()
            if material is None or quantity is None or quantity <= 0:
                continue
            total += material_cost_kopecks(quantity, material.cost_per_unit_kopecks)
        self.total_label.setText(f"Итого по материалам: {format_money(total)}")

    def _first_incomplete_row(self) -> MaterialRow | None:
        for row in self._rows:
            if row.selected_material() is None:
                return row
        return None

    def save(self) -> bool:
        actual_end = self.actual_end_edit.iso_value()
        if self.card.actual_start is not None and actual_end <= self.card.actual_start:
            return self.fail(
                "Фактическое окончание должно быть позже фактического начала.",
                self.actual_end_edit,
            )

        usages: list[MaterialUsage] = []
        seen: set[int] = set()
        for row in self._rows:
            material = row.selected_material()
            if material is None:
                return self.fail("Выберите материал или уберите пустую строку.", row.material_combo)
            quantity = row.quantity_thousandths()
            if quantity is None:
                return self.fail("Укажите количество материала.", row.quantity_edit)
            if quantity <= 0:
                return self.fail("Количество материала должно быть больше нуля.", row.quantity_edit)
            if material.id in seen:
                return self.fail(
                    f"Материал «{material.name}» указан более одного раза.",
                    row.material_combo,
                )
            seen.add(material.id)
            usages.append(MaterialUsage(material.id, quantity))

        self.completion_result = self.records.complete(
            CompleteRecordCommand(
                record_id=self.card.record_id,
                expected_status=self.card.status,
                actual_end=actual_end,
                materials=tuple(usages),
                comment=None,
            )
        )
        return True

    def focus_for_error(self, error: AppError):
        if error.code == ErrorCode.INVALID_ACTUAL_TIME:
            return self.actual_end_edit
        if error.code in (ErrorCode.STOCK_SHORTAGE, ErrorCode.FK_MISSING):
            material_id = error.details.get("material_id")
            if material_id is not None:
                for row in self._rows:
                    material = row.selected_material()
                    if material is not None and material.id == material_id:
                        return row.material_combo
            return self._first_incomplete_row()
        return None
