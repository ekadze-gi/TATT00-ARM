"""Репозиторий клиентов, мастеров, услуг, материалов и допусков."""

from __future__ import annotations

from typing import Any

from arm_salon.db.sql_loader import escape_like, load_sql, render_order_by
from arm_salon.domain.models import (
    Client,
    ClientListItem,
    Master,
    Material,
    Service,
    Sketch,
)

from .base import BaseRepository

_CLIENT_COLUMNS = "id, last_name, first_name, middle_name, phone, comment, created_at"
_MASTER_COLUMNS = (
    "id, last_name, first_name, middle_name, phone, specialization, is_active, created_at"
)
_SERVICE_COLUMNS = "id, name, price_kopecks, duration_minutes, description, is_active, created_at"
_MATERIAL_COLUMNS = (
    "id, name, unit, stock_thousandths, cost_per_unit_kopecks, is_active, created_at"
)


class CatalogRepository(BaseRepository):
    # --- клиенты ---------------------------------------------------------
    def get_client(self, client_id: int) -> Client | None:
        row = self.one(f"SELECT {_CLIENT_COLUMNS} FROM client WHERE id = ?", (client_id,))
        return Client.from_row(row) if row is not None else None

    def list_clients(
        self,
        *,
        search: str | None = None,
        sort: str | None = None,
        direction: str | None = None,
    ) -> list[ClientListItem]:
        sql = render_order_by(load_sql("SQL-02"), "SQL-02", sort, direction)
        rows = self.all(sql, {"search": escape_like(search)})
        return [ClientListItem.from_row(row) for row in rows]

    def clients_without_records(self) -> list[dict[str, Any]]:
        rows = self.all(load_sql("SQL-09"))
        return [dict(row) for row in rows]

    def insert_client(
        self,
        *,
        last_name: str,
        first_name: str,
        middle_name: str | None,
        phone: str,
        comment: str | None,
        created_at: str,
    ) -> int:
        cursor = self.execute(
            "INSERT INTO client "
            "(last_name, first_name, middle_name, phone, comment, created_at) "
            "VALUES (?, ?, ?, ?, ?, ?)",
            (last_name, first_name, middle_name, phone, comment, created_at),
        )
        return int(cursor.lastrowid)

    def update_client(
        self,
        *,
        client_id: int,
        last_name: str,
        first_name: str,
        middle_name: str | None,
        phone: str,
        comment: str | None,
    ) -> int:
        cursor = self.execute(
            "UPDATE client SET last_name = ?, first_name = ?, middle_name = ?, "
            "phone = ?, comment = ? WHERE id = ?",
            (last_name, first_name, middle_name, phone, comment, client_id),
        )
        return int(cursor.rowcount)

    def delete_client(self, client_id: int) -> int:
        cursor = self.execute("DELETE FROM client WHERE id = ?", (client_id,))
        return int(cursor.rowcount)

    def client_relation_counts(self, client_id: int) -> dict[str, int]:
        return {
            "record": int(
                self.scalar("SELECT COUNT(*) FROM record WHERE client_id = ?", (client_id,)) or 0
            ),
            "sketch": int(
                self.scalar("SELECT COUNT(*) FROM sketch WHERE client_id = ?", (client_id,)) or 0
            ),
        }

    # --- мастера ---------------------------------------------------------
    def get_master(self, master_id: int) -> Master | None:
        row = self.one(f"SELECT {_MASTER_COLUMNS} FROM master WHERE id = ?", (master_id,))
        return Master.from_row(row) if row is not None else None

    def list_masters(self, *, only_active: bool = False) -> list[Master]:
        sql = f"SELECT {_MASTER_COLUMNS} FROM master"
        if only_active:
            sql += " WHERE is_active = 1"
        sql += " ORDER BY last_name, first_name, id"
        return [Master.from_row(row) for row in self.all(sql)]

    def insert_master(
        self,
        *,
        last_name: str,
        first_name: str,
        middle_name: str | None,
        phone: str | None,
        specialization: str | None,
        is_active: int,
        created_at: str,
    ) -> int:
        cursor = self.execute(
            "INSERT INTO master "
            "(last_name, first_name, middle_name, phone, specialization, is_active, created_at) "
            "VALUES (?, ?, ?, ?, ?, ?, ?)",
            (
                last_name,
                first_name,
                middle_name,
                phone,
                specialization,
                is_active,
                created_at,
            ),
        )
        return int(cursor.lastrowid)

    def update_master(
        self,
        *,
        master_id: int,
        last_name: str,
        first_name: str,
        middle_name: str | None,
        phone: str | None,
        specialization: str | None,
        is_active: int,
    ) -> int:
        cursor = self.execute(
            "UPDATE master SET last_name = ?, first_name = ?, middle_name = ?, "
            "phone = ?, specialization = ?, is_active = ? WHERE id = ?",
            (
                last_name,
                first_name,
                middle_name,
                phone,
                specialization,
                is_active,
                master_id,
            ),
        )
        return int(cursor.rowcount)

    def delete_master(self, master_id: int) -> int:
        cursor = self.execute("DELETE FROM master WHERE id = ?", (master_id,))
        return int(cursor.rowcount)

    def master_relation_counts(self, master_id: int) -> dict[str, int]:
        return {
            "record": int(
                self.scalar("SELECT COUNT(*) FROM record WHERE master_id = ?", (master_id,)) or 0
            ),
            "master_service": int(
                self.scalar(
                    "SELECT COUNT(*) FROM master_service WHERE master_id = ?", (master_id,)
                )
                or 0
            ),
        }

    def is_master_allowed(self, master_id: int, service_id: int) -> bool:
        row = self.one(
            "SELECT 1 FROM master_service AS ms "
            "JOIN master AS m ON m.id = ms.master_id "
            "WHERE ms.master_id = ? AND ms.service_id = ? AND m.is_active = 1",
            (master_id, service_id),
        )
        return row is not None

    def list_allowed_masters(self, service_id: int) -> list[dict[str, Any]]:
        rows = self.all(load_sql("SQL-04"), {"service_id": service_id})
        return [dict(row) for row in rows]

    def list_master_services(self, master_id: int) -> list[int]:
        rows = self.all(
            "SELECT service_id FROM master_service WHERE master_id = ? ORDER BY service_id",
            (master_id,),
        )
        return [int(row[0]) for row in rows]

    def replace_master_services(self, master_id: int, service_ids: list[int]) -> None:
        self.execute("DELETE FROM master_service WHERE master_id = ?", (master_id,))
        if service_ids:
            self.execute_many(
                "INSERT INTO master_service (master_id, service_id) VALUES (?, ?)",
                [(master_id, service_id) for service_id in service_ids],
            )

    # --- услуги ----------------------------------------------------------
    def get_service(self, service_id: int) -> Service | None:
        row = self.one(f"SELECT {_SERVICE_COLUMNS} FROM service WHERE id = ?", (service_id,))
        return Service.from_row(row) if row is not None else None

    def list_services(self, *, only_active: bool = False) -> list[Service]:
        sql = f"SELECT {_SERVICE_COLUMNS} FROM service"
        if only_active:
            sql += " WHERE is_active = 1"
        sql += " ORDER BY name, id"
        return [Service.from_row(row) for row in self.all(sql)]

    def insert_service(
        self,
        *,
        name: str,
        price_kopecks: int,
        duration_minutes: int,
        description: str | None,
        is_active: int,
        created_at: str,
    ) -> int:
        cursor = self.execute(
            "INSERT INTO service "
            "(name, price_kopecks, duration_minutes, description, is_active, created_at) "
            "VALUES (?, ?, ?, ?, ?, ?)",
            (name, price_kopecks, duration_minutes, description, is_active, created_at),
        )
        return int(cursor.lastrowid)

    def update_service(
        self,
        *,
        service_id: int,
        name: str,
        price_kopecks: int,
        duration_minutes: int,
        description: str | None,
        is_active: int,
    ) -> int:
        cursor = self.execute(
            "UPDATE service SET name = ?, price_kopecks = ?, duration_minutes = ?, "
            "description = ?, is_active = ? WHERE id = ?",
            (
                name,
                price_kopecks,
                duration_minutes,
                description,
                is_active,
                service_id,
            ),
        )
        return int(cursor.rowcount)

    def delete_service(self, service_id: int) -> int:
        cursor = self.execute("DELETE FROM service WHERE id = ?", (service_id,))
        return int(cursor.rowcount)

    def service_relation_counts(self, service_id: int) -> dict[str, int]:
        return {
            "record": int(
                self.scalar("SELECT COUNT(*) FROM record WHERE service_id = ?", (service_id,)) or 0
            ),
            "master_service": int(
                self.scalar(
                    "SELECT COUNT(*) FROM master_service WHERE service_id = ?", (service_id,)
                )
                or 0
            ),
        }

    # --- материалы -------------------------------------------------------
    def get_material(self, material_id: int) -> Material | None:
        row = self.one(f"SELECT {_MATERIAL_COLUMNS} FROM material WHERE id = ?", (material_id,))
        return Material.from_row(row) if row is not None else None

    def list_materials(self, *, only_active: bool = False) -> list[Material]:
        sql = f"SELECT {_MATERIAL_COLUMNS} FROM material"
        if only_active:
            sql += " WHERE is_active = 1"
        sql += " ORDER BY name, id"
        return [Material.from_row(row) for row in self.all(sql)]

    def insert_material(
        self,
        *,
        name: str,
        unit: str,
        stock_thousandths: int,
        cost_per_unit_kopecks: int,
        is_active: int,
        created_at: str,
    ) -> int:
        cursor = self.execute(
            "INSERT INTO material "
            "(name, unit, stock_thousandths, cost_per_unit_kopecks, is_active, created_at) "
            "VALUES (?, ?, ?, ?, ?, ?)",
            (
                name,
                unit,
                stock_thousandths,
                cost_per_unit_kopecks,
                is_active,
                created_at,
            ),
        )
        return int(cursor.lastrowid)

    def update_material(
        self,
        *,
        material_id: int,
        name: str,
        unit: str,
        stock_thousandths: int,
        cost_per_unit_kopecks: int,
        is_active: int,
    ) -> int:
        cursor = self.execute(
            "UPDATE material SET name = ?, unit = ?, stock_thousandths = ?, "
            "cost_per_unit_kopecks = ?, is_active = ? WHERE id = ?",
            (
                name,
                unit,
                stock_thousandths,
                cost_per_unit_kopecks,
                is_active,
                material_id,
            ),
        )
        return int(cursor.rowcount)

    def delete_material(self, material_id: int) -> int:
        cursor = self.execute("DELETE FROM material WHERE id = ?", (material_id,))
        return int(cursor.rowcount)

    def material_relation_counts(self, material_id: int) -> dict[str, int]:
        return {
            "material_expense": int(
                self.scalar(
                    "SELECT COUNT(*) FROM material_expense WHERE material_id = ?",
                    (material_id,),
                )
                or 0
            )
        }

    # --- эскизы ----------------------------------------------------------
    def insert_sketch(
        self,
        *,
        client_id: int,
        title: str,
        description: str | None,
        created_at: str,
    ) -> int:
        cursor = self.execute(
            "INSERT INTO sketch (client_id, title, description, created_at) "
            "VALUES (?, ?, ?, ?)",
            (client_id, title, description, created_at),
        )
        return int(cursor.lastrowid)

    def list_sketches(self, client_id: int) -> list[Sketch]:
        rows = self.all(
            "SELECT id, client_id, title, description, created_at "
            "FROM sketch WHERE client_id = ? ORDER BY id",
            (client_id,),
        )
        return [Sketch.from_row(row) for row in rows]

    def get_sketch(self, sketch_id: int) -> Sketch | None:
        row = self.one(
            "SELECT id, client_id, title, description, created_at "
            "FROM sketch WHERE id = ?",
            (sketch_id,),
        )
        return Sketch.from_row(row) if row is not None else None
