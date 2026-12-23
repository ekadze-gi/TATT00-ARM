"""Базовое модальное окно формы."""

from __future__ import annotations

import logging

from PyQt6.QtCore import Qt
from PyQt6.QtWidgets import (
    QDialog,
    QFormLayout,
    QFrame,
    QHBoxLayout,
    QLabel,
    QPlainTextEdit,
    QPushButton,
    QScrollArea,
    QSizePolicy,
    QVBoxLayout,
    QWidget,
)

from arm_salon.domain.errors import AppError
from arm_salon.ui.error_dialogs import message_for_error
from arm_salon.ui.widgets.common import NoticeLabel, horizontal_rule

_LOG = logging.getLogger("arm_salon.ui")


class FormDialog(QDialog):
    """Форма с прокручиваемым телом, встроенным сообщением и кнопками."""

    def __init__(self, title: str, parent=None) -> None:
        super().__init__(parent)
        self.setObjectName("formDialog")
        self.setWindowTitle(title)
        self.setModal(True)
        self.setWindowFlag(Qt.WindowType.WindowContextHelpButtonHint, False)
        self.setMinimumWidth(540)
        self.setMaximumHeight(680)

        outer = QVBoxLayout(self)
        outer.setContentsMargins(20, 18, 20, 18)
        outer.setSpacing(12)

        self.title_label = QLabel(title)
        self.title_label.setObjectName("DialogTitle")
        outer.addWidget(self.title_label)

        self.error_label = NoticeLabel("ErrorText")
        outer.addWidget(self.error_label)

        self.scroll = QScrollArea()
        self.scroll.setWidgetResizable(True)
        self.scroll.setFrameShape(QFrame.Shape.NoFrame)
        self.scroll.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        self.scroll.setAlignment(Qt.AlignmentFlag.AlignTop)
        self.body_widget = QWidget()
        self.body_layout = QVBoxLayout(self.body_widget)
        self.body_layout.setContentsMargins(0, 0, 0, 0)
        self.body_layout.setSpacing(12)
        self.body_layout.setAlignment(Qt.AlignmentFlag.AlignTop)
        self.scroll.setWidget(self.body_widget)
        outer.addWidget(self.scroll, 1)

        self.form_widget = QWidget()
        self.form_widget.setSizePolicy(
            QSizePolicy.Policy.Preferred,
            QSizePolicy.Policy.Maximum,
        )
        self.form = QFormLayout(self.form_widget)
        self.form.setContentsMargins(0, 0, 0, 0)
        self.form.setSpacing(10)
        self.form.setLabelAlignment(Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter)
        self.form.setFieldGrowthPolicy(QFormLayout.FieldGrowthPolicy.AllNonFixedFieldsGrow)
        self.form.setRowWrapPolicy(QFormLayout.RowWrapPolicy.WrapLongRows)
        self.body_layout.addWidget(self.form_widget)

        outer.addWidget(horizontal_rule())

        buttons = QHBoxLayout()
        buttons.setSpacing(8)
        buttons.addStretch(1)
        self.cancel_button = QPushButton("Отмена")
        self.cancel_button.setObjectName("cancelAction")
        self.cancel_button.clicked.connect(self.reject)
        self.primary_button = QPushButton("Сохранить")
        self.primary_button.setObjectName("PrimaryAction")
        self.primary_button.setDefault(True)
        self.primary_button.clicked.connect(self._save_clicked)
        buttons.addWidget(self.cancel_button)
        buttons.addWidget(self.primary_button)
        outer.addLayout(buttons)

    # --- наполнение ------------------------------------------------------
    def add_row(
        self,
        caption: str,
        field: QWidget,
        *,
        required: bool = False,
        hint: str = "",
    ) -> QWidget:
        label = QLabel(caption + (" *" if required else ""))
        label.setObjectName("FieldLabel")
        label.setBuddy(field)
        if isinstance(field, QPlainTextEdit):
            field.setTabChangesFocus(True)
        self.form.addRow(label, field)
        if hint:
            hint_label = QLabel(hint)
            hint_label.setObjectName("HintText")
            hint_label.setWordWrap(True)
            self.form.addRow("", hint_label)
        return field

    def add_widget(self, widget: QWidget) -> QWidget:
        self.body_layout.addWidget(widget)
        return widget

    def add_section(self, title: str) -> QLabel:
        label = QLabel(title)
        label.setObjectName("SectionTitle")
        label.setContentsMargins(0, 8, 0, 0)
        self.body_layout.addWidget(label)
        return label

    def set_primary_text(self, text: str) -> None:
        self.primary_button.setText(text)

    def set_error(self, text: str) -> None:
        self.error_label.show_message(text)

    def clear_error(self) -> None:
        self.error_label.clear_message()

    def fail(self, text: str, field: QWidget | None = None) -> bool:
        self.set_error(text)
        if field is not None:
            field.setFocus(Qt.FocusReason.OtherFocusReason)
        return False

    # --- сохранение ------------------------------------------------------
    def save(self) -> bool:  # pragma: no cover - реализуется наследниками
        raise NotImplementedError

    def focus_for_error(self, error: AppError) -> QWidget | None:
        return None

    def _save_clicked(self) -> None:
        self.clear_error()
        try:
            saved = self.save()
        except AppError as exc:
            self.set_error(message_for_error(exc))
            field = self.focus_for_error(exc)
            if field is not None:
                field.setFocus(Qt.FocusReason.OtherFocusReason)
            return
        except Exception:  # noqa: BLE001 - граница формы
            _LOG.exception("Непредвиденная ошибка формы")
            self.set_error("Не удалось сохранить изменения. Попробуйте ещё раз.")
            return
        if saved:
            self.accept()
