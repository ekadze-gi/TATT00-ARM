"""Диалог сохранения сформированного отчёта в CSV."""

from __future__ import annotations

import logging
from pathlib import Path

from PyQt6.QtWidgets import (
    QFileDialog,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QPushButton,
    QWidget,
)

from arm_salon.domain.errors import AppError
from arm_salon.services.export_service import (
    EXPORT_FAILED,
    REPORT_EMPTY,
    ExportResult,
    ExportService,
    ReportDocument,
)
from arm_salon.ui.error_dialogs import ask_confirmation, message_for_error
from arm_salon.ui.widgets.common import value_label
from arm_salon.ui.widgets.form import FormDialog

_LOG = logging.getLogger("arm_salon.ui")


class ExportDialog(FormDialog):
    """Показывает состав отчёта, запрашивает путь и подтверждает перезапись."""

    def __init__(
        self,
        document: ReportDocument,
        parent=None,
        service: ExportService | None = None,
    ) -> None:
        super().__init__("Экспорт отчёта", parent)
        self.setObjectName("exportDialog")
        self.document = document
        self.service = service or ExportService()
        self.exported_path: Path | None = None
        self.export_result: ExportResult | None = None

        self.add_row("Отчёт", value_label(document.title))
        self.add_row("Период", value_label(document.period or "—"))
        self.add_row(
            "Фильтры",
            value_label("; ".join(document.filters) if document.filters else "нет"),
        )

        path_widget = QWidget()
        path_layout = QHBoxLayout(path_widget)
        path_layout.setContentsMargins(0, 0, 0, 0)
        path_layout.setSpacing(8)
        self.path_edit = QLineEdit()
        self.path_edit.setObjectName("exportPath")
        self.path_edit.setAccessibleName("Путь к CSV-файлу отчёта")
        self.path_edit.setPlaceholderText("Выберите файл с расширением .csv")
        self.path_edit.setText(str(Path.home() / "report.csv"))
        self.browse_button = QPushButton("Обзор…")
        self.browse_button.setObjectName("browseExportPath")
        self.browse_button.clicked.connect(self.choose_path)
        path_layout.addWidget(self.path_edit, 1)
        path_layout.addWidget(self.browse_button)

        path_label = QLabel("Путь к файлу *")
        path_label.setObjectName("FieldLabel")
        path_label.setBuddy(self.path_edit)
        self.form.addRow(path_label, path_widget)

        self.set_primary_text("Сохранить")
        self.cancel_button.setText("Отмена")
        self.setToolTip("Отчёт сохраняется в кодировке UTF-8 с разделителем «;».")
        self.path_edit.setFocus()
        self.path_edit.selectAll()
        self.resize(640, 380)

    def choose_path(self) -> None:
        start = self.path_edit.text().strip() or str(Path.home() / "report.csv")
        filename, _filter = QFileDialog.getSaveFileName(
            self,
            "Экспорт отчёта",
            start,
            "CSV (*.csv)",
        )
        if filename:
            self.path_edit.setText(filename)

    def _target_path(self) -> Path | None:
        raw = self.path_edit.text().strip()
        if not raw:
            self.fail("Укажите путь для сохранения отчёта.", self.path_edit)
            return None
        target = Path(raw).expanduser()
        if not target.suffix:
            target = target.with_suffix(".csv")
            self.path_edit.setText(str(target))
        elif target.suffix.lower() != ".csv":
            self.fail(
                "Файл отчёта должен иметь расширение .csv.",
                self.path_edit,
            )
            return None
        if target.exists() and target.is_dir():
            self.fail("Укажите файл, а не папку.", self.path_edit)
            return None
        return target

    def save(self) -> bool:
        target = self._target_path()
        if target is None:
            return False
        if target.exists():
            confirmed = ask_confirmation(
                self,
                "Экспорт отчёта",
                f"Файл «{target.name}» уже существует. Заменить его?",
                confirm_text="Заменить",
                cancel_text="Отмена",
            )
            if not confirmed:
                return False
        try:
            result = self.service.export_csv(self.document, target)
        except AppError as exc:
            if exc.code == REPORT_EMPTY:
                text = "В отчёте нет данных для экспорта."
            elif exc.code == EXPORT_FAILED:
                text = (
                    "Не удалось сохранить отчёт в файл. "
                    "Проверьте путь и попробуйте ещё раз."
                )
            else:
                text = message_for_error(exc)
            self.set_error(text)
            self.path_edit.setFocus()
            return False
        except Exception:  # noqa: BLE001 - граница диалога
            _LOG.exception("Непредвиденная ошибка экспорта отчёта")
            self.set_error("Не удалось сохранить отчёт. Попробуйте ещё раз.")
            return False
        self.exported_path = result.path
        self.export_result = result
        return True

    def focus_for_error(self, error: AppError) -> QWidget | None:
        return self.path_edit
