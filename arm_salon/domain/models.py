"""Модели предметной области (неизменяемые dataclass-снимки строк БД)."""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any, Mapping, Sequence

try:  # sqlite3.Row поддерживает keys(); обычный dict — тоже
    from sqlite3 import Row
except Exception:  # pragma: no cover
    Row = dict  # type: ignore[assignment]


def _value(row: Mapping[str, Any] | Row, key: str, default: Any = None) -> Any:
    try:
        return row[key]
    except (KeyError, IndexError):
        return default


@dataclass(frozen=True)
class Client:
    id: int
    last_name: str
    first_name: str
    middle_name: str | None
    phone: str
    comment: str | None
    created_at: str

    @property
    def full_name(self) -> str:
        parts = [self.last_name, self.first_name, self.middle_name]
        return " ".join(part for part in parts if part)

    @property
    def display_name(self) -> str:
        parts = [self.first_name, self.last_name]
        return " ".join(part for part in parts if part)

    @classmethod
    def from_row(cls, row: Mapping[str, Any] | Row) -> "Client":
        return cls(
            id=int(_value(row, "id")),
            last_name=str(_value(row, "last_name")),
            first_name=str(_value(row, "first_name")),
            middle_name=_value(row, "middle_name"),
            phone=str(_value(row, "phone")),
            comment=_value(row, "comment"),
            created_at=str(_value(row, "created_at")),
        )


@dataclass(frozen=True)
class Master:
    id: int
    last_name: str
    first_name: str
    middle_name: str | None
    phone: str | None
    specialization: str | None
    is_active: int
    created_at: str

    @property
    def full_name(self) -> str:
        parts = [self.last_name, self.first_name, self.middle_name]
        return " ".join(part for part in parts if part)

    @property
    def display_name(self) -> str:
        parts = [self.first_name, self.last_name]
        return " ".join(part for part in parts if part)

    @classmethod
    def from_row(cls, row: Mapping[str, Any] | Row) -> "Master":
        return cls(
            id=int(_value(row, "id")),
            last_name=str(_value(row, "last_name")),
            first_name=str(_value(row, "first_name")),
            middle_name=_value(row, "middle_name"),
            phone=_value(row, "phone"),
            specialization=_value(row, "specialization"),
            is_active=int(_value(row, "is_active", 0)),
            created_at=str(_value(row, "created_at")),
        )


@dataclass(frozen=True)
class Service:
    id: int
    name: str
    price_kopecks: int
    duration_minutes: int
    description: str | None
    is_active: int
    created_at: str

    @classmethod
    def from_row(cls, row: Mapping[str, Any] | Row) -> "Service":
        return cls(
            id=int(_value(row, "id")),
            name=str(_value(row, "name")),
            price_kopecks=int(_value(row, "price_kopecks")),
            duration_minutes=int(_value(row, "duration_minutes")),
            description=_value(row, "description"),
            is_active=int(_value(row, "is_active", 0)),
            created_at=str(_value(row, "created_at")),
        )


@dataclass(frozen=True)
class Sketch:
    id: int
    client_id: int
    title: str
    description: str | None
    created_at: str

    @classmethod
    def from_row(cls, row: Mapping[str, Any] | Row) -> "Sketch":
        return cls(
            id=int(_value(row, "id")),
            client_id=int(_value(row, "client_id")),
            title=str(_value(row, "title")),
            description=_value(row, "description"),
            created_at=str(_value(row, "created_at")),
        )


@dataclass(frozen=True)
class Record:
    id: int
    client_id: int
    master_id: int
    service_id: int
    planned_start: str
    planned_end: str
    actual_start: str | None
    actual_end: str | None
    status: str
    price_kopecks: int
    duration_minutes: int
    comment: str | None
    created_at: str
    updated_at: str

    @classmethod
    def from_row(cls, row: Mapping[str, Any] | Row) -> "Record":
        return cls(
            id=int(_value(row, "id")),
            client_id=int(_value(row, "client_id")),
            master_id=int(_value(row, "master_id")),
            service_id=int(_value(row, "service_id")),
            planned_start=str(_value(row, "planned_start")),
            planned_end=str(_value(row, "planned_end")),
            actual_start=_value(row, "actual_start"),
            actual_end=_value(row, "actual_end"),
            status=str(_value(row, "status")),
            price_kopecks=int(_value(row, "price_kopecks")),
            duration_minutes=int(_value(row, "duration_minutes")),
            comment=_value(row, "comment"),
            created_at=str(_value(row, "created_at")),
            updated_at=str(_value(row, "updated_at")),
        )


