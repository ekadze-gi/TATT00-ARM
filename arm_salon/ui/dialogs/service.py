"""Форма услуги."""

from __future__ import annotations

from PyQt6.QtWidgets import QCheckBox, QLineEdit, QPlainTextEdit, QSpinBox

from arm_salon.domain.commands import CreateServiceCommand, UpdateServiceCommand
from arm_salon.domain.errors import AppError, ErrorCode
from arm_salon.domain.models import Service
from arm_salon.services.catalog_service import CatalogService
from arm_salon.ui.widgets.controls import MoneyEdit
from arm_salon.ui.widgets.form import FormDialog


class ServiceDialog(FormDialog):
    def __init__(self, catalog: CatalogService, service: Service | None = None, parent=None) -> None:
        super().__init__("Редактирование услуги" if service else "Новая услуга", parent)
        self.setObjectName("serviceDialog")
        self.catalog = catalog
        self.service = service

        self.name_edit = QLineEdit()
        self.name_edit.setObjectName("nameEdit")
        self.price_edit = MoneyEdit()
        self.price_edit.setObjectName("priceEdit")
        self.duration_edit = QSpinBox()
        self.duration_edit.setObjectName("durationEdit")
        self.duration_edit.setRange(0, 1440)
        self.duration_edit.setValue(60)
        self.duration_edit.setSuffix(" мин")
        self.description_edit = QPlainTextEdit()
        self.description_edit.setObjectName("descriptionEdit")
        self.description_edit.setMaximumHeight(84)
        self.active_box = QCheckBox("Активна")
        self.active_box.setObjectName("isActiveCheck")
        self.active_box.setChecked(True)

        self.add_row("Название", self.name_edit, required=True)
        self.add_row("Цена, ₽", self.price_edit, required=True)
        self.add_row("Длительность", self.duration_edit, required=True)
        self.add_row("Описание", self.description_edit)
        self.add_row("", self.active_box)

        if service is not None:
            self.name_edit.setText(service.name)
            self.price_edit.set_kopecks(service.price_kopecks)
            self.duration_edit.setValue(service.duration_minutes)
            self.description_edit.setPlainText(service.description or "")
            self.active_box.setChecked(bool(service.is_active))

        self.set_primary_text("Сохранить" if service else "Добавить")
        self.name_edit.setFocus()
        self.resize(560, 520)

    def save(self) -> bool:
        name = self.name_edit.text().strip()
        if not name:
            return self.fail("Укажите название услуги.", self.name_edit)
        try:
            price = self.price_edit.kopecks()
        except AppError as exc:
            return self.fail(exc.message, self.price_edit)
        duration = self.duration_edit.value()
        if price <= 0:
            return self.fail("Цена услуги должна быть больше нуля.", self.price_edit)
        if duration <= 0:
            return self.fail("Длительность должна быть больше нуля.", self.duration_edit)
        description = self.description_edit.toPlainText().strip() or None
        is_active = self.active_box.isChecked()

        if self.service is None:
            self.service = self.catalog.create_service(
                CreateServiceCommand(
                    name=name,
                    price_kopecks=price,
                    duration_minutes=duration,
                    description=description,
                    is_active=is_active,
                )
            )
        else:
            self.service = self.catalog.update_service(
                UpdateServiceCommand(
                    service_id=self.service.id,
                    name=name,
                    price_kopecks=price,
                    duration_minutes=duration,
                    description=description,
                    is_active=is_active,
                )
            )
        return True

    def focus_for_error(self, error: AppError):
        if error.code == ErrorCode.DUPLICATE_SERVICE:
            return self.name_edit
        if error.code == ErrorCode.VALIDATION:
            if "Цена" in error.message or "копе" in error.message:
                return self.price_edit
            if "Длительность" in error.message:
                return self.duration_edit
            if "Название" in error.message:
                return self.name_edit
        return None
