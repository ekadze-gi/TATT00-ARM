"""AC-25 (диалог): пустой отчёт, отмена и недоступный путь не создают файл."""

from __future__ import annotations

import tempfile
import unittest
from pathlib import Path

from PyQt6.QtWidgets import QLabel

from arm_salon.services.export_service import ExportService, ReportDocument
from arm_salon.ui.dialogs.export_dialog import ExportDialog
from tests.ui.support import UiCase, assert_no_forbidden_text

EMPTY_ERROR = "В отчёте нет данных для экспорта."
PATH_ERROR = (
    "Не удалось сохранить отчёт в файл. "
    "Проверьте путь и попробуйте ещё раз."
)


class Ac25ExportDialogTest(UiCase):
    def setUp(self) -> None:
        super().setUp()
        self._tmp = tempfile.TemporaryDirectory(prefix="tattoo-export-dialog-")
        self.addCleanup(self._tmp.cleanup)
        self.tmp = Path(self._tmp.name)
        self.service = ExportService()

    def _document(self, *, rows: tuple[tuple[str, ...], ...] | None = None):
        if rows is None:
            rows = (("Ёлкин Артём Викторович", "18 000,00 ₽"),)
        return ReportDocument(
            title="Р-2. Сводка по мастерам",
            period="01.01.2026 — 31.12.2026",
            filters=("Мастер: Все мастера",),
            columns=("Группа", "Выручка"),
            rows=rows,
            totals=(("Σ выручка", "18 000,00 ₽"),),
        )

    def _show(self, document: ReportDocument) -> ExportDialog:
        dialog = ExportDialog(document, service=self.service)
        dialog.show()
        dialog.activateWindow()
        self.process()
        self.addCleanup(self._dispose_dialog, dialog)
        return dialog

    def _dispose_dialog(self, dialog: ExportDialog) -> None:
        if dialog.isVisible():
            dialog.reject()
        dialog.close()
        dialog.deleteLater()
        self.process()

    def _temp_artifacts(self) -> list[Path]:
        return list(self.tmp.glob(".*.tmp"))

    def test_ac25_empty_report_shows_message_and_creates_no_file(self) -> None:
        dialog = self._show(self._document(rows=()))
        target = self.tmp / "empty.csv"
        dialog.path_edit.setText(str(target))

        dialog.primary_button.click()
        self.process()

        self.assertEqual(dialog.error_label.text(), EMPTY_ERROR)
        self.assertEqual(dialog.result(), 0)
        self.assertFalse(target.exists())
        self.assertEqual(self._temp_artifacts(), [])

    def test_ac25_cancel_button_creates_no_file(self) -> None:
        dialog = self._show(self._document())
        target = self.tmp / "cancelled.csv"
        dialog.path_edit.setText(str(target))

        dialog.cancel_button.click()
        self.process()

        self.assertEqual(dialog.result(), 0)
        self.assertFalse(target.exists())
        self.assertEqual(self._temp_artifacts(), [])

    def test_ac25_unavailable_path_shows_message_and_creates_no_file(self) -> None:
        dialog = self._show(self._document())
        target = self.tmp / "missing-folder" / "report.csv"
        dialog.path_edit.setText(str(target))

        dialog.primary_button.click()
        self.process()

        self.assertEqual(dialog.error_label.text(), PATH_ERROR)
        self.assertEqual(dialog.result(), 0)
        self.assertFalse(target.parent.exists())
        self.assertFalse(target.exists())
        self.assertEqual(self._temp_artifacts(), [])

    def test_ac21_export_dialog_has_required_path_label_without_debug_text(self) -> None:
        dialog = self._show(self._document())
        labels = {
            label.text()
            for label in dialog.findChildren(QLabel)
            if label.objectName() == "FieldLabel"
        }
        self.assertIn("Путь к файлу *", labels)
        for text in labels:
            if "*" in text:
                self.assertTrue(text.endswith(" *"), f"Ярлык {text!r} без пробела перед *")
        assert_no_forbidden_text(self, dialog)


if __name__ == "__main__":
    unittest.main()
