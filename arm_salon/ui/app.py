"""Запуск приложения: StartupGate, главное окно, обработка ошибок."""

from __future__ import annotations

import sys
from pathlib import Path

from PyQt6.QtWidgets import QApplication

from arm_salon.services.catalog_service import CatalogService
from arm_salon.services.record_service import RecordService
from arm_salon.ui.error_dialogs import install_exception_hook
from arm_salon.ui.main_window import MainWindow
from arm_salon.ui.startup import StartupGate
from arm_salon.ui.theme import apply_theme


def create_application(argv: list[str] | None = None) -> QApplication:
    existing = QApplication.instance()
    if existing is not None:
        if not existing.styleSheet():
            apply_theme(existing)  # type: ignore[arg-type]
            install_exception_hook()
        return existing  # type: ignore[return-value]
    app = QApplication(argv if argv is not None else sys.argv)
    app.setApplicationName("АРМ тату-салона")
    app.setOrganizationName("Тату-салон")
    apply_theme(app)
    install_exception_hook()
    return app


def run(
    argv: list[str] | None = None,
    db_path: str | Path | None = None,
    *,
    gate: StartupGate | None = None,
) -> int:
    app = create_application(argv)
    startup = gate or StartupGate(db_path)
    if not startup.ensure_ready():
        return 0
    catalog = CatalogService(startup.db_path)
    records = RecordService(startup.db_path)
    window = MainWindow(catalog, records)
    window.show()
    return app.exec()


main = run
