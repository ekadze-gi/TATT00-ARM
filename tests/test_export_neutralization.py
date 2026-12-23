"""SEC-01: нейтрализация формул в текстовых CSV-ячейках без порчи данных."""

from __future__ import annotations

import csv
import io
import unittest
from pathlib import Path

from arm_salon.services.export_service import (
    COLUMN_DATETIME,
    COLUMN_INT,
    COLUMN_MONEY,
    COLUMN_PHONE,
    ExportService,
    ReportDocument,
    neutralize_csv_cell,
)

from tests.support import DatabaseTestCase

DANGEROUS_VALUES = (
    "=cmd",
    "+cmd",
    "-cmd",
    "@cmd",
    "\t=cmd",
    "\r=cmd",
    "  +cmd",
    "  \t@cmd",
)


class Sec01NeutralizeCellTest(unittest.TestCase):
    def test_dangerous_prefixes_are_neutralized_and_leading_spaces_kept(self) -> None:
        for value in DANGEROUS_VALUES:
            with self.subTest(value=value):
                result = neutralize_csv_cell(value)
                self.assertEqual(result, "'" + value)
                self.assertEqual(result[1:], value)

    def test_safe_text_and_non_text_columns_are_unchanged(self) -> None:
        for value in ("cmd=1", "  обычный текст", "O'Коннор", "", "—"):
            with self.subTest(value=value):
                self.assertEqual(neutralize_csv_cell(value), value)

        unchanged = (
            ("+7 (999) 123-45-67", COLUMN_PHONE),
            ("-1 000,00 ₽", COLUMN_MONEY),
            ("-2026-12-08T10:00:00", COLUMN_DATETIME),
            ("-7", COLUMN_INT),
            ("=cmd", COLUMN_INT),
        )
        for value, kind in unchanged:
            with self.subTest(value=value, kind=kind):
                self.assertEqual(neutralize_csv_cell(value, kind), value)


class Sec01CsvExportIntegrationTest(DatabaseTestCase):
    def setUp(self) -> None:
        super().setUp()
        self.tmp = Path(self._tmp.name)
        self.service = ExportService()

    def _document(self) -> ReportDocument:
        return ReportDocument(
            title="Р-1. Записи за период",
            period="01.12.2026 — 31.12.2026",
            filters=("Мастер: Все мастера", "Статус: Все статусы"),
            columns=(
                "Клиент",
                "Мастер",
                "Услуга",
                "Статус",
                "Группа",
                "Тип",
                "Телефон",
                "Оплачено",
                "Дата/время",
                "№",
                "Количество",
                "Дней",
            ),
            rows=(
                (
                    "=cmd",
                    "  +cmd",
                    "\t=cmd",
                    "\r=cmd",
                    "  \t@cmd",
                    "@cmd",
                    "+7 (999) 123-45-67",
                    "-1 000,00 ₽",
                    "-2026-12-08T10:00:00",
                    "-7",
                    "-3",
                    "-2",
                ),
                (
                    "-cmd",
                    "+cmd",
                    "=cmd",
                    "@cmd",
                    "\t=cmd",
                    "\r=cmd",
                    "+7 (900) 200-00-02",
                    "0,00 ₽",
                    "2026-12-08T10:00:00",
                    "8",
                    "4",
                    "1",
                ),
                (
                    "Иванов",
                    "Петров",
                    "Тату-реализм",
                    "Завершена",
                    "Группа A",
                    "Долг",
                    "+7 (900) 200-00-03",
                    "1 000,00 ₽",
                    "2026-12-08T11:00:00",
                    "1",
                    "2",
                    "3",
                ),
            ),
            totals=(("Σ оплачено", "-1 000,00 ₽"), ("Количество", "3")),
        )

    def test_csv_neutralizes_only_text_cells_and_keeps_structure(self) -> None:
        document = self._document()
        rows_before = document.rows
        target = self.tmp / "neutralized.csv"
        before_counts = {
            table: self.count(table)
            for table in ("record", "payment", "material_expense", "record_history")
        }

        result = self.service.export_csv(document, target)

        raw = target.read_bytes()
        self.assertTrue(raw.startswith(b"\xef\xbb\xbf"), "CSV должен начинаться с BOM")
        self.assertEqual(
            raw.count(b"\n"),
            raw.count(b"\r\n"),
            "Все переводы строк в CSV должны быть CRLF",
        )
        self.assertIn(b";", raw)

        rows = list(
            csv.reader(io.StringIO(raw.decode("utf-8-sig")), delimiter=";")
        )
        self.assertEqual(rows[0], ["Р-1. Записи за период"])
        self.assertEqual(rows[1], ["Период", "01.12.2026 — 31.12.2026"])
        self.assertEqual(
            rows[2], ["Фильтры", "Мастер: Все мастера; Статус: Все статусы"]
        )
        self.assertEqual(rows[3], [])
        self.assertEqual(rows[4], list(document.columns))

        self.assertEqual(
            rows[5],
            [
                "'=cmd",
                "'  +cmd",
                "'\t=cmd",
                "'\r=cmd",
                "'  \t@cmd",
                "'@cmd",
                "+7 (999) 123-45-67",
                "-1 000,00 ₽",
                "-2026-12-08T10:00:00",
                "-7",
                "-3",
                "-2",
            ],
        )
        self.assertEqual(
            rows[6],
            [
                "'-cmd",
                "'+cmd",
                "'=cmd",
                "'@cmd",
                "'\t=cmd",
                "'\r=cmd",
                "+7 (900) 200-00-02",
                "0,00 ₽",
                "2026-12-08T10:00:00",
                "8",
                "4",
                "1",
            ],
        )
        self.assertEqual(
            rows[7],
            [
                "Иванов",
                "Петров",
                "Тату-реализм",
                "Завершена",
                "Группа A",
                "Долг",
                "+7 (900) 200-00-03",
                "1 000,00 ₽",
                "2026-12-08T11:00:00",
                "1",
                "2",
                "3",
            ],
        )
        self.assertEqual(rows[8], [])
        self.assertEqual(rows[9], ["Итоги"])
        self.assertEqual(rows[10], ["Σ оплачено", "-1 000,00 ₽"])
        self.assertEqual(rows[11], ["Количество", "3"])
        self.assertEqual(result.rows_written, 3)

        # Выгрузка не меняет ни исходный документ, ни данные БД.
        self.assertEqual(document.rows, rows_before)
        self.assertEqual(
            {table: self.count(table) for table in before_counts}, before_counts
        )


if __name__ == "__main__":
    unittest.main()
