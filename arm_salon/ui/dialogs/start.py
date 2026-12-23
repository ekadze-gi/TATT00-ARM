"""Начало работы по записи."""

from __future__ import annotations

from PyQt6.QtCore import Qt
from PyQt6.QtWidgets import QLabel, QPlainTextEdit

from arm_salon.domain.commands import StartRecordCommand
from arm_salon.domain.errors import AppError
from arm_salon.domain.formatting import format_datetime, format_money
from arm_salon.domain.models import RecordCard
from arm_salon.services.record_service import RecordService
from arm_salon.ui.widgets.controls import DateTimeEdit
from arm_salon.ui.widgets.form import FormDialog


class StartDialog(FormDialog):
    def __init__(self, records: RecordService, card: RecordCard, parent=None) -> None:
        super().__init__("Начало работы", parent)
        self.setObjectName("startDialog")
        self.records = records
        self.card = card
        self.result_card: RecordCard | None = None

        summary = QLabel()
        summary.setObjectName("InfoText")
        summary.setWordWrap(True)
        summary.setTextFormat(Qt.TextFormat.PlainText)
        summary.setText(
            f"Запись №{card.record_id}: {card.client_full_name}, {card.service_name}.\n"
            f"План: {format_datetime(card.planned_start)} — {format_datetime(card.planned_end)}.\n"
            f"Стоимость: {format_money(card.price_kopecks)}."
        )
        self.body_layout.insertWidget(0, summary)

        self.actual_start_edit = DateTimeEdit()
        self.actual_start_edit.setObjectName("actualStartEdit")
        self.actual_start_edit.setAccessibleName("Фактическое начало")
        self.actual_start_edit.set_python_datetime(
            self.records.clock.now().replace(second=0, microsecond=0)
        )
        self.comment_edit = QPlainTextEdit()
        self.comment_edit.setObjectName("commentEdit")
        self.comment_edit.setMaximumHeight(84)

        self.add_row("Фактическое начало", self.actual_start_edit, required=True)
        self.add_row("Комментарий", self.comment_edit)

        self.set_primary_text("Начать работу")
        self.actual_start_edit.setFocus()
        self.resize(540, 400)

    def save(self) -> bool:
        self.result_card = self.records.start(
            StartRecordCommand(
                record_id=self.card.record_id,
                expected_status=self.card.status,
                actual_start=self.actual_start_edit.iso_value(),
                comment=self.comment_edit.toPlainText().strip() or None,
            )
        )
        return True

    def focus_for_error(self, error: AppError):
        return self.actual_start_edit
