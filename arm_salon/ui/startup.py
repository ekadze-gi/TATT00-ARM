"""Проверка готовности базы данных до открытия главного окна."""

from __future__ import annotations

import logging
from pathlib import Path
from typing import Callable

from PyQt6.QtCore import Qt
from PyQt6.QtWidgets import QApplication, QMessageBox, QWidget

from arm_salon import config
from arm_salon.db.connection import check_ready
from arm_salon.domain.errors import AppError, ErrorCode
from arm_salon.ui.error_dialogs import message_for_error

_LOG = logging.getLogger("arm_salon.ui")

AskFunction = Callable[[Path, AppError], str]


class StartupErrorDialog:
    @staticmethod
    def ask(db_path: Path, error: AppError) -> str:
        if QApplication.instance() is None:
            return "exit"
        box = QMessageBox()
        box.setObjectName("startupErrorDialog")
        box.setIcon(QMessageBox.Icon.Critical)
        box.setWindowTitle("База данных недоступна")
        box.setTextFormat(Qt.TextFormat.PlainText)
        box.setText("Не удалось открыть базу данных.")
        box.setInformativeText(message_for_error(error))
        retry = box.addButton("Повторить", QMessageBox.ButtonRole.AcceptRole)
        exit_button = box.addButton("Выход", QMessageBox.ButtonRole.RejectRole)
        box.setDefaultButton(retry)
        box.exec()
        return "retry" if box.clickedButton() is retry else "exit"


class StartupGate:
    """Не создаёт БД: только проверяет существующую и ждёт восстановления."""

    def __init__(
        self,
        db_path: str | Path | None = None,
        *,
        ask: AskFunction | None = None,
    ) -> None:
        self.db_path = Path(db_path) if db_path is not None else config.DB_PATH
        self._ask = ask or StartupErrorDialog.ask
        self.summary: dict | None = None

    def check(self) -> dict:
        self.summary = check_ready(self.db_path)
        return self.summary

    def ensure_ready(self, parent: QWidget | None = None) -> bool:
        while True:
            try:
                self.check()
                return True
            except AppError as exc:
                _LOG.warning("База данных недоступна: %s", exc.code)
                answer = self._ask(self.db_path, exc)
            except Exception as exc:  # noqa: BLE001 - граница запуска
                _LOG.error(
                    "Непредвиденная ошибка проверки базы данных",
                    exc_info=(type(exc), exc, exc.__traceback__),
                )
                wrapped = AppError(
                    ErrorCode.DB_UNAVAILABLE,
                    "Не удалось открыть базу данных.",
                )
                answer = self._ask(self.db_path, wrapped)
            if answer != "retry":
                return False
