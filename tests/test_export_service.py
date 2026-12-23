"""AC-25 (сервис): CSV, атомарность, ошибки пути и неизменность БД."""

from __future__ import annotations

import csv
import io
import unittest
from pathlib import Path
from unittest import mock

from arm_salon.services import export_service
from arm_salon.services.export_service import (
    EXPORT_FAILED,
    REPORT_EMPTY,
    ExportService,
    ReportDocument,
)

from tests.support import DatabaseTestCase

R2_HEADERS = (
    "Группа",
    "Количество",
    "Выручка",
    "Средний чек",
    "Себестоимость материалов",
    "Маржа",
)
R2_SINGLE_DAY_ROW = (
    "Ёлкин Артём Викторович",
    "1",
    "18 000,00 ₽",
    "18 000,00 ₽",
    "329,75 ₽",
    "17 670,25 ₽",
)


def parse_csv(path: Path) -> list[list[str]]:
    return list(
        csv.reader(
            io.StringIO(path.read_text(encoding="utf-8-sig")),
            delimiter=";",
        )
    )


class Ac25ExportServiceTest(DatabaseTestCase):
    def setUp(self) -> None:
        super().setUp()
        self.tmp = Path(self._tmp.name)
        self.service = ExportService()

    def _document(self) -> ReportDocument:
        return ReportDocument(
            title="Р-2. Сводка по мастерам",
            period="01.01.2026 — 31.12.2026",
            filters=("Мастер: Все мастера", "Статус: Все статусы"),
            columns=("Группа", "Выручка"),
            rows=(("Ёлкин Артём Викторович", "18 000,00 ₽"),),
            totals=(("Σ выручка", "18 000,00 ₽"),),
        )

    def test_csv_has_bom_crlf_semicolon_and_cyrillic(self) -> None:
        target = self.tmp / "report.csv"
        result = self.service.export_csv(self._document(), target)

        self.assertEqual(result.rows_written, 1)
        self.assertTrue(target.is_file())
        raw = target.read_bytes()
        self.assertTrue(raw.startswith(b"\xef\xbb\xbf"), "CSV должен начинаться с BOM")
        self.assertEqual(
            raw.count(b"\n"),
            raw.count(b"\r\n"),
            "Все переводы строк в CSV должны быть CRLF",
        )
        self.assertIn("Ёлкин".encode("utf-8"), raw)
        self.assertIn("₽".encode("utf-8"), raw)

        rows = parse_csv(target)
        self.assertEqual(rows[0], ["Р-2. Сводка по мастерам"])
        self.assertEqual(rows[1], ["Период", "01.01.2026 — 31.12.2026"])
        self.assertEqual(rows[2], ["Фильтры", "Мастер: Все мастера; Статус: Все статусы"])
        self.assertEqual(rows[3], [])
        self.assertEqual(rows[4], ["Группа", "Выручка"])
        self.assertEqual(rows[5], ["Ёлкин Артём Викторович", "18 000,00 ₽"])
        self.assertEqual(rows[-1], ["Σ выручка", "18 000,00 ₽"])

    def test_real_report_rows_are_exported_with_screen_precision(self) -> None:
        report = self.reports.by_master(
            date_from="2026-08-15T00:00:00",
            date_to="2026-08-16T00:00:00",
        )
        target = self.tmp / "by-master.csv"
        self.service.export_csv(
            report,
            target,
            title="Р-2. Сводка по мастерам",
            period="15.08.2026 — 15.08.2026",
            filters=("Группировка: по мастерам",),
        )

        rows = parse_csv(target)
        self.assertEqual(rows[0], ["Р-2. Сводка по мастерам"])
        self.assertEqual(rows[1], ["Период", "15.08.2026 — 15.08.2026"])
        self.assertEqual(rows[2], ["Фильтры", "Группировка: по мастерам"])
        self.assertEqual(rows[4], list(R2_HEADERS))
        self.assertEqual(tuple(rows[5]), R2_SINGLE_DAY_ROW)
        self.assertIn(["Σ выручка", "18 000,00 ₽"], rows)
        self.assertIn(["Средний чек", "18 000,00 ₽"], rows)
        self.assertIn(["Σ себестоимость", "329,75 ₽"], rows)
        self.assertIn(["Σ маржа", "17 670,25 ₽"], rows)

    def test_empty_report_is_rejected_and_creates_no_file(self) -> None:
        empty = self.reports.by_master(
            date_from="1900-01-01T00:00:00",
            date_to="1900-01-02T00:00:00",
        )
        target = self.tmp / "empty.csv"
        error = self.assert_app_error(
            REPORT_EMPTY, self.service.export_csv, empty, target
        )

        self.assertEqual(error.message, "В отчёте нет данных для экспорта.")
        self.assertFalse(target.exists())
        self.assertEqual(list(self.tmp.glob(".*.tmp")), [])

    def test_missing_parent_folder_is_rejected_and_creates_no_file(self) -> None:
        target = self.tmp / "missing-folder" / "report.csv"
        error = self.assert_app_error(
            EXPORT_FAILED, self.service.export_csv, self._document(), target
        )

        self.assertIn("папк", error.message.casefold())
        self.assertFalse(target.parent.exists())
        self.assertFalse(target.exists())
        self.assertEqual(list(self.tmp.glob(".*.tmp")), [])

    def test_directory_target_is_rejected_and_remains_a_directory(self) -> None:
        error = self.assert_app_error(
            EXPORT_FAILED, self.service.export_csv, self._document(), self.tmp
        )

        self.assertEqual(error.message, "Укажите файл, а не папку.")
        self.assertTrue(self.tmp.is_dir())
        self.assertEqual(list(self.tmp.glob(".*.tmp")), [])

    def test_failed_atomic_replace_keeps_old_file_and_removes_temp(self) -> None:
        target = self.tmp / "existing.csv"
        old_content = "старый отчёт\r\n".encode("utf-8")
        target.write_bytes(old_content)

        with mock.patch.object(
            export_service.os, "replace", side_effect=OSError("disk full")
        ):
            error = self.assert_app_error(
                EXPORT_FAILED, self.service.export_csv, self._document(), target
            )

        self.assertEqual(target.read_bytes(), old_content)
        self.assertIn("Не удалось сохранить отчёт", error.message)
        self.assertEqual(list(self.tmp.glob(".*.tmp")), [])

    def test_export_does_not_change_database(self) -> None:
        tables = ("record", "record_history", "payment", "material_expense")
        before = {table: self.count(table) for table in tables}

        report = self.reports.by_master()
        self.service.export_csv(report, self.tmp / "report.csv")

        after = {table: self.count(table) for table in tables}
        self.assertEqual(after, before)


if __name__ == "__main__":
    unittest.main()
