"""Каталог: клиенты, мастера, услуги, материалы, эскизы, допуски."""

from __future__ import annotations

from contextlib import closing
from pathlib import Path
from typing import Any

from arm_salon import config
from arm_salon.db.connection import open_db, transaction
from arm_salon.domain.clock import Clock, SystemClock
from arm_salon.domain.commands import (
    CreateClientCommand,
    CreateMasterCommand,
    CreateMaterialCommand,
    CreateServiceCommand,
    CreateSketchCommand,
    SetMasterServicesCommand,
    UpdateClientCommand,
    UpdateMasterCommand,
    UpdateMaterialCommand,
    UpdateServiceCommand,
)
from arm_salon.domain.dates import to_iso
from arm_salon.domain.errors import AppError, ErrorCode
from arm_salon.domain.models import (
    Client,
    ClientListItem,
    Master,
    Material,
    Service,
    Sketch,
)
from arm_salon.domain.phone import format_phone
from arm_salon.repositories.catalog_repo import CatalogRepository

_RELATION_LABELS: dict[str, dict[str, str]] = {
    "client": {"record": "записи", "sketch": "эскизы"},
    "master": {"record": "записи", "master_service": "допуски к услугам"},
    "service": {"record": "записи", "master_service": "допуски мастеров"},
    "material": {"material_expense": "расходы материалов"},
}

_ENTITY_TITLES = {
    "client": "клиента",
    "master": "мастера",
    "service": "услугу",
    "material": "материал",
}


def _not_found(entity: str, entity_id: int) -> AppError:
    return AppError(
        ErrorCode.NOT_FOUND,
        f"Не найден объект «{entity}» с идентификатором {entity_id}.",
        {"entity": entity, "id": entity_id},
    )


def _required_text(value: str | None, field: str) -> str:
    if not isinstance(value, str) or not value.strip():
        raise AppError(ErrorCode.VALIDATION, f"Поле «{field}» обязательно.")
    return value.strip()


def _optional_text(value: str | None) -> str | None:
    if value is None:
        return None
    if not isinstance(value, str):
        raise AppError(ErrorCode.VALIDATION, "Текстовое поле должно быть строкой.")
    stripped = value.strip()
    return stripped or None


def _date_value(value: str | None, clock: Clock) -> str:
    return to_iso(value) if value else clock.now_iso()


def _relations_error(entity: str, counts: dict[str, int]) -> AppError | None:
    positive = {key: value for key, value in counts.items() if value > 0}
    if not positive:
        return None
    labels = _RELATION_LABELS.get(entity, {})
    parts = [f"{labels.get(key, key)} — {value}" for key, value in positive.items()]
    title = _ENTITY_TITLES.get(entity, entity)
    return AppError(
        ErrorCode.HAS_RELATIONS,
        f"Нельзя удалить {title}: " + ", ".join(parts) + ".",
        {"entity": entity, "relations": positive},
    )


