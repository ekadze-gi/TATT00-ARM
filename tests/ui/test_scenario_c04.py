"""AC-F2, сценарий C-04: недоступность БД, восстановление и перезапуск."""

from __future__ import annotations

import os
import unittest
from pathlib import Path

from arm_salon.services.catalog_service import CatalogService
from arm_salon.services.record_service import RecordService

from tests.ui.support import SeededUiCase

DB_UNAVAILABLE_TEXT = (
    "База данных недоступна. Проверьте файл базы данных и повторите попытку."
)


class AcF2ScenarioC04Test(SeededUiCase):
    def test_c04_database_unavailable_restore_and_data_after_restart(self) -> None:
        records_before = self.count("record")
        backup = Path(self._tmp.name) / "salon.db.backup"

        os.replace(self.db_path, backup)
        try:
            self.window.select_page(0)
            self.process()
            page = self.window.records_page.list_page
            page.refresh()
            self.process()

            self.assertTrue(page.notice.isVisible())
            self.assertEqual(page.notice.text(), DB_UNAVAILABLE_TEXT)
            self.assertEqual(
                page.empty.title_label.text(), "Не удалось загрузить записи"
            )
            self.assertEqual(
                page.empty.message_label.text(), DB_UNAVAILABLE_TEXT
            )
            self.assertEqual(page.empty.action_button.text(), "Повторить")
            self.assertEqual(page.model.rowCount(), 0)

            # Файл БД возвращён; повторный запрос восстанавливает данные.
            os.replace(backup, self.db_path)
            page.empty.action_button.click()
            self.process()

            self.assertEqual(page.stack.currentIndex(), 0)
            self.assertEqual(page.model.rowCount(), records_before)
            self.assertFalse(page.notice.isVisible())
        finally:
            if backup.exists() and not self.db_path.exists():
                os.replace(backup, self.db_path)

        # «Перезапуск»: новые сервисы на том же файле видят прежние данные.
        catalog = CatalogService(self.db_path, self.clock)
        records = RecordService(self.db_path, self.clock)
        self.assertEqual(len(catalog.list_clients()), 25)
        self.assertEqual(len(records.list_records().rows), records_before)
        self.assertEqual(records.get_card(1).status, "Завершена")
        self.assertEqual(records.get_card(41).remaining_kopecks, 650_000)


if __name__ == "__main__":
    unittest.main()
