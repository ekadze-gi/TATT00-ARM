"""AC-12: удаление записей и защита связанных родителей."""

from __future__ import annotations

import sqlite3
import unittest

from arm_salon.domain.enums import RecordStatus
from arm_salon.domain.errors import ErrorCode

from tests.support import DatabaseTestCase

P = RecordStatus.PLANNED.value
D = RecordStatus.COMPLETED.value


class Ac12DeletionIntegrationTest(DatabaseTestCase):
    def test_delete_client_with_relations_reports_type_and_count(self) -> None:
        expected = {
            "record": self.scalar(
                "SELECT COUNT(*) FROM record WHERE client_id = 1"
            ),
            "sketch": self.scalar("SELECT COUNT(*) FROM sketch WHERE client_id = 1"),
        }
        error = self.assert_app_error(
            ErrorCode.HAS_RELATIONS, self.catalog.delete_client, 1
        )
        self.assertEqual(error.details["entity"], "client")
        self.assertEqual(error.details["relations"], expected)
        self.assertTrue(all(value > 0 for value in expected.values()))
        self.assertEqual(self.catalog.get_client(1).id, 1)

    def test_delete_master_with_relations_reports_type_and_count(self) -> None:
        expected = {
            "record": self.scalar(
                "SELECT COUNT(*) FROM record WHERE master_id = 1"
            ),
            "master_service": self.scalar(
                "SELECT COUNT(*) FROM master_service WHERE master_id = 1"
            ),
        }
        error = self.assert_app_error(
            ErrorCode.HAS_RELATIONS, self.catalog.delete_master, 1
        )
        self.assertEqual(error.details["entity"], "master")
        self.assertEqual(error.details["relations"], expected)
        self.assertTrue(all(value > 0 for value in expected.values()))

    def test_delete_service_with_relations_reports_type_and_count(self) -> None:
        expected = {
            "record": self.scalar(
                "SELECT COUNT(*) FROM record WHERE service_id = 1"
            ),
            "master_service": self.scalar(
                "SELECT COUNT(*) FROM master_service WHERE service_id = 1"
            ),
        }
        error = self.assert_app_error(
            ErrorCode.HAS_RELATIONS, self.catalog.delete_service, 1
        )
        self.assertEqual(error.details["entity"], "service")
        self.assertEqual(error.details["relations"], expected)
        self.assertTrue(all(value > 0 for value in expected.values()))

    def test_delete_material_with_relations_reports_type_and_count(self) -> None:
        expected = {
            "material_expense": self.scalar(
                "SELECT COUNT(*) FROM material_expense WHERE material_id = 1"
            )
        }
        error = self.assert_app_error(
            ErrorCode.HAS_RELATIONS, self.catalog.delete_material, 1
        )
        self.assertEqual(error.details["entity"], "material")
        self.assertEqual(error.details["relations"], expected)
        self.assertGreater(expected["material_expense"], 0)

    def test_delete_unlinked_client_removes_it(self) -> None:
        client = self.create_client()
        clients_before = self.count("client")
        self.catalog.delete_client(client.id)
        self.assert_app_error(ErrorCode.NOT_FOUND, self.catalog.get_client, client.id)
        self.assertEqual(self.count("client"), clients_before - 1)

    def test_delete_unlinked_material_removes_it(self) -> None:
        materials_before = self.count("material")
        self.catalog.delete_material(6)  # материал 6 не используется в seed
        self.assert_app_error(ErrorCode.NOT_FOUND, self.catalog.get_material, 6)
        self.assertEqual(self.count("material"), materials_before - 1)

    def test_delete_planned_clean_record_removes_it(self) -> None:
        booking = self.make_booking(planned_start="2026-12-20T10:00:00")
        records_before = self.count("record")
        self.records.delete(booking.record_id)
        self.assert_app_error(ErrorCode.NOT_FOUND, self.records.get_card, booking.record_id)
        self.assertEqual(self.count("record"), records_before - 1)

    def test_delete_non_planned_record_is_refused(self) -> None:
        error = self.assert_app_error(
            ErrorCode.RECORD_NOT_DELETABLE, self.records.delete, 1
        )
        self.assertEqual(error.details["record_id"], 1)
        self.assertEqual(error.details["status"], D)
        self.assertEqual(self.records.get_card(1).status, D)

    def test_delete_planned_record_with_relations_is_refused(self) -> None:
        # 1) платёж
        with_payment = self.make_booking(planned_start="2026-12-20T10:00:00")
        self.records.add_payment(with_payment.record_id, 100)
        self._assert_delete_refused(with_payment.record_id, {"payment": 1})

        # 2) расход материала
        with_material = self.make_booking(planned_start="2026-12-21T10:00:00")
        with self.db() as conn:
            conn.execute(
                "INSERT INTO material_expense "
                "(record_id, material_id, quantity_thousandths, unit_cost_kopecks, "
                " total_cost_kopecks, created_at) "
                "VALUES (?, 1, 1000, 850, 850, '2026-12-20T10:00:00')",
                (with_material.record_id,),
            )
        self._assert_delete_refused(
            with_material.record_id, {"material_expense": 1}
        )

        # 3) история
        with_history = self.make_booking(planned_start="2026-12-22T10:00:00")
        with self.db() as conn:
            conn.execute(
                "INSERT INTO record_history "
                "(record_id, from_status, to_status, changed_at, comment) "
                "VALUES (?, NULL, ?, '2026-12-20T10:00:00', 'fixture')",
                (with_history.record_id, P),
            )
        self._assert_delete_refused(
            with_history.record_id, {"record_history": 1}
        )

    def _assert_delete_refused(
        self, record_id: int, expected_relations: dict[str, int]
    ) -> None:
        error = self.assert_app_error(
            ErrorCode.HAS_RELATIONS, self.records.delete, record_id
        )
        self.assertEqual(error.details["record_id"], record_id)
        self.assertEqual(error.details["relations"], expected_relations)
        self.assertEqual(self.records.get_card(record_id).status, P)

    def test_direct_delete_of_parent_is_rejected_by_foreign_key(self) -> None:
        parents = (("client", 1), ("master", 1), ("service", 1), ("material", 1))
        with self.db() as conn:
            for table, parent_id in parents:
                with self.subTest(table=table):
                    with self.assertRaises(sqlite3.IntegrityError):
                        conn.execute(
                            f"DELETE FROM {table} WHERE id = ?", (parent_id,)
                        )
                    self.assertEqual(
                        conn.execute(
                            f"SELECT COUNT(*) FROM {table} WHERE id = ?", (parent_id,)
                        ).fetchone()[0],
                        1,
                    )
            self.assertEqual(conn.execute("PRAGMA foreign_key_check").fetchall(), [])


if __name__ == "__main__":
    unittest.main()