@dataclass(frozen=True)
class Payment:
    id: int
    record_id: int
    kind: str
    amount_kopecks: int
    paid_at: str
    comment: str | None
    created_at: str

    @classmethod
    def from_row(cls, row: Mapping[str, Any] | Row) -> "Payment":
        return cls(
            id=int(_value(row, "id")),
            record_id=int(_value(row, "record_id")),
            kind=str(_value(row, "kind")),
            amount_kopecks=int(_value(row, "amount_kopecks")),
            paid_at=str(_value(row, "paid_at")),
            comment=_value(row, "comment"),
            created_at=str(_value(row, "created_at")),
        )


@dataclass(frozen=True)
class Material:
    id: int
    name: str
    unit: str
    stock_thousandths: int
    cost_per_unit_kopecks: int
    is_active: int
    created_at: str

    @classmethod
    def from_row(cls, row: Mapping[str, Any] | Row) -> "Material":
        return cls(
            id=int(_value(row, "id")),
            name=str(_value(row, "name")),
            unit=str(_value(row, "unit")),
            stock_thousandths=int(_value(row, "stock_thousandths")),
            cost_per_unit_kopecks=int(_value(row, "cost_per_unit_kopecks")),
            is_active=int(_value(row, "is_active", 0)),
            created_at=str(_value(row, "created_at")),
        )


@dataclass(frozen=True)
class MaterialExpense:
    id: int
    record_id: int
    material_id: int
    quantity_thousandths: int
    unit_cost_kopecks: int
    total_cost_kopecks: int
    created_at: str
    material_name: str | None = None
    unit: str | None = None

    @classmethod
    def from_row(cls, row: Mapping[str, Any] | Row) -> "MaterialExpense":
        return cls(
            id=int(_value(row, "id")),
            record_id=int(_value(row, "record_id")),
            material_id=int(_value(row, "material_id")),
            quantity_thousandths=int(_value(row, "quantity_thousandths")),
            unit_cost_kopecks=int(_value(row, "unit_cost_kopecks")),
            total_cost_kopecks=int(_value(row, "total_cost_kopecks")),
            created_at=str(_value(row, "created_at")),
            material_name=_value(row, "material_name"),
            unit=_value(row, "unit"),
        )


@dataclass(frozen=True)
class MasterService:
    master_id: int
    service_id: int


@dataclass(frozen=True)
class RecordHistoryEntry:
    id: int
    record_id: int
    from_status: str | None
    to_status: str
    changed_at: str
    comment: str | None

    @classmethod
    def from_row(cls, row: Mapping[str, Any] | Row) -> "RecordHistoryEntry":
        return cls(
            id=int(_value(row, "id")),
            record_id=int(_value(row, "record_id")),
            from_status=_value(row, "from_status"),
            to_status=str(_value(row, "to_status")),
            changed_at=str(_value(row, "changed_at")),
            comment=_value(row, "comment"),
        )


@dataclass(frozen=True)
class RecordCard:
    record_id: int
    client_id: int
    client_name: str
    client_full_name: str
    client_phone: str
    master_id: int
    master_name: str
    master_short_name: str
    service_id: int
    service_name: str
    status: str
    planned_start: str
    planned_end: str
    actual_start: str | None
    actual_end: str | None
    price_kopecks: int
    duration_minutes: int
    payments_kopecks: int
    refund_kopecks: int
    paid_kopecks: int
    net_paid_kopecks: int
    remaining_kopecks: int
    debt_kopecks: int
    overpaid_kopecks: int
    comment: str | None
    created_at: str
    updated_at: str

    @property
    def id(self) -> int:
        return self.record_id

    @classmethod
    def from_row(cls, row: Mapping[str, Any] | Row) -> "RecordCard":
        return cls(
            record_id=int(_value(row, "record_id")),
            client_id=int(_value(row, "client_id")),
            client_name=str(_value(row, "client_name")),
            client_full_name=str(_value(row, "client_full_name")),
            client_phone=str(_value(row, "client_phone")),
            master_id=int(_value(row, "master_id")),
            master_name=str(_value(row, "master_name")),
            master_short_name=str(_value(row, "master_short_name")),
            service_id=int(_value(row, "service_id")),
            service_name=str(_value(row, "service_name")),
            status=str(_value(row, "status")),
            planned_start=str(_value(row, "planned_start")),
            planned_end=str(_value(row, "planned_end")),
            actual_start=_value(row, "actual_start"),
            actual_end=_value(row, "actual_end"),
            price_kopecks=int(_value(row, "price_kopecks")),
            duration_minutes=int(_value(row, "duration_minutes")),
            payments_kopecks=int(
                _value(row, "payments_kopecks", _value(row, "paid_kopecks", 0))
            ),
            refund_kopecks=int(_value(row, "refund_kopecks", 0)),
            paid_kopecks=int(_value(row, "paid_kopecks", 0)),
            net_paid_kopecks=int(_value(row, "net_paid_kopecks", 0)),
            remaining_kopecks=int(_value(row, "remaining_kopecks", 0)),
            debt_kopecks=int(_value(row, "debt_kopecks", 0)),
            overpaid_kopecks=int(_value(row, "overpaid_kopecks", 0)),
            comment=_value(row, "comment"),
            created_at=str(_value(row, "created_at")),
            updated_at=str(_value(row, "updated_at")),
        )


