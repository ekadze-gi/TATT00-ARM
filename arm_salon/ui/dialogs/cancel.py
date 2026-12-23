"""Отмена записи, при необходимости — с возвратом."""

from __future__ import annotations

from PyQt6.QtCore import Qt
from PyQt6.QtWidgets import QCheckBox, QLabel, QPlainTextEdit

from arm_salon.domain.commands import CancelRecordCommand
from arm_salon.domain.errors import AppError, ErrorCode
from arm_salon.domain.formatting import format_money
from arm_salon.domain.models import RecordCard
from arm_salon.services.record_service import RecordService
from arm_salon.ui.widgets.form import FormDialog


class CancelDialog(FormDialog):
    def __init__(self, records: RecordService, card: RecordCard, parent=None) -> None:
        super().__init__("Отмена записи", parent)
        self.setObjectName("cancelDialog")
        self.records = records
        self.card = card
        self.result_card: RecordCard | None = None
        self._paid = max(card.net_paid_kopecks, 0)

        summary = QLabel()
        summary.setObjectName("InfoText")
        summary.setWordWrap(True)
        summary.setTextFormat(Qt.TextFormat.PlainText)
        summary.setText(
            f"Запись №{card.record_id}: {card.client_full_name}, {card.service_name}.\n"
            f"Статус: {card.status}. Оплачено: {format_money(self._paid)}."
        )
        self.body_layout.insertWidget(0, summary)

        self.comment_edit = QPlainTextEdit()
        self.comment_edit.setObjectName("commentEdit")
        self.comment_edit.setMaximumHeight(90)
        self.add_row("Причина отмены", self.comment_edit)

        self.refund_box = QCheckBox(
            f"Подтверждаю возврат {format_money(self._paid)}"
        )
        self.refund_box.setObjectName("confirmRefundCheck")
        self.refund_box.setVisible(self._paid > 0)
        self.body_layout.addWidget(self.refund_box)

        self.set_primary_text("Отменить запись")
        if self._paid > 0:
            self.refund_box.setFocus()
        else:
            self.comment_edit.setFocus()
        self.resize(540, 420)

    def save(self) -> bool:
        if self._paid > 0 and not self.refund_box.isChecked():
            return self.fail(
                "Для отмены записи с оплатой нужно подтвердить возврат.",
                self.refund_box,
            )
        self.result_card = self.records.cancel(
            CancelRecordCommand(
                record_id=self.card.record_id,
                expected_status=self.card.status,
                confirm_refund=self.refund_box.isChecked(),
                comment=self.comment_edit.toPlainText().strip() or None,
            )
        )
        return True

    def focus_for_error(self, error: AppError):
        if error.code == ErrorCode.REFUND_REQUIRED:
            return self.refund_box
        return self.comment_edit
