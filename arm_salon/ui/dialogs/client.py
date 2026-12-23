"""Форма клиента."""

from __future__ import annotations

from PyQt6.QtWidgets import QLineEdit, QPlainTextEdit

from arm_salon.domain.commands import CreateClientCommand, UpdateClientCommand
from arm_salon.domain.errors import AppError, ErrorCode
from arm_salon.domain.models import Client
from arm_salon.domain.phone import format_phone
from arm_salon.services.catalog_service import CatalogService
from arm_salon.ui.widgets.form import FormDialog


class ClientDialog(FormDialog):
    def __init__(self, catalog: CatalogService, client: Client | None = None, parent=None) -> None:
        super().__init__("Редактирование клиента" if client else "Новый клиент", parent)
        self.setObjectName("clientDialog")
        self.catalog = catalog
        self.client = client

        self.last_name_edit = QLineEdit()
        self.last_name_edit.setObjectName("lastNameEdit")
        self.first_name_edit = QLineEdit()
        self.first_name_edit.setObjectName("firstNameEdit")
        self.middle_name_edit = QLineEdit()
        self.middle_name_edit.setObjectName("middleNameEdit")
        self.phone_edit = QLineEdit()
        self.phone_edit.setObjectName("phoneEdit")
        self.comment_edit = QPlainTextEdit()
        self.comment_edit.setObjectName("commentEdit")
        self.comment_edit.setMaximumHeight(84)

        self.add_row("Фамилия", self.last_name_edit, required=True)
        self.add_row("Имя", self.first_name_edit, required=True)
        self.add_row("Отчество", self.middle_name_edit)
        self.add_row("Телефон", self.phone_edit, required=True, hint="Формат: +7 (999) 123-45-67")
        self.add_row("Комментарий", self.comment_edit)

        if client is not None:
            self.last_name_edit.setText(client.last_name)
            self.first_name_edit.setText(client.first_name)
            self.middle_name_edit.setText(client.middle_name or "")
            self.phone_edit.setText(client.phone)
            self.comment_edit.setPlainText(client.comment or "")

        self.set_primary_text("Сохранить" if client else "Добавить")
        self.last_name_edit.setFocus()
        self.resize(560, 500)

    def save(self) -> bool:
        last_name = self.last_name_edit.text().strip()
        first_name = self.first_name_edit.text().strip()
        phone_raw = self.phone_edit.text().strip()
        if not last_name:
            return self.fail("Укажите фамилию.", self.last_name_edit)
        if not first_name:
            return self.fail("Укажите имя.", self.first_name_edit)
        if not phone_raw:
            return self.fail("Укажите телефон.", self.phone_edit)
        try:
            phone = format_phone(phone_raw)
        except AppError as exc:
            return self.fail(exc.message, self.phone_edit)

        middle_name = self.middle_name_edit.text().strip() or None
        comment = self.comment_edit.toPlainText().strip() or None
        if self.client is None:
            created = self.catalog.create_client(
                CreateClientCommand(
                    last_name=last_name,
                    first_name=first_name,
                    middle_name=middle_name,
                    phone=phone,
                    comment=comment,
                )
            )
            self.client = created
        else:
            updated = self.catalog.update_client(
                UpdateClientCommand(
                    client_id=self.client.id,
                    last_name=last_name,
                    first_name=first_name,
                    middle_name=middle_name,
                    phone=phone,
                    comment=comment,
                )
            )
            self.client = updated
        return True

    def focus_for_error(self, error: AppError):
        if error.code in (ErrorCode.DUPLICATE_PHONE, ErrorCode.FK_MISSING):
            return self.phone_edit
        if error.code == ErrorCode.VALIDATION:
            text = error.message
            if "Телефон" in text:
                return self.phone_edit
            if "Фамилия" in text:
                return self.last_name_edit
            if "Имя" in text:
                return self.first_name_edit
        return None
