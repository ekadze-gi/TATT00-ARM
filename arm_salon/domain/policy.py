"""Бизнес-правила статусов, времени и оплат (A4 §5)."""

from __future__ import annotations

from datetime import datetime

from .dates import add_minutes, parse_iso
from .enums import RecordStatus
from .errors import AppError, ErrorCode, validation_error

PLANNED = RecordStatus.PLANNED.value
CONFIRMED = RecordStatus.CONFIRMED.value
IN_PROGRESS = RecordStatus.IN_PROGRESS.value
COMPLETED = RecordStatus.COMPLETED.value
CANCELLED = RecordStatus.CANCELLED.value
NO_SHOW = RecordStatus.NO_SHOW.value

ALL_STATUSES: tuple[str, ...] = (
    PLANNED,
    CONFIRMED,
    IN_PROGRESS,
    COMPLETED,
    CANCELLED,
    NO_SHOW,
)

TERMINAL_STATUSES: frozenset[str] = frozenset({COMPLETED, CANCELLED, NO_SHOW})
ACTIVE_STATUSES: frozenset[str] = frozenset({PLANNED, CONFIRMED, IN_PROGRESS})

# Таблица переходов A4 §5 (срез 1).
ALLOWED_TRANSITIONS: dict[str, frozenset[str]] = {
    PLANNED: frozenset({CONFIRMED, CANCELLED}),
    CONFIRMED: frozenset({IN_PROGRESS, CANCELLED, NO_SHOW}),
    IN_PROGRESS: frozenset({COMPLETED}),
    COMPLETED: frozenset(),
    CANCELLED: frozenset(),
    NO_SHOW: frozenset(),
}

EDITABLE_STATUSES: frozenset[str] = frozenset({PLANNED, CONFIRMED})
PAYABLE_STATUSES: frozenset[str] = frozenset({PLANNED, CONFIRMED, IN_PROGRESS, COMPLETED})
REFUNDABLE_STATUSES: frozenset[str] = frozenset({CANCELLED})


def normalize_status(value: str | RecordStatus) -> str:
    if isinstance(value, RecordStatus):
        return value.value
    if not isinstance(value, str):
        raise validation_error("Статус записи должен быть строкой.")
    if value not in ALL_STATUSES:
        raise validation_error(f"Неизвестный статус записи: {value!r}.")
    return value


def assert_transition(from_status: str | RecordStatus, to_status: str | RecordStatus) -> None:
    source = normalize_status(from_status)
    target = normalize_status(to_status)
    if target not in ALLOWED_TRANSITIONS[source]:
        raise AppError(
            ErrorCode.INVALID_TRANSITION,
            f"Недопустимый переход статуса: «{source}» → «{target}».",
            {"from_status": source, "to_status": target},
        )


def is_terminal(status: str | RecordStatus) -> bool:
    return normalize_status(status) in TERMINAL_STATUSES


def planned_end_iso(planned_start: str, duration_minutes: int) -> str:
    if not isinstance(duration_minutes, int) or isinstance(duration_minutes, bool):
        raise validation_error("Длительность должна быть целым числом минут.")
    if duration_minutes <= 0:
        raise validation_error("Длительность должна быть больше нуля.")
    return add_minutes(planned_start, duration_minutes)


def intervals_overlap(
    first_start: str, first_end: str, second_start: str, second_end: str
) -> bool:
    """Пересечение полуинтервалов [начало, окончание).

    Стык ``конец == начало`` пересечением не считается.
    """

    parse_iso(first_start)
    parse_iso(first_end)
    parse_iso(second_start)
    parse_iso(second_end)
    if first_end <= first_start or second_end <= second_start:
        raise validation_error("Окончание интервала должно быть позже начала.")
    return first_start < second_end and second_start < first_end


def planned_in_past(planned_start: str, now: datetime) -> bool:
    moment = parse_iso(planned_start)
    reference = now.replace(microsecond=0) if isinstance(now, datetime) else parse_iso(now)
    return moment < reference


def net_paid_kopecks(payments_kopecks: int, refunds_kopecks: int) -> int:
    return payments_kopecks - refunds_kopecks


def remaining_to_pay(price_kopecks: int, paid_kopecks: int) -> int:
    remaining = price_kopecks - paid_kopecks
    return remaining if remaining > 0 else 0