@dataclass(frozen=True)
class RecordListResult:
    rows: tuple[RecordCard, ...]
    total_count: int
    total_price_kopecks: int
    total_paid_kopecks: int
    total_debt_kopecks: int


@dataclass(frozen=True)
class CompletionResult:
    record: RecordCard
    materials: tuple[MaterialExpense, ...]
    materials_cost_kopecks: int


@dataclass(frozen=True)
class ClientListItem:
    client_id: int
    full_name: str
    display_name: str
    phone: str
    record_count: int
    debt_kopecks: int

    @classmethod
    def from_row(cls, row: Mapping[str, Any] | Row) -> "ClientListItem":
        return cls(
            client_id=int(_value(row, "client_id")),
            full_name=str(_value(row, "full_name")),
            display_name=str(_value(row, "display_name", _value(row, "full_name"))),
            phone=str(_value(row, "phone")),
            record_count=int(_value(row, "record_count", 0)),
            debt_kopecks=int(_value(row, "debt_kopecks", 0)),
        )


@dataclass(frozen=True)
class MasterReportRow:
    master_id: int
    master_name: str
    records_count: int
    revenue_kopecks: int
    average_check_kopecks: int
    materials_cost_kopecks: int
    margin_kopecks: int

    @classmethod
    def from_row(cls, row: Mapping[str, Any] | Row) -> "MasterReportRow":
        return cls(
            master_id=int(_value(row, "master_id")),
            master_name=str(_value(row, "master_name")),
            records_count=int(_value(row, "records_count")),
            revenue_kopecks=int(_value(row, "revenue_kopecks")),
            average_check_kopecks=int(_value(row, "average_check_kopecks")),
            materials_cost_kopecks=int(_value(row, "materials_cost_kopecks")),
            margin_kopecks=int(_value(row, "margin_kopecks")),
        )


@dataclass(frozen=True)
class ServiceReportRow:
    service_id: int
    service_name: str
    records_count: int
    revenue_kopecks: int
    average_check_kopecks: int
    materials_cost_kopecks: int
    margin_kopecks: int

    @classmethod
    def from_row(cls, row: Mapping[str, Any] | Row) -> "ServiceReportRow":
        return cls(
            service_id=int(_value(row, "service_id")),
            service_name=str(_value(row, "service_name")),
            records_count=int(_value(row, "records_count")),
            revenue_kopecks=int(_value(row, "revenue_kopecks")),
            average_check_kopecks=int(_value(row, "average_check_kopecks")),
            materials_cost_kopecks=int(_value(row, "materials_cost_kopecks")),
            margin_kopecks=int(_value(row, "margin_kopecks")),
        )


@dataclass(frozen=True)
class IssueReportRow:
    issue_type: str
    record_id: int
    client_name: str
    master_name: str
    service_name: str
    planned_start: str
    days: int
    debt_kopecks: int
    type_count: int
    type_debt_kopecks: int
    total_count: int
    total_debt_kopecks: int

    @classmethod
    def from_row(cls, row: Mapping[str, Any] | Row) -> "IssueReportRow":
        return cls(
            issue_type=str(_value(row, "issue_type")),
            record_id=int(_value(row, "record_id")),
            client_name=str(_value(row, "client_name")),
            master_name=str(_value(row, "master_name")),
            service_name=str(_value(row, "service_name")),
            planned_start=str(_value(row, "planned_start")),
            days=int(_value(row, "days", 0)),
            debt_kopecks=int(_value(row, "debt_kopecks", 0)),
            type_count=int(_value(row, "type_count", 0)),
            type_debt_kopecks=int(_value(row, "type_debt_kopecks", 0)),
            total_count=int(_value(row, "total_count", 0)),
            total_debt_kopecks=int(_value(row, "total_debt_kopecks", 0)),
        )


@dataclass(frozen=True)
class ReportResult:
    rows: Sequence[Any]
    totals: Mapping[str, Any]
