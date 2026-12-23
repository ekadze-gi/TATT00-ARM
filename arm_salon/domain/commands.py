"""Команды (входные DTO) сервисов.

Денежные суммы — INTEGER копейки, количества — INTEGER тысячные,
даты — ISO-строки ``YYYY-MM-DDTHH:MM:SS``. Если ``*_at`` не задано,
сервис подставляет текущее время из ``Clock``.
"""

from __future__ import annotations

from dataclasses import dataclass, field


# --- клиенты / каталог -------------------------------------------------


@dataclass(frozen=True)
class CreateClientCommand:
    last_name: str
    first_name: str
    phone: str
    middle_name: str | None = None
    comment: str | None = None
    created_at: str | None = None


@dataclass(frozen=True)
class UpdateClientCommand:
    client_id: int
    last_name: str
    first_name: str
    phone: str
    middle_name: str | None = None
    comment: str | None = None


@dataclass(frozen=True)
class CreateMasterCommand:
    last_name: str
    first_name: str
    middle_name: str | None = None
    phone: str | None = None
    specialization: str | None = None
    is_active: bool = True
    created_at: str | None = None


@dataclass(frozen=True)
class UpdateMasterCommand:
    master_id: int
    last_name: str
    first_name: str
    middle_name: str | None = None
    phone: str | None = None
    specialization: str | None = None
    is_active: bool = True


@dataclass(frozen=True)
class CreateServiceCommand:
    name: str
    price_kopecks: int
    duration_minutes: int
    description: str | None = None
    is_active: bool = True
    created_at: str | None = None


@dataclass(frozen=True)
class UpdateServiceCommand:
    service_id: int
    name: str
    price_kopecks: int
    duration_minutes: int
    description: str | None = None
    is_active: bool = True


@dataclass(frozen=True)
class CreateMaterialCommand:
    name: str
    unit: str
    stock_thousandths: int = 0
    cost_per_unit_kopecks: int = 0
    is_active: bool = True
    created_at: str | None = None


@dataclass(frozen=True)
class UpdateMaterialCommand:
    material_id: int
    name: str
    unit: str
    stock_thousandths: int = 0
    cost_per_unit_kopecks: int = 0
    is_active: bool = True


@dataclass(frozen=True)
class CreateSketchCommand:
    client_id: int
    title: str
    description: str | None = None
    created_at: str | None = None


@dataclass(frozen=True)
class SetMasterServicesCommand:
    master_id: int
    service_ids: tuple[int, ...] = ()


# --- записи ------------------------------------------------------------


@dataclass(frozen=True)
class CreateRecordCommand:
    client_id: int
    master_id: int
    service_id: int
    planned_start: str
    comment: str | None = None


@dataclass(frozen=True)
class UpdateRecordCommand:
    record_id: int
    expected_status: str
    client_id: int
    master_id: int
    service_id: int
    planned_start: str
    comment: str | None = None


@dataclass(frozen=True)
class TransitionCommand:
    record_id: int
    expected_status: str
    changed_at: str | None = None
    comment: str | None = None


@dataclass(frozen=True)
class StartRecordCommand:
    record_id: int
    expected_status: str
    actual_start: str | None = None
    comment: str | None = None


@dataclass(frozen=True)
class MaterialUsage:
    material_id: int
    quantity_thousandths: int


@dataclass(frozen=True)
class CompleteRecordCommand:
    record_id: int
    expected_status: str
    actual_end: str
    materials: tuple[MaterialUsage, ...] = field(default_factory=tuple)
    comment: str | None = None


@dataclass(frozen=True)
class CancelRecordCommand:
    record_id: int
    expected_status: str
    confirm_refund: bool = False
    changed_at: str | None = None
    comment: str | None = None


@dataclass(frozen=True)
class NoShowRecordCommand:
    record_id: int
    expected_status: str
    changed_at: str | None = None
    comment: str | None = None


@dataclass(frozen=True)
class AddPaymentCommand:
    record_id: int
    amount_kopecks: int
    paid_at: str | None = None
    comment: str | None = None


@dataclass(frozen=True)
class RefundCommand:
    record_id: int
    amount_kopecks: int
    paid_at: str | None = None
    comment: str | None = None


@dataclass(frozen=True)
class DeleteRecordCommand:
    record_id: int
