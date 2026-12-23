"""Ошибки приложения и их коды (A4 §4).

Коды стабильны и предназначены для UI/тестов; текст сообщения — русский,
ориентирован на пользователя.
"""

from __future__ import annotations

from typing import Any


class ErrorCode:
    VALIDATION = "VALIDATION"
    NOT_FOUND = "NOT_FOUND"
    DUPLICATE_PHONE = "DUPLICATE_PHONE"
    DUPLICATE_SERVICE = "DUPLICATE_SERVICE"
    DUPLICATE_MATERIAL = "DUPLICATE_MATERIAL"
    DUPLICATE_MASTER_SERVICE = "DUPLICATE_MASTER_SERVICE"
    FK_MISSING = "FK_MISSING"
    CONSTRAINT = "CONSTRAINT"
    MASTER_NOT_ALLOWED = "MASTER_NOT_ALLOWED"
    TIME_OVERLAP = "TIME_OVERLAP"
    PLANNED_IN_PAST = "PLANNED_IN_PAST"
    INVALID_TRANSITION = "INVALID_TRANSITION"
    STALE_STATE = "STALE_STATE"
    PAYMENT_LIMIT = "PAYMENT_LIMIT"
    REFUND_REQUIRED = "REFUND_REQUIRED"
    PAYMENT_FORBIDDEN = "PAYMENT_FORBIDDEN"
    STOCK_SHORTAGE = "STOCK_SHORTAGE"
    HAS_RELATIONS = "HAS_RELATIONS"
    RECORD_NOT_DELETABLE = "RECORD_NOT_DELETABLE"
    DB_UNAVAILABLE = "DB_UNAVAILABLE"
    INVALID_ACTUAL_TIME = "INVALID_ACTUAL_TIME"
    REPORT_PERIOD_INVALID = "REPORT_PERIOD_INVALID"


class AppError(Exception):
    """Прикладная ошибка с машинным кодом.

    ``details`` содержит структурированные данные (например, количество
    связанных строк), которые UI может показать пользователю.
    """

    def __init__(self, code: str, message: str, details: dict[str, Any] | None = None) -> None:
        self.code = code
        self.message = message
        self.details = details or {}
        super().__init__(message)

    def __str__(self) -> str:
        return self.message

    def __repr__(self) -> str:  # pragma: no cover - отладочное представление
        return f"AppError(code={self.code!r}, message={self.message!r})"


def validation_error(message: str, **details: Any) -> AppError:
    return AppError(ErrorCode.VALIDATION, message, details or None)


def not_found_message(entity: str, entity_id: int) -> str:
    return f"{entity} с идентификатором {entity_id} не найдена."
