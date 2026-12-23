"""Форма материала."""

from __future__ import annotations

from PyQt6.QtWidgets import QCheckBox, QLineEdit

from arm_salon.domain.commands import CreateMaterialCommand, UpdateMaterialCommand
from arm_salon.domain.errors import AppError, ErrorCode
from arm_salon.domain.models import Material
from arm_salon.services.catalog_service import CatalogService
from arm_salon.ui.widgets.controls import MoneyEdit, QuantityEdit
from arm_salon.ui.widgets.form import FormDialog


class MaterialDialog(FormDialog):
    def __init__(self, catalog: CatalogService, material: Material | None = None, parent=None) -> None:
        super().__init__("Редактирование материала" if material else "Новый материал", parent)
        self.setObjectName("materialDialog")
        self.catalog = catalog
        self.material = material

        self.name_edit = QLineEdit()
        self.name_edit.setObjectName("nameEdit")
        self.unit_edit = QLineEdit()
        self.unit_edit.setObjectName("unitEdit")
        self.stock_edit = QuantityEdit()
        self.stock_edit.setObjectName("stockEdit")
        self.cost_edit = MoneyEdit()
        self.cost_edit.setObjectName("costEdit")
        self.active_box = QCheckBox("Активен")
        self.active_box.setObjectName("isActiveCheck")
        self.active_box.setChecked(True)

        self.add_row("Название", self.name_edit, required=True)
        self.add_row("Единица измерения", self.unit_edit, required=True, hint="Например: мл, шт, м")
        self.add_row("Остаток", self.stock_edit)
        self.add_row("Цена за единицу, ₽", self.cost_edit)
        self.add_row("", self.active_box)

        self.stock_edit.set_thousandths(0)
        self.cost_edit.set_kopecks(0)
        if material is not None:
            self.name_edit.setText(material.name)
            self.unit_edit.setText(material.unit)
            self.stock_edit.set_thousandths(material.stock_thousandths)
            self.cost_edit.set_kopecks(material.cost_per_unit_kopecks)
            self.active_box.setChecked(bool(material.is_active))

        self.set_primary_text("Сохранить" if material else "Добавить")
        self.name_edit.setFocus()
        self.resize(560, 500)

    def save(self) -> bool:
        name = self.name_edit.text().strip()
        unit = self.unit_edit.text().strip()
        if not name:
            return self.fail("Укажите название материала.", self.name_edit)
        if not unit:
            return self.fail("Укажите единицу измерения.", self.unit_edit)
        try:
            stock = self.stock_edit.thousandths()
        except AppError as exc:
            return self.fail(exc.message, self.stock_edit)
        try:
            cost = self.cost_edit.kopecks()
        except AppError as exc:
            return self.fail(exc.message, self.cost_edit)
        if stock < 0:
            return self.fail("Остаток не может быть отрицательным.", self.stock_edit)
        if cost < 0:
            return self.fail("Цена материала не может быть отрицательной.", self.cost_edit)

        is_active = self.active_box.isChecked()
        if self.material is None:
            self.material = self.catalog.create_material(
                CreateMaterialCommand(
                    name=name,
                    unit=unit,
                    stock_thousandths=stock,
                    cost_per_unit_kopecks=cost,
                    is_active=is_active,
                )
            )
        else:
            self.material = self.catalog.update_material(
                UpdateMaterialCommand(
                    material_id=self.material.id,
                    name=name,
                    unit=unit,
                    stock_thousandths=stock,
                    cost_per_unit_kopecks=cost,
                    is_active=is_active,
                )
            )
        return True

    def focus_for_error(self, error: AppError):
        if error.code == ErrorCode.DUPLICATE_MATERIAL:
            return self.name_edit
        if error.code == ErrorCode.VALIDATION:
            if "Остаток" in error.message:
                return self.stock_edit
            if "Цена" in error.message or "копе" in error.message:
                return self.cost_edit
            if "Название" in error.message:
                return self.name_edit
            if "Единица" in error.message:
                return self.unit_edit
        return None
