"""AC-20: недоступность БД при запуске и ошибки сохранения."""

from __future__ import annotations

import sys
import tempfile
import unittest
from contextlib import closing
from pathlib import Path
from unittest import mock

from PyQt6.QtWidgets import QApplication, QMessageBox

from arm_salon.db.connection import create_database, open_db
from arm_salon.db.seed_demo import seed_demo
from arm_salon.domain.clock import FixedClock
from arm_salon.domain.errors import AppError, ErrorCode
from arm_salon.services.catalog_service import CatalogService
from arm_salon.services.record_service import RecordService
from arm_salon.ui import app as app_module
from arm_salon.ui.dialogs.master import MasterDialog
from arm_salon.ui.startup import StartupErrorDialog, StartupGate
from tests.ui.support import FIXED_NOW, SeededUiCase, UiCase

DB_UNAVAILABLE_TEXT = (
    "База данных недоступна. Проверьте файл базы данных и повторите попытку."
)


class Ac20StartupTest(UiCase):
    def setUp(self) -> None:
        super().setUp()
        self._tmp = tempfile.TemporaryDirectory(prefix="tattoo-arm-ui-startup-")
        self.addCleanup(self._tmp.cleanup)
        self.missing_db = Path(self._tmp.name) / "missing.db"

    def _ask_dialog(self, button_text: str) -> tuple[str, dict[str, str]]:
        captured: dict[str, str] = {}

        def fake_exec(box: QMessageBox) -> None:
            captured["title"] = box.windowTitle()
            captured["text"] = box.text()
            captured["informative"] = box.informativeText()
            captured["buttons"] = ", ".join(button.text() for button in box.buttons())
            default = box.defaultButton()
            captured["default"] = default.text() if default is not None else ""
            for button in box.buttons():
                if button.text() == button_text:
                    button.click()
                    return

        error = AppError(ErrorCode.DB_UNAVAILABLE, "raw technical detail")
        with mock.patch.object(QMessageBox, "exec", fake_exec):
            answer = StartupErrorDialog.ask(self.missing_db, error)
        return answer, captured

    def test_ac20_startup_dialog_offers_retry_and_exit(self) -> None:
        answer, captured = self._ask_dialog("Повторить")
        self.assertEqual(answer, "retry")
        self.assertEqual(captured["title"], "База данных недоступна")
        self.assertEqual(captured["text"], "Не удалось открыть базу данных.")
        self.assertEqual(captured["informative"], DB_UNAVAILABLE_TEXT)
        self.assertEqual(captured["buttons"], "Повторить, Выход")
        self.assertEqual(captured["default"], "Повторить")

        answer, captured = self._ask_dialog("Выход")
        self.assertEqual(answer, "exit")
        self.assertEqual(captured["buttons"], "Повторить, Выход")

    def test_ac20_missing_database_is_not_created(self) -> None:
        seen: list[tuple[Path, str]] = []

        def ask(db_path: Path, error: AppError) -> str:
            seen.append((db_path, error.code))
            return "exit"

        gate = StartupGate(self.missing_db, ask=ask)
        self.assertFalse(gate.ensure_ready())
        self.assertEqual(len(seen), 1)
        self.assertEqual(seen[0][0], self.missing_db)
        self.assertEqual(seen[0][1], ErrorCode.DB_UNAVAILABLE)
        self.assertFalse(self.missing_db.exists())

    def test_ac20_empty_database_file_is_not_initialized(self) -> None:
        self.missing_db.write_text("", encoding="utf-8")
        gate = StartupGate(self.missing_db, ask=lambda _path, _error: "exit")
        self.assertFalse(gate.ensure_ready())
        self.assertEqual(self.missing_db.stat().st_size, 0)

    def test_ac20_retry_after_restore_makes_data_available(self) -> None:
        calls: list[str] = []

        def ask(db_path: Path, error: AppError) -> str:
            calls.append(error.code)
            if len(calls) == 1:
                create_database(db_path)
                with closing(open_db(db_path)) as conn:
                    seed_demo(conn)
                return "retry"
            return "exit"

        gate = StartupGate(self.missing_db, ask=ask)
        self.assertTrue(gate.ensure_ready())
        self.assertEqual(calls, [ErrorCode.DB_UNAVAILABLE])
        self.assertIsNotNone(gate.summary)
        self.assertEqual(gate.summary["path"], str(self.missing_db))

        catalog = CatalogService(self.missing_db, FixedClock(FIXED_NOW))
        records = RecordService(self.missing_db, FixedClock(FIXED_NOW))
        self.assertEqual(len(catalog.list_clients()), 25)
        self.assertEqual(len(records.list_records().rows), 56)
        self.assertEqual(records.get_card(1).status, "Завершена")

    def test_ac20_main_window_not_opened_when_gate_exits(self) -> None:
        old_hook = sys.excepthook
        self.addCleanup(setattr, sys, "excepthook", old_hook)

        with mock.patch.object(app_module, "MainWindow") as main_window, mock.patch.object(
            QApplication, "exec", return_value=0
        ):
            code = app_module.run(
                argv=[],
                gate=StartupGate(self.missing_db, ask=lambda _path, _error: "exit"),
            )

        self.assertEqual(code, 0)
        main_window.assert_not_called()
        self.assertFalse(self.missing_db.exists())


class Ac20SaveFailureTest(SeededUiCase):
    def test_ac20_save_failure_keeps_form_open_and_retry_succeeds(self) -> None:
        class FlakyCatalog(CatalogService):
            fail_services = True

            def set_master_services(self, cmd):  # noqa: ANN001 - тестовый дубль
                if self.fail_services:
                    raise AppError(ErrorCode.DB_UNAVAILABLE, "raw technical detail")
                return super().set_master_services(cmd)

        catalog = FlakyCatalog(self.db_path, self.clock)
        before = self.count("master")
        dialog = self.show_dialog(MasterDialog(catalog))
        dialog.last_name_edit.setText("Сбойный")
        dialog.first_name_edit.setText("Мастер")

        dialog.primary_button.click()
        self.process()

        self.assertEqual(dialog.error_label.text(), DB_UNAVAILABLE_TEXT)
        self.assertEqual(dialog.result(), 0)
        self.assertTrue(dialog.isVisible())
        self.assertEqual(self.count("master"), before)

        catalog.fail_services = False
        dialog.primary_button.click()
        self.process()

        self.assertEqual(dialog.result(), 1)
        self.assertEqual(self.count("master"), before + 1)
        self.assertEqual(
            self.scalar(
                "SELECT COUNT(*) FROM master WHERE last_name = ? AND first_name = ?",
                ("Сбойный", "Мастер"),
            ),
            1,
        )


if __name__ == "__main__":
    unittest.main()
