"""Создание и редактирование записи."""

from __future__ import annotations

from datetime import datetime, timedelta

from PyQt6.QtCore import Qt
from PyQt6.QtWidgets import QLabel, QPlainTextEdit

from arm_salon.domain.commands import CreateRecordCommand, UpdateRecordCommand
from arm_salon.domain.dates import add_minutes, format_datetime
from arm_salon.domain.errors import AppError, ErrorCode
from arm_salon.domain.formatting import format_money
from arm_salon.domain.models import RecordCard, Service
from arm_salon.services.catalog_service import CatalogService
from arm_salon.services.record_service import RecordService
from arm_salon.ui.widgets.controls import DateTimeEdit, SearchableComboBox
from arm_salon.ui.widgets.form import FormDialog


class RecordFormDialog(FormDialog):
    def __init__(
        self,
        catalog: CatalogService,
        records: RecordService,
        record: RecordCard | None = None,
        parent=None,
    ) -> None:
        super().__init__("Редактирование записи" if record else "Новая запись", parent)
        self.setObjectName("recordFormDialog")
        self.catalog = catalog
        self.records = records
        self.record = record
        self.card: RecordCard | None = None
        self._services: dict[int, Service] = {
            service.id: service for service in catalog.list_services()
        }

        self.client_combo = SearchableComboBox()
        self.client_combo.setObjectName("clientCombo")
        self.client_combo.setAccessibleName("Клиент")
        self.client_combo.set_items(
            [(item.full_name, item.client_id) for item in catalog.list_clients()],
            placeholder="Выберите клиента",
        )

        self.service_combo = SearchableComboBox()
        self.service_combo.setObjectName("serviceCombo")
        self.service_combo.setAccessibleName("Услуга")
        service_items = []
        for service in self._services.values():
            if record is None and not service.is_active:
                continue
            text = service.name if service.is_active else f"{service.name} — неактивна"
            service_items.append((text, service.id))
        self.service_combo.set_items(service_items, placeholder="Выберите услугу")

        self.master_combo = SearchableComboBox()
        self.master_combo.setObjectName("masterCombo")
        self.master_combo.setAccessibleName("Мастер")
        self.master_combo.set_items([], placeholder="Сначала выберите услугу")
        self.master_combo.setEnabled(False)

        self.start_edit = DateTimeEdit()
        self.start_edit.setObjectName("plannedStartEdit")
        self.start_edit.setAccessibleName("Плановое начало")

        self.comment_edit = QPlainTextEdit()
        self.comment_edit.setObjectName("commentEdit")
        self.comment_edit.setMaximumHeight(84)

        self.add_row("Клиент", self.client_combo, required=True)
        self.add_row("Услуга", self.service_combo, required=True)
        self.add_row("Мастер", self.master_combo, required=True)
        self.add_row("Плановое начало", self.start_edit, required=True)
        self.add_row("Комментарий", self.comment_edit)

        self.master_hint = QLabel()
        self.master_hint.setObjectName("HintText")
        self.master_hint.setWordWrap(True)
        self.master_hint.setVisible(False)
        self.body_layout.addWidget(self.master_hint)

        self.summary_label = QLabel()
        self.summary_label.setObjectName("InfoText")
        self.summary_label.setWordWrap(True)
        self.body_layout.addWidget(self.summary_label)

        self.service_combo.currentIndexChanged.connect(self._on_service_changed)
        if self.service_combo.lineEdit() is not None:
            self.service_combo.lineEdit().editingFinished.connect(self._on_service_changed)
        self.start_edit.dateTimeChanged.connect(self._update_summary)

        if record is None:
            self.start_edit.set_python_datetime(self._default_start())
            self._update_summary()
        else:
            self.client_combo.select_data(record.client_id)
            self.service_combo.select_data(record.service_id)
            self.start_edit.set_iso(record.planned_start)
            self.comment_edit.setPlainText(record.comment or "")
            self._on_service_changed(preselect_master=record.master_id)

        self.set_primary_text("Сохранить" if record else "Создать")
        self.resize(600, 620)
        if record is None:
            self.client_combo.setFocus()
        else:
            self.start_edit.setFocus()

    def _default_start(self) -> datetime:
        now = self.records.clock.now().replace(second=0, microsecond=0)
        minute = (now.minute // 15 + 1) * 15
        if minute >= 60:
            return now.replace(minute=0, second=0, microsecond=0) + timedelta(hours=1)
        return now.replace(minute=minute)

    def _selected_service(self) -> Service | None:
        service_id = self.service_combo.selected_data()
        if service_id is None:
            return None
        return self._services.get(int(service_id))

    def _on_service_changed(self, _index: int = -1, preselect_master: int | None = None) -> None:
        service = self._selected_service()
        if service is None:
            self.master_combo.set_items([], placeholder="Сначала выберите услугу")
            self.master_combo.setEnabled(False)
            self.master_hint.setVisible(False)
            self._update_summary()
            return

        allowed = self.catalog.list_allowed_masters(service.id)
        items = [(row["master_name"], int(row["master_id"])) for row in allowed]
        self.master_combo.setEnabled(True)
        self.master_combo.set_items(items, placeholder="Выберите мастера")
        if not items:
            self.master_hint.setText("К выбранной услуге нет допущенных мастеров.")
            self.master_hint.setVisible(True)
        else:
            self.master_hint.setVisible(False)
        if preselect_master is not None:
            self.master_combo.select_data(preselect_master)
        self._update_summary()

    def _update_summary(self, *_args) -> None:
        service = self._selected_service()
        if service is None:
            self.summary_label.setText(
                "Выберите услугу, чтобы увидеть стоимость и длительность."
            )
            return
        if self.record is not None and service.id == self.record.service_id:
            price = self.record.price_kopecks
            duration = self.record.duration_minutes
            snapshot = " (снимок записи)"
        else:
            price = service.price_kopecks
            duration = service.duration_minutes
            snapshot = ""
        try:
            end = format_datetime(add_minutes(self.start_edit.iso_value(), duration))
        except AppError:
            end = "—"
        self.summary_label.setText(
            f"Стоимость: {format_money(price)}{snapshot}. Длительность: {duration} мин.\n"
            f"Окончание: {end}."
        )

    def save(self) -> bool:
        client_id = self.client_combo.selected_data()
        if client_id is None:
            return self.fail("Выберите клиента.", self.client_combo)
        service_id = self.service_combo.selected_data()
        if service_id is None:
            return self.fail("Выберите услугу.", self.service_combo)
        master_id = self.master_combo.selected_data()
        if master_id is None:
            if self.master_combo.count() <= 1:
                return self.fail(
                    "К выбранной услуге нет допущенных мастеров.",
                    self.service_combo,
                )
            return self.fail("Выберите мастера.", self.master_combo)

        planned_start = self.start_edit.iso_value()
        comment = self.comment_edit.toPlainText().strip() or None
        if self.record is None:
            self.card = self.records.create(
                CreateRecordCommand(
                    client_id=int(client_id),
                    master_id=int(master_id),
                    service_id=int(service_id),
                    planned_start=planned_start,
                    comment=comment,
                )
            )
        else:
            self.card = self.records.update(
                UpdateRecordCommand(
                    record_id=self.record.record_id,
                    expected_status=self.record.status,
                    client_id=int(client_id),
                    master_id=int(master_id),
                    service_id=int(service_id),
                    planned_start=planned_start,
                    comment=comment,
                )
            )
        return True

    def focus_for_error(self, error: AppError):
        if error.code == ErrorCode.MASTER_NOT_ALLOWED:
            return self.master_combo
        if error.code in (ErrorCode.TIME_OVERLAP, ErrorCode.PLANNED_IN_PAST):
            return self.start_edit
        if error.code == ErrorCode.FK_MISSING:
            if "Клиент" in error.message:
                return self.client_combo
            if "Мастер" in error.message:
                return self.master_combo
            if "Услуга" in error.message:
                return self.service_combo
        if error.code == ErrorCode.VALIDATION:
            if "Клиент" in error.message:
                return self.client_combo
            if "Мастер" in error.message:
                return self.master_combo
            if "Услуг" in error.message:
                return self.service_combo
            if "дата" in error.message.lower():
                return self.start_edit
        return None
