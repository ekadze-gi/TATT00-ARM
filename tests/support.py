"""Общие помощники тестов среза 1.

Каждый тест получает собственную временную БД схемы v1, наполненную
детерминированными демо-данными. Часы зафиксированы на
``2026-12-08T10:00:00``; реальное время, сеть и файл ``var/salon.db``
не используются.
"""

from __future__ import annotations

import sys
import tempfile
import unittest
from contextlib import closing, contextmanager
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Callable, Iterator

_PROJECT_ROOT = Path(__file__).resolve().parents[1]
if str(_PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(_PROJECT_ROOT))

from arm_salon.db.connection import create_database, open_db
from arm_salon.db.seed_demo import seed_demo
from arm_salon.domain.clock import FixedClock
from arm_salon.domain.commands import (
    CreateClientCommand,
    CreateMasterCommand,
    CreateRecordCommand,
    CreateServiceCommand,
    SetMasterServicesCommand,
)
from arm_salon.domain.errors import AppError
from arm_salon.domain.models import Client, Master, RecordCard, Service
from arm_salon.services.catalog_service import CatalogService
from arm_salon.services.record_service import RecordService
from arm_salon.services.report_service import ReportService

FIXED_NOW = "2026-12-08T10:00:00"
WIDE_FROM = "0001-01-01T00:00:00"
WIDE_TO = "9999-12-31T23:59:59"


@dataclass(frozen=True)
class Booking:
    """Созданная в изолированном каталоге запись и её родители."""

    client: Client
    master: Master
    service: Service
    card: RecordCard

    @property
    def record_id(self) -> int:
        return self.card.record_id


class DatabaseTestCase(unittest.TestCase):
    """Базовая фикстура: временная БД + seed + FixedClock."""

    _client_seq = 0
    _service_seq = 0
    _master_seq = 0

    def setUp(self) -> None:
        self._tmp = tempfile.TemporaryDirectory(prefix="tattoo-arm-tests-")
        self.addCleanup(self._tmp.cleanup)
        self.db_path = Path(self._tmp.name) / "salon.db"
        create_database(self.db_path)
        with closing(open_db(self.db_path)) as conn:
            self.seed_summary = seed_demo(conn)
        self.clock = FixedClock(FIXED_NOW)
        self.catalog = CatalogService(self.db_path, self.clock)
        self.records = RecordService(self.db_path, self.clock)
        self.reports = ReportService(self.db_path, self.clock)
        self._client_seq = 0
        self._service_seq = 0
        self._master_seq = 0

    # --- инфраструктура -------------------------------------------------
    @contextmanager
    def db(self) -> Iterator[Any]:
        with closing(open_db(self.db_path)) as conn:
            yield conn

    def scalar(self, sql: str, params: Any = ()) -> Any:
        with self.db() as conn:
            row = conn.execute(sql, params).fetchone()
        return row[0] if row is not None else None

    def count(self, table: str) -> int:
        # Имена таблиц — только литералы тестов, не пользовательский ввод.
        return int(self.scalar(f"SELECT COUNT(*) FROM {table}") or 0)

    def assert_app_error(
        self, code: str, func: Callable[..., object], *args: Any, **kwargs: Any
    ) -> AppError:
        with self.assertRaises(AppError) as ctx:
            func(*args, **kwargs)
        self.assertEqual(ctx.exception.code, code)
        return ctx.exception

    # --- фабрики --------------------------------------------------------
    def create_client(
        self,
        *,
        last_name: str = "Тестов",
        first_name: str = "Клиент",
        phone: str | None = None,
    ) -> Client:
        if phone is None:
            self._client_seq += 1
            phone = f"+7 999 000-00-{self._client_seq:02d}"
        return self.catalog.create_client(
            CreateClientCommand(last_name=last_name, first_name=first_name, phone=phone)
        )

    def create_service(
        self,
        *,
        name: str | None = None,
        price_kopecks: int = 200_000,
        duration_minutes: int = 60,
    ) -> Service:
        if name is None:
            self._service_seq += 1
            name = f"Тест-услуга {self._service_seq}"
        return self.catalog.create_service(
            CreateServiceCommand(
                name=name,
                price_kopecks=price_kopecks,
                duration_minutes=duration_minutes,
            )
        )

    def create_master(
        self, *, service_ids: tuple[int, ...] = (), is_active: bool = True
    ) -> Master:
        self._master_seq += 1
        master = self.catalog.create_master(
            CreateMasterCommand(
                last_name=f"Тестов-{self._master_seq}",
                first_name="Мастер",
                is_active=is_active,
            )
        )
        if service_ids:
            self.catalog.set_master_services(
                SetMasterServicesCommand(master.id, tuple(service_ids))
            )
        return master

    def make_booking(
        self,
        *,
        planned_start: str,
        price_kopecks: int = 200_000,
        duration_minutes: int = 60,
        comment: str | None = None,
    ) -> Booking:
        """Изолированные клиент/мастер/услуга и запись в статусе «Запланирована»."""

        client = self.create_client()
        service = self.create_service(
            price_kopecks=price_kopecks, duration_minutes=duration_minutes
        )
        master = self.create_master(service_ids=(service.id,))
        card = self.records.create(
            CreateRecordCommand(
                client_id=client.id,
                master_id=master.id,
                service_id=service.id,
                planned_start=planned_start,
                comment=comment,
            )
        )
        return Booking(client=client, master=master, service=service, card=card)
