"""Платёж и возврат по записи."""

from __future__ import annotations

from PyQt6.QtCore import Qt
from PyQt6.QtWidgets import QLabel, QPlainTextEdit

from arm_salon.domain.commands import AddPaymentCommand, RefundCommand
from arm_salon.domain.errors import AppError, ErrorCode
from arm_salon.domain.formatting import format_money
from arm_salon.domain.models import Payment, RecordCard
from arm_salon.services.record_service import RecordService
from arm_salon.ui.widgets.controls import DateTimeEdit, MoneyEdit
from arm_salon.ui.widgets.form import FormDialog


class PaymentDialog(FormDialog):
    def __init__(
        self,
        records: RecordService,
        card: RecordCard,
        *,
        kind: str = "payment",
        parent=None,
    ) -> None:
        is_refund = kind == "refund"
        super().__init__("Возврат по записи" if is_refund else "Платёж по записи", parent)
        self.setObjectName("paymentDialog")
        self.records = records
        self.card = card
        self.kind = kind
        self.payment: Payment | None = None

        summary = QLabel()
        summary.setObjectName("InfoText")
        summary.setWordWrap(True)
        summary.setTextFormat(Qt.TextFormat.PlainText)
        if is_refund:
            summary.setText(
                f"Запись №{card.record_id}.\n"
                f"Оплачено: {format_money(card.net_paid_kopecks)}.\n"
                f"Доступно к возврату: {format_money(max(card.net_paid_kopecks, 0))}."
            )
        else:
            summary.setText(
                f"Запись №{card.record_id}.\n"
                f"Стоимость: {format_money(card.price_kopecks)}. "
                f"Оплачено: {format_money(card.net_paid_kopecks)}.\n"
                f"Остаток: {format_money(card.remaining_kopecks)}."
            )
        self.body_layout.insertWidget(0, summary)

        self.amount_edit = MoneyEdit()
        self.amount_edit.setObjectName("amountEdit")
        self.amount_edit.setAccessibleName("Сумма")
        default_amount = card.net_paid_kopecks if is_refund else card.remaining_kopecks
        self.amount_edit.set_kopecks(max(default_amount, 0))

        self.paid_at_edit = DateTimeEdit()
        self.paid_at_edit.setObjectName("paidAtEdit")
        self.paid_at_edit.setAccessibleName("Дата операции")
        self.paid_at_edit.set_python_datetime(self.records.clock.now())

        self.comment_edit = QPlainTextEdit()
        self.comment_edit.setObjectName("commentEdit")
        self.comment_edit.setMaximumHeight(84)

        self.add_row("Сумма, ₽", self.amount_edit, required=True)
        self.add_row("Дата операции", self.paid_at_edit, required=True)
        self.add_row("Комментарий", self.comment_edit)

        self.set_primary_text("Вернуть" if is_refund else "Провести платёж")
        self.amount_edit.setFocus()
        self.amount_edit.selectAll()
        self.resize(560, 440)

    def save(self) -> bool:
        try:
            amount = self.amount_edit.kopecks()
        except AppError as exc:
            return self.fail(exc.message, self.amount_edit)
        if amount <= 0:
            return self.fail("Сумма должна быть больше нуля.", self.amount_edit)
        paid_at = self.paid_at_edit.iso_value()
        comment = self.comment_edit.toPlainText().strip() or None
        if self.kind == "refund":
            self.payment = self.records.refund(
                RefundCommand(
                    record_id=self.card.record_id,
                    amount_kopecks=amount,
                    paid_at=paid_at,
                    comment=comment,
                )
            )
        else:
            self.payment = self.records.add_payment(
                AddPaymentCommand(
                    record_id=self.card.record_id,
                    amount_kopecks=amount,
                    paid_at=paid_at,
                    comment=comment,
                )
            )
        return True

    def focus_for_error(self, error: AppError):
        if error.code in (
            ErrorCode.PAYMENT_LIMIT,
            ErrorCode.PAYMENT_FORBIDDEN,
        ):
            return self.amount_edit
        return None
