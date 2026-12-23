"""AC-7: SQL-метасимволы и инъекционные строки являются данными."""

from __future__ import annotations

import unittest

from arm_salon.db.connection import EXPECTED_TABLES, table_names
from arm_salon.domain.commands import CreateRecordCommand
from arm_salon.services.catalog_service import CatalogService
from arm_salon.services.record_service import RecordService

from tests.support import DatabaseTestCase

MALICIOUS_NAME = "О'Коннор'); DROP TABLE client; --"
MALICIOUS_COMMENT = "'); DELETE FROM record; -- 100%"
NON_MATCHING_INJECTION = "' OR 1=1 --"


class Ac7SqlInjectionIntegrationTest(DatabaseTestCase):
    def _inject_fixture(self) -> tuple[int, int]:
        client = self.create_client(
            last_name=MALICIOUS_NAME, first_name="Иван", phone="+7 999 123-00-99"
        )
        service = self.create_service(price_kopecks=100_000, duration_minutes=30)
        master = self.create_master(service_ids=(service.id,))
        card = self.records.create(
            CreateRecordCommand(
                client_id=client.id,
                master_id=master.id,
                service_id=service.id,
                planned_start="2027-06-05T10:00:00",
                comment=MALICIOUS_COMMENT,
            )
        )
        return client.id, card.record_id

    def test_name_and_comment_are_stored_literally(self) -> None:
        client_id, record_id = self._inject_fixture()
        self.assertEqual(self.catalog.get_client(client_id).last_name, MALICIOUS_NAME)
        self.assertEqual(self.records.get_card(record_id).comment, MALICIOUS_COMMENT)

    def test_like_metacharacters_do_not_return_everything(self) -> None:
        client_id, record_id = self._inject_fixture()
        total_records = self.count("record")

        self.assertEqual(self.catalog.list_clients(search="%"), [])
        self.assertEqual(self.catalog.list_clients(search="_"), [])
        self.assertEqual(self.catalog.list_clients(search=NON_MATCHING_INJECTION), [])

        percent_matches = self.records.list_records(search="%")
        self.assertEqual(percent_matches.total_count, 1)
        self.assertEqual([card.record_id for card in percent_matches.rows], [record_id])
        self.assertLess(percent_matches.total_count, total_records)
        self.assertEqual(self.records.list_records(search="_").total_count, 0)
        self.assertEqual(
            self.records.list_records(search=NON_MATCHING_INJECTION).total_count, 0
        )

    def test_literal_metacharacter_text_can_be_found(self) -> None:
        client_id, _record_id = self._inject_fixture()
        clients = self.catalog.list_clients(search="DROP TABLE")
        self.assertEqual([row.client_id for row in clients], [client_id])
        self.assertEqual(
            [row.record_id for row in self.records.list_records(search="100%").rows],
            [_record_id],
        )

    def test_injection_does_not_change_schema_or_row_counts(self) -> None:
        records_before = self.count("record")
        clients_before = self.count("client")
        self._inject_fixture()
        # Выполняем «опасные» поисковые строки.
        self.catalog.list_clients(search=MALICIOUS_NAME)
        self.records.list_records(search=MALICIOUS_NAME)
        self.records.list_records(search=NON_MATCHING_INJECTION)

        with self.db() as conn:
            self.assertEqual(set(table_names(conn)), set(EXPECTED_TABLES))
            self.assertEqual(len(table_names(conn)), 10)
            self.assertEqual(conn.execute("PRAGMA integrity_check").fetchone()[0], "ok")
        self.assertEqual(self.count("record"), records_before + 1)
        self.assertEqual(self.count("client"), clients_before + 1)

    def test_injected_data_stays_intact_after_reopen(self) -> None:
        client_id, record_id = self._inject_fixture()
        records_before = self.count("record")

        reopened_catalog = CatalogService(self.db_path)
        reopened_records = RecordService(self.db_path)
        self.assertEqual(
            reopened_catalog.get_client(client_id).last_name, MALICIOUS_NAME
        )
        self.assertEqual(
            reopened_records.get_card(record_id).comment, MALICIOUS_COMMENT
        )
        with self.db() as conn:
            self.assertEqual(len(table_names(conn)), 10)
        self.assertEqual(self.count("record"), records_before)


if __name__ == "__main__":
    unittest.main()