class CatalogService:
    def __init__(
        self,
        db_path: str | Path | None = None,
        clock: Clock | None = None,
    ) -> None:
        self.db_path = Path(db_path) if db_path is not None else config.DB_PATH
        self.clock = clock or SystemClock()

    # --- клиенты ---------------------------------------------------------
    def get_client(self, client_id: int) -> Client:
        with closing(open_db(self.db_path)) as conn:
            client = CatalogRepository(conn).get_client(client_id)
        if client is None:
            raise _not_found("client", client_id)
        return client

    def list_clients(
        self,
        *,
        search: str | None = None,
        sort: str | None = None,
        direction: str | None = None,
    ) -> list[ClientListItem]:
        with closing(open_db(self.db_path)) as conn:
            return CatalogRepository(conn).list_clients(
                search=search, sort=sort, direction=direction
            )

    def clients_without_records(self) -> list[dict[str, Any]]:
        with closing(open_db(self.db_path)) as conn:
            return CatalogRepository(conn).clients_without_records()

    def create_client(self, cmd: CreateClientCommand) -> Client:
        last_name = _required_text(cmd.last_name, "Фамилия")
        first_name = _required_text(cmd.first_name, "Имя")
        middle_name = _optional_text(cmd.middle_name)
        phone = format_phone(cmd.phone)
        comment = _optional_text(cmd.comment)
        created_at = _date_value(cmd.created_at, self.clock)
        with closing(open_db(self.db_path)) as conn:
            with transaction(conn):
                repo = CatalogRepository(conn)
                client_id = repo.insert_client(
                    last_name=last_name,
                    first_name=first_name,
                    middle_name=middle_name,
                    phone=phone,
                    comment=comment,
                    created_at=created_at,
                )
                client = repo.get_client(client_id)
            if client is None:
                raise _not_found("client", client_id)
            return client

    def update_client(self, cmd: UpdateClientCommand) -> Client:
        last_name = _required_text(cmd.last_name, "Фамилия")
        first_name = _required_text(cmd.first_name, "Имя")
        middle_name = _optional_text(cmd.middle_name)
        phone = format_phone(cmd.phone)
        comment = _optional_text(cmd.comment)
        with closing(open_db(self.db_path)) as conn:
            with transaction(conn):
                repo = CatalogRepository(conn)
                if repo.get_client(cmd.client_id) is None:
                    raise _not_found("client", cmd.client_id)
                repo.update_client(
                    client_id=cmd.client_id,
                    last_name=last_name,
                    first_name=first_name,
                    middle_name=middle_name,
                    phone=phone,
                    comment=comment,
                )
                client = repo.get_client(cmd.client_id)
            if client is None:
                raise _not_found("client", cmd.client_id)
            return client

    def delete_client(self, client_id: int) -> None:
        with closing(open_db(self.db_path)) as conn:
            with transaction(conn):
                repo = CatalogRepository(conn)
                if repo.get_client(client_id) is None:
                    raise _not_found("client", client_id)
                error = _relations_error("client", repo.client_relation_counts(client_id))
                if error is not None:
                    raise error
                if repo.delete_client(client_id) == 0:
                    raise _not_found("client", client_id)

    def create_sketch(self, cmd: CreateSketchCommand) -> Sketch:
        title = _required_text(cmd.title, "Название эскиза")
        description = _optional_text(cmd.description)
        created_at = _date_value(cmd.created_at, self.clock)
        with closing(open_db(self.db_path)) as conn:
            with transaction(conn):
                repo = CatalogRepository(conn)
                if repo.get_client(cmd.client_id) is None:
                    raise AppError(
                        ErrorCode.FK_MISSING,
                        f"Клиент с идентификатором {cmd.client_id} не найден.",
                    )
                sketch_id = repo.insert_sketch(
                    client_id=cmd.client_id,
                    title=title,
                    description=description,
                    created_at=created_at,
                )
                sketch = repo.get_sketch(sketch_id)
            if sketch is None:
                raise AppError(
                    ErrorCode.NOT_FOUND,
                    f"Эскиз с идентификатором {sketch_id} не найден.",
                )
            return sketch

    # --- мастера ---------------------------------------------------------
    def get_master(self, master_id: int) -> Master:
        with closing(open_db(self.db_path)) as conn:
            master = CatalogRepository(conn).get_master(master_id)
        if master is None:
            raise _not_found("master", master_id)
        return master

    def list_masters(self, *, only_active: bool = False) -> list[Master]:
        with closing(open_db(self.db_path)) as conn:
            return CatalogRepository(conn).list_masters(only_active=only_active)

    def create_master(self, cmd: CreateMasterCommand) -> Master:
        last_name = _required_text(cmd.last_name, "Фамилия")
        first_name = _required_text(cmd.first_name, "Имя")
        middle_name = _optional_text(cmd.middle_name)
        phone = format_phone(cmd.phone) if cmd.phone else None
        specialization = _optional_text(cmd.specialization)
        created_at = _date_value(cmd.created_at, self.clock)
        with closing(open_db(self.db_path)) as conn:
            with transaction(conn):
                repo = CatalogRepository(conn)
                master_id = repo.insert_master(
                    last_name=last_name,
                    first_name=first_name,
                    middle_name=middle_name,
                    phone=phone,
                    specialization=specialization,
                    is_active=1 if cmd.is_active else 0,
                    created_at=created_at,
                )
                master = repo.get_master(master_id)
            if master is None:
                raise _not_found("master", master_id)
            return master

    def update_master(self, cmd: UpdateMasterCommand) -> Master:
        last_name = _required_text(cmd.last_name, "Фамилия")
        first_name = _required_text(cmd.first_name, "Имя")
        middle_name = _optional_text(cmd.middle_name)
        phone = format_phone(cmd.phone) if cmd.phone else None
        specialization = _optional_text(cmd.specialization)
        with closing(open_db(self.db_path)) as conn:
            with transaction(conn):
                repo = CatalogRepository(conn)
                if repo.get_master(cmd.master_id) is None:
                    raise _not_found("master", cmd.master_id)
                repo.update_master(
                    master_id=cmd.master_id,
                    last_name=last_name,
                    first_name=first_name,
                    middle_name=middle_name,
                    phone=phone,
                    specialization=specialization,
                    is_active=1 if cmd.is_active else 0,
                )
                master = repo.get_master(cmd.master_id)
            if master is None:
                raise _not_found("master", cmd.master_id)
            return master

    def delete_master(self, master_id: int) -> None:
        with closing(open_db(self.db_path)) as conn:
            with transaction(conn):
                repo = CatalogRepository(conn)
                if repo.get_master(master_id) is None:
                    raise _not_found("master", master_id)
                error = _relations_error("master", repo.master_relation_counts(master_id))
                if error is not None:
                    raise error
                if repo.delete_master(master_id) == 0:
                    raise _not_found("master", master_id)

    def set_master_services(self, cmd: SetMasterServicesCommand) -> list[int]:
        unique_ids: list[int] = []
        seen: set[int] = set()
        for service_id in cmd.service_ids:
            if service_id not in seen:
                seen.add(service_id)
                unique_ids.append(service_id)
        with closing(open_db(self.db_path)) as conn:
            with transaction(conn):
                repo = CatalogRepository(conn)
                if repo.get_master(cmd.master_id) is None:
                    raise _not_found("master", cmd.master_id)
                for service_id in unique_ids:
                    if repo.get_service(service_id) is None:
                        raise _not_found("service", service_id)
                repo.replace_master_services(cmd.master_id, unique_ids)
            return unique_ids

    def list_master_services(self, master_id: int) -> list[int]:
        with closing(open_db(self.db_path)) as conn:
            repo = CatalogRepository(conn)
            if repo.get_master(master_id) is None:
                raise _not_found("master", master_id)
            return repo.list_master_services(master_id)

    def list_allowed_masters(self, service_id: int) -> list[dict[str, Any]]:
        with closing(open_db(self.db_path)) as conn:
            repo = CatalogRepository(conn)
            if repo.get_service(service_id) is None:
                raise _not_found("service", service_id)
            return repo.list_allowed_masters(service_id)

    # --- услуги ----------------------------------------------------------
    def get_service(self, service_id: int) -> Service:
        with closing(open_db(self.db_path)) as conn:
            service = CatalogRepository(conn).get_service(service_id)
        if service is None:
            raise _not_found("service", service_id)
        return service

    def list_services(self, *, only_active: bool = False) -> list[Service]:
        with closing(open_db(self.db_path)) as conn:
            return CatalogRepository(conn).list_services(only_active=only_active)

    def create_service(self, cmd: CreateServiceCommand) -> Service:
        name = _required_text(cmd.name, "Название услуги")
        price = self._validate_price(cmd.price_kopecks)
        duration = self._validate_duration(cmd.duration_minutes)
        description = _optional_text(cmd.description)
        created_at = _date_value(cmd.created_at, self.clock)
        with closing(open_db(self.db_path)) as conn:
            with transaction(conn):
                repo = CatalogRepository(conn)
                service_id = repo.insert_service(
                    name=name,
                    price_kopecks=price,
                    duration_minutes=duration,
                    description=description,
                    is_active=1 if cmd.is_active else 0,
                    created_at=created_at,
                )
                service = repo.get_service(service_id)
            if service is None:
                raise _not_found("service", service_id)
            return service

    def update_service(self, cmd: UpdateServiceCommand) -> Service:
        name = _required_text(cmd.name, "Название услуги")
        price = self._validate_price(cmd.price_kopecks)
        duration = self._validate_duration(cmd.duration_minutes)
        description = _optional_text(cmd.description)
        with closing(open_db(self.db_path)) as conn:
            with transaction(conn):
                repo = CatalogRepository(conn)
                if repo.get_service(cmd.service_id) is None:
                    raise _not_found("service", cmd.service_id)
                repo.update_service(
                    service_id=cmd.service_id,
                    name=name,
                    price_kopecks=price,
                    duration_minutes=duration,
                    description=description,
                    is_active=1 if cmd.is_active else 0,
                )
                service = repo.get_service(cmd.service_id)
            if service is None:
                raise _not_found("service", cmd.service_id)
            return service

    def delete_service(self, service_id: int) -> None:
        with closing(open_db(self.db_path)) as conn:
            with transaction(conn):
                repo = CatalogRepository(conn)
                if repo.get_service(service_id) is None:
                    raise _not_found("service", service_id)
                error = _relations_error("service", repo.service_relation_counts(service_id))
                if error is not None:
                    raise error
                if repo.delete_service(service_id) == 0:
                    raise _not_found("service", service_id)

    # --- материалы -------------------------------------------------------
    def get_material(self, material_id: int) -> Material:
        with closing(open_db(self.db_path)) as conn:
            material = CatalogRepository(conn).get_material(material_id)
        if material is None:
            raise _not_found("material", material_id)
        return material

    def list_materials(self, *, only_active: bool = False) -> list[Material]:
        with closing(open_db(self.db_path)) as conn:
            return CatalogRepository(conn).list_materials(only_active=only_active)

    def create_material(self, cmd: CreateMaterialCommand) -> Material:
        name = _required_text(cmd.name, "Название материала")
        unit = _required_text(cmd.unit, "Единица измерения")
        stock = self._validate_stock(cmd.stock_thousandths)
        cost = self._validate_cost(cmd.cost_per_unit_kopecks)
        created_at = _date_value(cmd.created_at, self.clock)
        with closing(open_db(self.db_path)) as conn:
            with transaction(conn):
                repo = CatalogRepository(conn)
                material_id = repo.insert_material(
                    name=name,
                    unit=unit,
                    stock_thousandths=stock,
                    cost_per_unit_kopecks=cost,
                    is_active=1 if cmd.is_active else 0,
                    created_at=created_at,
                )
                material = repo.get_material(material_id)
            if material is None:
                raise _not_found("material", material_id)
            return material

    def update_material(self, cmd: UpdateMaterialCommand) -> Material:
        name = _required_text(cmd.name, "Название материала")
        unit = _required_text(cmd.unit, "Единица измерения")
        stock = self._validate_stock(cmd.stock_thousandths)
        cost = self._validate_cost(cmd.cost_per_unit_kopecks)
        with closing(open_db(self.db_path)) as conn:
            with transaction(conn):
                repo = CatalogRepository(conn)
                if repo.get_material(cmd.material_id) is None:
                    raise _not_found("material", cmd.material_id)
                repo.update_material(
                    material_id=cmd.material_id,
                    name=name,
                    unit=unit,
                    stock_thousandths=stock,
                    cost_per_unit_kopecks=cost,
                    is_active=1 if cmd.is_active else 0,
                )
                material = repo.get_material(cmd.material_id)
            if material is None:
                raise _not_found("material", cmd.material_id)
            return material

    def delete_material(self, material_id: int) -> None:
        with closing(open_db(self.db_path)) as conn:
            with transaction(conn):
                repo = CatalogRepository(conn)
                if repo.get_material(material_id) is None:
                    raise _not_found("material", material_id)
                error = _relations_error("material", repo.material_relation_counts(material_id))
                if error is not None:
                    raise error
                if repo.delete_material(material_id) == 0:
                    raise _not_found("material", material_id)

    # --- валидаторы ------------------------------------------------------
    @staticmethod
    def _validate_price(value: int) -> int:
        if not isinstance(value, int) or isinstance(value, bool) or value <= 0:
            raise AppError(
                ErrorCode.VALIDATION,
                "Цена услуги должна быть целым числом копеек больше нуля.",
            )
        return value

    @staticmethod
    def _validate_duration(value: int) -> int:
        if not isinstance(value, int) or isinstance(value, bool) or not (1 <= value <= 1440):
            raise AppError(
                ErrorCode.VALIDATION,
                "Длительность услуги должна быть целым числом от 1 до 1440 минут.",
            )
        return value

    @staticmethod
    def _validate_stock(value: int) -> int:
        if not isinstance(value, int) or isinstance(value, bool) or value < 0:
            raise AppError(
                ErrorCode.VALIDATION,
                "Остаток материала должен быть целым неотрицательным числом тысячных.",
            )
        return value

    @staticmethod
    def _validate_cost(value: int) -> int:
        if not isinstance(value, int) or isinstance(value, bool) or value < 0:
            raise AppError(
                ErrorCode.VALIDATION,
                "Цена материала должна быть целым неотрицательным числом копеек.",
            )
        return value
