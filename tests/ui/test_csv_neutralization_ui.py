"""SEC-01 (UI): экран и БД хранят исходный текст, CSV — нейтрализованный."""

from __future__ import annotations

import csv
import io
import unittest
from pathlib import Path

from PyQt6.QtCore import QDate

from arm_salon.domain.commands import (
    CreateClientCommand,
    CreateRecordCommand,
    CreateServiceCommand,
)
from arm_salon.services.export_service import ExportService
from arm_salon.ui.models.report_table import REPORT_R1

from tests.ui.support import SeededUiCase


class CsvNeutralizationUiTest(SeededUiCase):
    def test_dangerous_text_is_raw_on_screen_and_in_db_but_escaped_in_csv(self) -> None:
        client = self.catalog.create_client(
            CreateClientCommand(
                last_name="=cmd",
                first_name="Клиент",
                phone="+7 999 888-77-61",
            )
        )
        service = self.catalog.create_service(
            CreateServiceCommand(
                name="+cmd",
                price_kopecks=100_000,
                duration_minutes=60,
            )
        )
        master = self.create_master(service_ids=(service.id,))
        card = self.records.create(
            CreateRecordCommand(
                client_id=client.id,
                master_id=master.id,
                service_id=service.id,
                planned_start="2026-12-20T10:00:00",
            )
        )
        self.assertEqual(card.status, "Запланирована")

        self.window.select_page(6)
        self.process()
        page = self.window.reports_page
        index = page.kind_combo.findData(REPORT_R1)
        self.assertGreaterEqual(index, 0)
        page.kind_combo.setCurrentIndex(index)
        page.from_edit.setDate(QDate(2026, 12, 20))
        page.to_edit.setDate(QDate(2026, 12, 20))
        self.process()

        self.assertEqual(page.model.rowCount(), 1)
        self.assertEqual(str(page.model.index(0, 2).data()), "=cmd Клиент")
        self.assertEqual(str(page.model.index(0, 5).data()), "+cmd")

        report = self.reports.record_report(
            date_from="2026-12-20T00:00:00",
            date_to="2026-12-21T00:00:00",
        )
        target = Path(self._tmp.name) / "neutralized-ui.csv"
        ExportService().export_csv(
            report,
            target,
            title="Р-1. Записи за период",
            period="20.12.2026 — 20.12.2026",
        )

        rows = list(
            csv.reader(
                io.StringIO(target.read_text(encoding="utf-8-sig")),
                delimiter=";",
            )
        )
        self.assertEqual(rows[4][2], "Клиент")
        self.assertEqual(rows[5][2], "'=cmd Клиент")
        self.assertEqual(rows[5][5], "'+cmd")

        # Экран после выгрузки и данные БД остаются исходными.
        page.refresh()
        self.process()
        self.assertEqual(str(page.model.index(0, 2).data()), "=cmd Клиент")
        self.assertEqual(
            self.scalar("SELECT last_name FROM client WHERE id = ?", (client.id,)),
            "=cmd",
        )
        self.assertEqual(
            self.scalar("SELECT name FROM service WHERE id = ?", (service.id,)),
            "+cmd",
        )


if __name__ == "__main__":
    unittest.main()
