"""Форма мастера и его допусков к услугам."""

from __future__ import annotations

import logging

from PyQt6.QtCore import Qt
from PyQt6.QtWidgets import QCheckBox, QLabel, QLineEdit, QListWidget, QListWidgetItem

from arm_salon.domain.commands import (
    CreateMasterCommand,
    SetMasterServicesCommand,
    UpdateMasterCommand,
)
from arm_salon.domain.errors import AppError, ErrorCode
from arm_salon.domain.models import Master
from arm_salon.domain.phone import format_phone
from arm_salon.services.catalog_service import CatalogService
from arm_salon.ui.widgets.form import FormDialog

_LOG = logging.getLogger("arm_salon.ui")


class MasterDialog(FormDialog):
    def __init__(self, catalog: CatalogService, master: Master | None = None, parent=None) -> None:
        super().__init__("Редактирование мастера" if master else "Новый мастер", parent)
        self.setObjectName("masterDialog")
        self.catalog = catalog
        self.master = master
        self._original_master = master
        self._original_service_ids: tuple[int, ...] = ()

        self.last_name_edit = QLineEdit()
        self.last_name_edit.setObjectName("lastNameEdit")
        self.first_name_edit = QLineEdit()
        self.first_name_edit.setObjectName("firstNameEdit")
        self.middle_name_edit = QLineEdit()
        self.middle_name_edit.setObjectName("middleNameEdit")
        self.phone_edit = QLineEdit()
        self.phone_edit.setObjectName("phoneEdit")
        self.specialization_edit = QLineEdit()
        self.specialization_edit.setObjectName("specializationEdit")
        self.active_box = QCheckBox("Работает")
        self.active_box.setObjectName("isActiveCheck")
        self.active_box.setChecked(True)

        self.add_row("Фамилия", self.last_name_edit, required=True)
        self.add_row("Имя", self.first_name_edit, required=True)
        self.add_row("Отчество", self.middle_name_edit)
        self.add_row("Телефон", self.phone_edit, hint="Необязательно; формат +7 (999) 123-45-67")
        self.add_row("Специализация", self.specialization_edit)
        self.add_row("", self.active_box)

        self.add_section("Допуски к услугам")
        self.service_search = QLineEdit()
        self.service_search.setObjectName("masterServiceSearch")
        self.service_search.setAccessibleName("Поиск услуги")
        self.service_search.textChanged.connect(self._filter_services)
        search_caption = QLabel("Поиск услуги")
        search_caption.setObjectName("FieldLabel")
        search_caption.setBuddy(self.service_search)
        self.body_layout.addWidget(search_caption)
        self.body_layout.addWidget(self.service_search)

        self.services_list = QListWidget()
        self.services_list.setObjectName("masterServicesList")
        self.services_list.setMaximumHeight(190)
        self.services_list.setAlternatingRowColors(True)
        self.body_layout.addWidget(self.services_list)

        current_service_ids: set[int] = set()
        if master is not None:
            self.last_name_edit.setText(master.last_name)
            self.first_name_edit.setText(master.first_name)
            self.middle_name_edit.setText(master.middle_name or "")
            self.phone_edit.setText(master.phone or "")
            self.specialization_edit.setText(master.specialization or "")
            self.active_box.setChecked(bool(master.is_active))
            current_service_ids = set(catalog.list_master_services(master.id))
            self._original_service_ids = tuple(sorted(current_service_ids))

        for service in catalog.list_services():
            item = QListWidgetItem(service.name)
            item.setData(Qt.ItemDataRole.UserRole, service.id)
            item.setFlags(item.flags() | Qt.ItemFlag.ItemIsUserCheckable)
            item.setCheckState(
                Qt.CheckState.Checked
                if service.id in current_service_ids
                else Qt.CheckState.Unchecked
            )
            if not service.is_active:
                item.setToolTip("Услуга неактивна")
            self.services_list.addItem(item)

        self.set_primary_text("Сохранить" if master else "Добавить")
        self.last_name_edit.setFocus()
        self.resize(560, 620)

    def _filter_services(self, text: str) -> None:
        needle = text.strip().casefold()
        for index in range(self.services_list.count()):
            item = self.services_list.item(index)
            item.setHidden(bool(needle) and needle not in item.text().casefold())

    def _selected_service_ids(self) -> tuple[int, ...]:
        result: list[int] = []
        for index in range(self.services_list.count()):
            item = self.services_list.item(index)
            if item.checkState() == Qt.CheckState.Checked:
                result.append(int(item.data(Qt.ItemDataRole.UserRole)))
        return tuple(result)

    def save(self) -> bool:
        last_name = self.last_name_edit.text().strip()
        first_name = self.first_name_edit.text().strip()
        if not last_name:
            return self.fail("Укажите фамилию.", self.last_name_edit)
        if not first_name:
            return self.fail("Укажите имя.", self.first_name_edit)

        phone_raw = self.phone_edit.text().strip()
        phone: str | None = None
        if phone_raw:
            try:
                phone = format_phone(phone_raw)
            except AppError as exc:
                return self.fail(exc.message, self.phone_edit)

        middle_name = self.middle_name_edit.text().strip() or None
        specialization = self.specialization_edit.text().strip() or None
        is_active = self.active_box.isChecked()
        created = False

        try:
            if self.master is None:
                self.master = self.catalog.create_master(
                    CreateMasterCommand(
                        last_name=last_name,
                        first_name=first_name,
                        middle_name=middle_name,
                        phone=phone,
                        specialization=specialization,
                        is_active=is_active,
                    )
                )
                created = True
            else:
                self.master = self.catalog.update_master(
                    UpdateMasterCommand(
                        master_id=self.master.id,
                        last_name=last_name,
                        first_name=first_name,
                        middle_name=middle_name,
                        phone=phone,
                        specialization=specialization,
                        is_active=is_active,
                    )
                )
            self.catalog.set_master_services(
                SetMasterServicesCommand(self.master.id, self._selected_service_ids())
            )
        except AppError:
            self._compensate(created)
            raise
        except Exception:
            self._compensate(created)
            raise
        return True

    def _compensate(self, created: bool) -> None:
        """Откатывает уже сохранённые поля, если допуски сохранить не удалось."""

        if not created and self._original_master is None:
            return
        try:
            if created and self.master is not None:
                self.catalog.delete_master(self.master.id)
                self.master = None
                return
            original = self._original_master
            if original is not None:
                self.catalog.update_master(
                    UpdateMasterCommand(
                        master_id=original.id,
                        last_name=original.last_name,
                        first_name=original.first_name,
                        middle_name=original.middle_name,
                        phone=original.phone,
                        specialization=original.specialization,
                        is_active=bool(original.is_active),
                    )
                )
                self.catalog.set_master_services(
                    SetMasterServicesCommand(original.id, self._original_service_ids)
                )
                self.master = original
        except Exception:  # noqa: BLE001 - компенсация не должна скрывать исходную ошибку
            _LOG.exception("Не удалось полностью откатить сохранение мастера")

    def focus_for_error(self, error: AppError):
        if error.code in (ErrorCode.DUPLICATE_MASTER_SERVICE, ErrorCode.FK_MISSING):
            return self.services_list
        if error.code == ErrorCode.VALIDATION:
            if "Телефон" in error.message:
                return self.phone_edit
            if "Фамилия" in error.message:
                return self.last_name_edit
            if "Имя" in error.message:
                return self.first_name_edit
        return None
