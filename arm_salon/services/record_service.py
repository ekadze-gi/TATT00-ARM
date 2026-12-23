"""Сервис записей: создание, переходы статусов, платежи, материалы, удаление.

Каждая операция записи выполняется в ``BEGIN IMMEDIATE``; чтение — без
транзакции записи. Снимок цены/длительности сохраняется в записи.
"""

from __future__ import annotations

from contextlib import closing
from pathlib import Path
from typing import Any, Iterable, Sequence

from arm_salon import config
from arm_salon.db.connection import open_db, transaction
from arm_salon.domain import policy
from arm_salon.domain.clock import Clock, SystemClock
from arm_salon.domain.commands import (
    AddPaymentCommand,
    CancelRecordCommand,
    CompleteRecordCommand,
    CreateRecordCommand,
    DeleteRecordCommand,
    MaterialUsage,
    NoShowRecordCommand,
    RefundCommand,
    StartRecordCommand,
    TransitionCommand,
    UpdateRecordCommand,
)
from arm_salon.domain.dates import to_iso
from arm_salon.domain.enums import PaymentKind
from arm_salon.domain.errors import AppError, ErrorCode
from arm_salon.domain.formatting import format_quantity
from arm_salon.domain.models import (
    CompletionResult,
    MaterialExpense,
    Payment,
    Record,
    RecordCard,
    RecordHistoryEntry,
    RecordListResult,
)
from arm_salon.domain.money import material_cost_kopecks
from arm_salon.repositories.catalog_repo import CatalogRepository
from arm_salon.repositories.record_repo import RecordRepository


def _require_id(value: Any, field: str) -> int:
    if not isinstance(value, int) or isinstance(value, bool) or value <= 0:
        raise AppError(ErrorCode.VALIDATION, f"Поле «{field}» должно быть положительным целым.")
    return value


def _require_amount(value: Any) -> int:
    if not isinstance(value, int) or isinstance(value, bool) or value <= 0:
        raise AppError(ErrorCode.VALIDATION, "Сумма должна быть целым числом копеек больше нуля.")
    return value


def _comment(value: str | None) -> str | None:
    if value is None:
        return None
    if not isinstance(value, str):
        raise AppError(ErrorCode.VALIDATION, "Комментарий должен быть строкой.")
    stripped = value.strip()
    return stripped or None


def _not_found(record_id: int) -> AppError:
    return AppError(
        ErrorCode.NOT_FOUND,
        f"Запись с идентификатором {record_id} не найдена.",
        {"record_id": record_id},
    )


def _stale(record_id: int, actual: str, expected: str) -> AppError:
    return AppError(
        ErrorCode.STALE_STATE,
        "Статус записи уже изменился. Обновите данные и повторите действие.",
        {"record_id": record_id, "actual_status": actual, "expected_status": expected},
    )


def _overlap_error(master_id: int, rows: Sequence[Any]) -> AppError:
    record_ids = [int(row["record_id"]) for row in rows]
    return AppError(
        ErrorCode.TIME_OVERLAP,
        "Время пересекается с другой записью мастера.",
        {"master_id": master_id, "record_ids": record_ids},
    )


def _normalize_materials(
    materials: Iterable[MaterialUsage | tuple[int, int] | list[int]],
) -> list[MaterialUsage]:
    normalized: list[MaterialUsage] = []
    seen: set[int] = set()
    for item in materials:
        if isinstance(item, MaterialUsage):
            usage = item
        elif isinstance(item, (tuple, list)) and len(item) == 2:
            usage = MaterialUsage(item[0], item[1])
        else:
            raise AppError(ErrorCode.VALIDATION, "Некорректная строка расхода материала.")
        material_id = _require_id(usage.material_id, "material_id")
        quantity = usage.quantity_thousandths
        if not isinstance(quantity, int) or isinstance(quantity, bool) or quantity <= 0:
            raise AppError(
                ErrorCode.VALIDATION,
                "Количество материала должно быть целым числом тысячных больше нуля.",
            )
        if material_id in seen:
            raise AppError(
                ErrorCode.VALIDATION,
                "Материал указан в завершении записи более одного раза.",
                {"material_id": material_id},
            )
        seen.add(material_id)
        normalized.append(MaterialUsage(material_id, quantity))
    return normalized


