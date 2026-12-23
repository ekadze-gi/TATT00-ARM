"""Перечисления предметной области."""

from __future__ import annotations

from enum import Enum


class RecordStatus(str, Enum):
    PLANNED = "Запланирована"
    CONFIRMED = "Подтверждена"
    IN_PROGRESS = "В работе"
    COMPLETED = "Завершена"
    CANCELLED = "Отменена"
    NO_SHOW = "Неявка"

    def __str__(self) -> str:  # удобно для сообщений и SQL-параметров
        return self.value


class PaymentKind(str, Enum):
    PAYMENT = "payment"
    REFUND = "refund"

    def __str__(self) -> str:
        return self.value


RECORD_STATUS_VALUES: tuple[str, ...] = tuple(status.value for status in RecordStatus)
PAYMENT_KIND_VALUES: tuple[str, ...] = tuple(kind.value for kind in PaymentKind)