class RecordService:
    def __init__(
        self,
        db_path: str | Path | None = None,
        clock: Clock | None = None,
    ) -> None:
        self.db_path = Path(db_path) if db_path is not None else config.DB_PATH
        self.clock = clock or SystemClock()

    # --- чтение ----------------------------------------------------------
    def get_card(self, record_id: int) -> RecordCard:
        record_id = _require_id(record_id, "record_id")
        with closing(open_db(self.db_path)) as conn:
            card = RecordRepository(conn).get_card(record_id)
        if card is None:
            raise _not_found(record_id)
        return card

    def get_record(self, record_id: int) -> Record:
        record_id = _require_id(record_id, "record_id")
        with closing(open_db(self.db_path)) as conn:
            record = RecordRepository(conn).get_record(record_id)
        if record is None:
            raise _not_found(record_id)
        return record

    def list_records(
        self,
        *,
        search: str | None = None,
        status: str | None = None,
        master_id: int | None = None,
        date_from: str | None = None,
        date_to: str | None = None,
        only_debt: bool = False,
        sort: str | None = None,
        direction: str | None = None,
        limit: int | None = None,
    ) -> RecordListResult:
        normalized_status = policy.normalize_status(status) if status is not None else None
        normalized_master = (
            _require_id(master_id, "master_id") if master_id is not None else None
        )
        start = to_iso(date_from) if date_from is not None else None
        end = to_iso(date_to) if date_to is not None else None
        if limit is not None and (
            not isinstance(limit, int) or isinstance(limit, bool) or limit <= 0
        ):
            raise AppError(ErrorCode.VALIDATION, "Лимит должен быть положительным целым.")
        with closing(open_db(self.db_path)) as conn:
            return RecordRepository(conn).list_cards(
                search=search,
                status=normalized_status,
                master_id=normalized_master,
                date_from=start,
                date_to=end,
                only_debt=bool(only_debt),
                sort=sort,
                direction=direction,
                limit=limit,
            )

    def list(self, **kwargs: Any) -> RecordListResult:
        return self.list_records(**kwargs)

    def history(self, record_id: int) -> list[RecordHistoryEntry]:
        record_id = _require_id(record_id, "record_id")
        with closing(open_db(self.db_path)) as conn:
            repo = RecordRepository(conn)
            if repo.get_record(record_id) is None:
                raise _not_found(record_id)
            return repo.list_history(record_id)

    def payments(self, record_id: int) -> list[Payment]:
        record_id = _require_id(record_id, "record_id")
        with closing(open_db(self.db_path)) as conn:
            repo = RecordRepository(conn)
            if repo.get_record(record_id) is None:
                raise _not_found(record_id)
            return repo.list_payments(record_id)

    def materials(self, record_id: int) -> list[MaterialExpense]:
        record_id = _require_id(record_id, "record_id")
        with closing(open_db(self.db_path)) as conn:
            repo = RecordRepository(conn)
            if repo.get_record(record_id) is None:
                raise _not_found(record_id)
            return repo.list_material_expenses(record_id)

    # --- создание/редактирование ----------------------------------------
    def create(self, cmd: CreateRecordCommand) -> RecordCard:
        client_id = _require_id(cmd.client_id, "client_id")
        master_id = _require_id(cmd.master_id, "master_id")
        service_id = _require_id(cmd.service_id, "service_id")
        planned_start = to_iso(cmd.planned_start)
        comment = _comment(cmd.comment)
        now = self.clock.now_iso()

        with closing(open_db(self.db_path)) as conn:
            with transaction(conn):
                catalog = CatalogRepository(conn)
                records = RecordRepository(conn)
                if catalog.get_client(client_id) is None:
                    raise AppError(
                        ErrorCode.FK_MISSING,
                        f"Клиент с идентификатором {client_id} не найден.",
                    )
                if catalog.get_master(master_id) is None:
                    raise AppError(
                        ErrorCode.FK_MISSING,
                        f"Мастер с идентификатором {master_id} не найден.",
                    )
                service = catalog.get_service(service_id)
                if service is None:
                    raise AppError(
                        ErrorCode.FK_MISSING,
                        f"Услуга с идентификатором {service_id} не найдена.",
                    )
                if not catalog.is_master_allowed(master_id, service_id):
                    raise AppError(
                        ErrorCode.MASTER_NOT_ALLOWED,
                        "Мастер не допущен к выбранной услуге.",
                        {"master_id": master_id, "service_id": service_id},
                    )
                if policy.planned_in_past(planned_start, self.clock.now()):
                    raise AppError(
                        ErrorCode.PLANNED_IN_PAST,
                        "Нельзя планировать запись в прошлом.",
                        {"planned_start": planned_start},
                    )
                planned_end = policy.planned_end_iso(planned_start, service.duration_minutes)
                overlaps = records.find_overlaps(
                    master_id=master_id,
                    range_start=planned_start,
                    range_end=planned_end,
                    exclude_record_id=None,
                )
                if overlaps:
                    raise _overlap_error(master_id, overlaps)
                record_id = records.create_record(
                    client_id=client_id,
                    master_id=master_id,
                    service_id=service_id,
                    planned_start=planned_start,
                    comment=comment,
                    now=now,
                )
                card = records.get_card(record_id)
            if card is None:
                raise _not_found(record_id)
            return card

    def update(self, cmd: UpdateRecordCommand) -> RecordCard:
        record_id = _require_id(cmd.record_id, "record_id")
        client_id = _require_id(cmd.client_id, "client_id")
        master_id = _require_id(cmd.master_id, "master_id")
        service_id = _require_id(cmd.service_id, "service_id")
        expected_status = policy.normalize_status(cmd.expected_status)
        planned_start = to_iso(cmd.planned_start)
        comment = _comment(cmd.comment)
        now = self.clock.now_iso()

        with closing(open_db(self.db_path)) as conn:
            with transaction(conn):
                catalog = CatalogRepository(conn)
                records = RecordRepository(conn)
                current = records.get_record(record_id)
                if current is None:
                    raise _not_found(record_id)
                if current.status != expected_status:
                    raise _stale(record_id, current.status, expected_status)
                if current.status not in policy.EDITABLE_STATUSES:
                    raise AppError(
                        ErrorCode.INVALID_TRANSITION,
                        "Редактировать можно только запланированную или подтверждённую запись.",
                        {"record_id": record_id, "status": current.status},
                    )

                if catalog.get_client(client_id) is None:
                    raise AppError(
                        ErrorCode.FK_MISSING,
                        f"Клиент с идентификатором {client_id} не найден.",
                    )
                if catalog.get_master(master_id) is None:
                    raise AppError(
                        ErrorCode.FK_MISSING,
                        f"Мастер с идентификатором {master_id} не найден.",
                    )
                service = catalog.get_service(service_id)
                if service is None:
                    raise AppError(
                        ErrorCode.FK_MISSING,
                        f"Услуга с идентификатором {service_id} не найдена.",
                    )
                if not catalog.is_master_allowed(master_id, service_id):
                    raise AppError(
                        ErrorCode.MASTER_NOT_ALLOWED,
                        "Мастер не допущен к выбранной услуге.",
                        {"master_id": master_id, "service_id": service_id},
                    )
                if policy.planned_in_past(planned_start, self.clock.now()):
                    raise AppError(
                        ErrorCode.PLANNED_IN_PAST,
                        "Нельзя планировать запись в прошлом.",
                        {"planned_start": planned_start},
                    )

                if service_id == current.service_id:
                    # AC-14: снимок цены/длительности не меняется вместе с услугой.
                    price_kopecks = current.price_kopecks
                    duration_minutes = current.duration_minutes
                else:
                    price_kopecks = service.price_kopecks
                    duration_minutes = service.duration_minutes

                planned_end = policy.planned_end_iso(planned_start, duration_minutes)
                overlaps = records.find_overlaps(
                    master_id=master_id,
                    range_start=planned_start,
                    range_end=planned_end,
                    exclude_record_id=record_id,
                )
                if overlaps:
                    raise _overlap_error(master_id, overlaps)
                records.update_record(
                    record_id=record_id,
                    client_id=client_id,
                    master_id=master_id,
                    service_id=service_id,
                    planned_start=planned_start,
                    planned_end=planned_end,
                    price_kopecks=price_kopecks,
                    duration_minutes=duration_minutes,
                    comment=comment,
                    now=now,
                )
                card = records.get_card(record_id)
            if card is None:
                raise _not_found(record_id)
            return card

    # --- переходы --------------------------------------------------------
    def _transition(
        self,
        *,
        record_id: int,
        expected_status: str,
        to_status: str,
        changed_at: str,
        comment: str | None,
        actual_start: str | None = None,
        actual_end: str | None = None,
    ) -> RecordCard:
        with closing(open_db(self.db_path)) as conn:
            with transaction(conn):
                records = RecordRepository(conn)
                current = records.get_record(record_id)
                if current is None:
                    raise _not_found(record_id)
                if current.status != expected_status:
                    raise _stale(record_id, current.status, expected_status)
                policy.assert_transition(current.status, to_status)
                updated = records.update_status(
                    record_id=record_id,
                    expected_status=expected_status,
                    to_status=to_status,
                    actual_start=actual_start,
                    actual_end=actual_end,
                    now=changed_at,
                )
                if not updated:
                    raise _stale(record_id, current.status, expected_status)
                records.insert_history(
                    record_id=record_id,
                    from_status=current.status,
                    to_status=to_status,
                    changed_at=changed_at,
                    comment=comment,
                )
                card = records.get_card(record_id)
            if card is None:
                raise _not_found(record_id)
            return card

    def confirm(
        self,
        record_or_cmd: int | TransitionCommand,
        expected_status: str | None = None,
        *,
        changed_at: str | None = None,
        comment: str | None = None,
    ) -> RecordCard:
        if isinstance(record_or_cmd, TransitionCommand):
            cmd = record_or_cmd
        else:
            if expected_status is None:
                raise AppError(ErrorCode.VALIDATION, "Не указан ожидаемый статус записи.")
            cmd = TransitionCommand(record_or_cmd, expected_status, changed_at, comment)
        record_id = _require_id(cmd.record_id, "record_id")
        expected = policy.normalize_status(cmd.expected_status)
        target = policy.CONFIRMED
        changed = to_iso(cmd.changed_at) if cmd.changed_at else self.clock.now_iso()
        return self._transition(
            record_id=record_id,
            expected_status=expected,
            to_status=target,
            changed_at=changed,
            comment=_comment(cmd.comment),
        )

    def start(
        self,
        record_or_cmd: int | StartRecordCommand,
        expected_status: str | None = None,
        actual_start: str | None = None,
        *,
        comment: str | None = None,
    ) -> RecordCard:
        if isinstance(record_or_cmd, StartRecordCommand):
            cmd = record_or_cmd
        else:
            if expected_status is None:
                raise AppError(ErrorCode.VALIDATION, "Не указан ожидаемый статус записи.")
            cmd = StartRecordCommand(record_or_cmd, expected_status, actual_start, comment)
        record_id = _require_id(cmd.record_id, "record_id")
        expected = policy.normalize_status(cmd.expected_status)
        moment = to_iso(cmd.actual_start) if cmd.actual_start else self.clock.now_iso()
        return self._transition(
            record_id=record_id,
            expected_status=expected,
            to_status=policy.IN_PROGRESS,
            changed_at=moment,
            comment=_comment(cmd.comment),
            actual_start=moment,
        )

    def complete(
        self,
        record_or_cmd: int | CompleteRecordCommand,
        expected_status: str | None = None,
        actual_end: str | None = None,
        materials: Iterable[MaterialUsage | tuple[int, int] | list[int]] = (),
        *,
        comment: str | None = None,
    ) -> CompletionResult:
        if isinstance(record_or_cmd, CompleteRecordCommand):
            cmd = record_or_cmd
        else:
            if expected_status is None or actual_end is None:
                raise AppError(
                    ErrorCode.VALIDATION,
                    "Для завершения нужны ожидаемый статус и фактическое окончание.",
                )
            cmd = CompleteRecordCommand(
                record_or_cmd,
                expected_status,
                actual_end,
                tuple(materials),
                comment,
            )
        record_id = _require_id(cmd.record_id, "record_id")
        expected = policy.normalize_status(cmd.expected_status)
        actual_end_value = to_iso(cmd.actual_end)
        normalized_materials = _normalize_materials(cmd.materials)
        now = self.clock.now_iso()

        with closing(open_db(self.db_path)) as conn:
            with transaction(conn):
                catalog = CatalogRepository(conn)
                records = RecordRepository(conn)
                current = records.get_record(record_id)
                if current is None:
                    raise _not_found(record_id)
                if current.status != expected:
                    raise _stale(record_id, current.status, expected)
                policy.assert_transition(current.status, policy.COMPLETED)
                if current.actual_start is None:
                    raise AppError(
                        ErrorCode.INVALID_ACTUAL_TIME,
                        "У записи не зафиксировано фактическое начало.",
                        {"record_id": record_id},
                    )
                if actual_end_value <= current.actual_start:
                    raise AppError(
                        ErrorCode.INVALID_ACTUAL_TIME,
                        "Фактическое окончание должно быть позже фактического начала.",
                        {
                            "record_id": record_id,
                            "actual_start": current.actual_start,
                            "actual_end": actual_end_value,
                        },
                    )

                total_cost = 0
                for usage in normalized_materials:
                    material = catalog.get_material(usage.material_id)
                    if material is None:
                        raise AppError(
                            ErrorCode.FK_MISSING,
                            f"Материал с идентификатором {usage.material_id} не найден.",
                        )
                    if records.decrease_stock(
                        usage.material_id, usage.quantity_thousandths
                    ) == 0:
                        current_material = catalog.get_material(usage.material_id)
                        available = (
                            current_material.stock_thousandths
                            if current_material is not None
                            else 0
                        )
                        raise AppError(
                            ErrorCode.STOCK_SHORTAGE,
                            f"Недостаточно материала «{material.name}»: нужно "
                            f"{format_quantity(usage.quantity_thousandths)}, "
                            f"есть {format_quantity(available)} {material.unit}.",
                            {
                                "material_id": usage.material_id,
                                "required": usage.quantity_thousandths,
                                "available": available,
                            },
                        )
                    cost = material_cost_kopecks(
                        usage.quantity_thousandths,
                        material.cost_per_unit_kopecks,
                    )
                    total_cost += cost
                    records.insert_material_expense(
                        record_id=record_id,
                        material_id=usage.material_id,
                        quantity_thousandths=usage.quantity_thousandths,
                        unit_cost_kopecks=material.cost_per_unit_kopecks,
                        total_cost_kopecks=cost,
                        now=now,
                    )

                updated = records.update_status(
                    record_id=record_id,
                    expected_status=expected,
                    to_status=policy.COMPLETED,
                    actual_start=None,
                    actual_end=actual_end_value,
                    now=now,
                )
                if not updated:
                    raise _stale(record_id, current.status, expected)
                records.insert_history(
                    record_id=record_id,
                    from_status=current.status,
                    to_status=policy.COMPLETED,
                    changed_at=now,
                    comment=_comment(cmd.comment),
                )
                card = records.get_card(record_id)
                expenses = tuple(records.list_material_expenses(record_id))
            if card is None:
                raise _not_found(record_id)
            return CompletionResult(
                record=card,
                materials=expenses,
                materials_cost_kopecks=total_cost,
            )

    def cancel(
        self,
        record_or_cmd: int | CancelRecordCommand,
        expected_status: str | None = None,
        confirm_refund: bool = False,
        *,
        changed_at: str | None = None,
        comment: str | None = None,
    ) -> RecordCard:
        if isinstance(record_or_cmd, CancelRecordCommand):
            cmd = record_or_cmd
        else:
            if expected_status is None:
                raise AppError(ErrorCode.VALIDATION, "Не указан ожидаемый статус записи.")
            cmd = CancelRecordCommand(
                record_or_cmd,
                expected_status,
                confirm_refund,
                changed_at,
                comment,
            )
        record_id = _require_id(cmd.record_id, "record_id")
        expected = policy.normalize_status(cmd.expected_status)
        changed = to_iso(cmd.changed_at) if cmd.changed_at else self.clock.now_iso()

        with closing(open_db(self.db_path)) as conn:
            with transaction(conn):
                records = RecordRepository(conn)
                current = records.get_record(record_id)
                if current is None:
                    raise _not_found(record_id)
                if current.status != expected:
                    raise _stale(record_id, current.status, expected)
                policy.assert_transition(current.status, policy.CANCELLED)
                paid = records.net_paid(record_id)
                if paid > 0 and not cmd.confirm_refund:
                    raise AppError(
                        ErrorCode.REFUND_REQUIRED,
                        "Для отмены записи с оплатой нужно подтвердить возврат.",
                        {"record_id": record_id, "paid_kopecks": paid},
                    )
                if paid > 0:
                    records.insert_payment(
                        record_id=record_id,
                        kind=PaymentKind.REFUND.value,
                        amount_kopecks=paid,
                        paid_at=changed,
                        comment="Возврат при отмене записи",
                        now=changed,
                    )
                updated = records.update_status(
                    record_id=record_id,
                    expected_status=expected,
                    to_status=policy.CANCELLED,
                    actual_start=None,
                    actual_end=None,
                    now=changed,
                )
                if not updated:
                    raise _stale(record_id, current.status, expected)
                records.insert_history(
                    record_id=record_id,
                    from_status=current.status,
                    to_status=policy.CANCELLED,
                    changed_at=changed,
                    comment=_comment(cmd.comment),
                )
                card = records.get_card(record_id)
            if card is None:
                raise _not_found(record_id)
            return card

    def mark_no_show(
        self,
        record_or_cmd: int | NoShowRecordCommand,
        expected_status: str | None = None,
        *,
        changed_at: str | None = None,
        comment: str | None = None,
    ) -> RecordCard:
        if isinstance(record_or_cmd, NoShowRecordCommand):
            cmd = record_or_cmd
        else:
            if expected_status is None:
                raise AppError(ErrorCode.VALIDATION, "Не указан ожидаемый статус записи.")
            cmd = NoShowRecordCommand(record_or_cmd, expected_status, changed_at, comment)
        record_id = _require_id(cmd.record_id, "record_id")
        expected = policy.normalize_status(cmd.expected_status)
        changed = to_iso(cmd.changed_at) if cmd.changed_at else self.clock.now_iso()
        return self._transition(
            record_id=record_id,
            expected_status=expected,
            to_status=policy.NO_SHOW,
            changed_at=changed,
            comment=_comment(cmd.comment),
        )

    # --- платежи ---------------------------------------------------------
    def add_payment(
        self,
        record_or_cmd: int | AddPaymentCommand,
        amount_kopecks: int | None = None,
        paid_at: str | None = None,
        *,
        comment: str | None = None,
    ) -> Payment:
        if isinstance(record_or_cmd, AddPaymentCommand):
            cmd = record_or_cmd
        else:
            if amount_kopecks is None:
                raise AppError(ErrorCode.VALIDATION, "Не указана сумма платежа.")
            cmd = AddPaymentCommand(record_or_cmd, amount_kopecks, paid_at, comment)
        record_id = _require_id(cmd.record_id, "record_id")
        amount = _require_amount(cmd.amount_kopecks)
        moment = to_iso(cmd.paid_at) if cmd.paid_at else self.clock.now_iso()

        with closing(open_db(self.db_path)) as conn:
            with transaction(conn):
                records = RecordRepository(conn)
                current = records.get_record(record_id)
                if current is None:
                    raise _not_found(record_id)
                if current.status not in policy.PAYABLE_STATUSES:
                    raise AppError(
                        ErrorCode.PAYMENT_FORBIDDEN,
                        f"Платёж по записи в статусе «{current.status}» запрещён.",
                        {"record_id": record_id, "status": current.status},
                    )
                paid = records.net_paid(record_id)
                remaining = current.price_kopecks - paid
                if remaining <= 0 or amount > remaining:
                    raise AppError(
                        ErrorCode.PAYMENT_LIMIT,
                        "Сумма превышает остаток к оплате."
                        if remaining > 0
                        else "Запись уже оплачена полностью.",
                        {
                            "record_id": record_id,
                            "remaining_kopecks": max(remaining, 0),
                            "amount_kopecks": amount,
                        },
                    )
                payment_id = records.insert_payment(
                    record_id=record_id,
                    kind=PaymentKind.PAYMENT.value,
                    amount_kopecks=amount,
                    paid_at=moment,
                    comment=_comment(cmd.comment),
                    now=self.clock.now_iso(),
                )
                payment = records.get_payment(payment_id)
            if payment is None:
                raise AppError(
                    ErrorCode.NOT_FOUND,
                    f"Платёж с идентификатором {payment_id} не найден.",
                )
            return payment

    def refund(
        self,
        record_or_cmd: int | RefundCommand,
        amount_kopecks: int | None = None,
        paid_at: str | None = None,
        *,
        comment: str | None = None,
    ) -> Payment:
        if isinstance(record_or_cmd, RefundCommand):
            cmd = record_or_cmd
        else:
            if amount_kopecks is None:
                raise AppError(ErrorCode.VALIDATION, "Не указана сумма возврата.")
            cmd = RefundCommand(record_or_cmd, amount_kopecks, paid_at, comment)
        record_id = _require_id(cmd.record_id, "record_id")
        amount = _require_amount(cmd.amount_kopecks)
        moment = to_iso(cmd.paid_at) if cmd.paid_at else self.clock.now_iso()

        with closing(open_db(self.db_path)) as conn:
            with transaction(conn):
                records = RecordRepository(conn)
                current = records.get_record(record_id)
                if current is None:
                    raise _not_found(record_id)
                if current.status not in policy.REFUNDABLE_STATUSES:
                    raise AppError(
                        ErrorCode.PAYMENT_FORBIDDEN,
                        "Возврат возможен только по отменённой записи.",
                        {"record_id": record_id, "status": current.status},
                    )
                paid = records.net_paid(record_id)
                if paid <= 0 or amount > paid:
                    raise AppError(
                        ErrorCode.PAYMENT_LIMIT,
                        "Сумма возврата превышает оплаченную сумму.",
                        {
                            "record_id": record_id,
                            "paid_kopecks": max(paid, 0),
                            "amount_kopecks": amount,
                        },
                    )
                payment_id = records.insert_payment(
                    record_id=record_id,
                    kind=PaymentKind.REFUND.value,
                    amount_kopecks=amount,
                    paid_at=moment,
                    comment=_comment(cmd.comment),
                    now=self.clock.now_iso(),
                )
                payment = records.get_payment(payment_id)
            if payment is None:
                raise AppError(
                    ErrorCode.NOT_FOUND,
                    f"Возврат с идентификатором {payment_id} не найден.",
                )
            return payment

    # --- удаление --------------------------------------------------------
    def delete(
        self,
        record_or_cmd: int | DeleteRecordCommand,
    ) -> None:
        record_id = (
            record_or_cmd.record_id
            if isinstance(record_or_cmd, DeleteRecordCommand)
            else record_or_cmd
        )
        record_id = _require_id(record_id, "record_id")
        with closing(open_db(self.db_path)) as conn:
            with transaction(conn):
                records = RecordRepository(conn)
                current = records.get_record(record_id)
                if current is None:
                    raise _not_found(record_id)
                if current.status != policy.PLANNED:
                    raise AppError(
                        ErrorCode.RECORD_NOT_DELETABLE,
                        "Удалить можно только запись в статусе «Запланирована».",
                        {"record_id": record_id, "status": current.status},
                    )
                counts = {
                    key: value
                    for key, value in records.record_relation_counts(record_id).items()
                    if value > 0
                }
                if counts:
                    labels = {
                        "payment": "платежи",
                        "material_expense": "расходы материалов",
                        "record_history": "история",
                    }
                    parts = [f"{labels.get(key, key)} — {value}" for key, value in counts.items()]
                    raise AppError(
                        ErrorCode.HAS_RELATIONS,
                        "Нельзя удалить запись: " + ", ".join(parts) + ".",
                        {"record_id": record_id, "relations": counts},
                    )
                if not records.delete_clean_record(record_id):
                    raise AppError(
                        ErrorCode.RECORD_NOT_DELETABLE,
                        "Запись не может быть удалена: она изменилась или имеет связи.",
                        {"record_id": record_id},
                    )
