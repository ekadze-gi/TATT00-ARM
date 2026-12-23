"""Заголовки, карточки, пустые состояния и уведомления."""

from __future__ import annotations

from PyQt6.QtCore import Qt, pyqtSignal
from PyQt6.QtWidgets import (
    QFrame,
    QHBoxLayout,
    QLabel,
    QPushButton,
    QSizePolicy,
    QVBoxLayout,
    QWidget,
)

from arm_salon.domain.enums import RecordStatus
from arm_salon.ui.theme import PALETTE


class PageHeader(QWidget):
    """Заголовок экрана с местом для действий."""

    def __init__(self, title: str, subtitle: str = "", parent=None) -> None:
        super().__init__(parent)
        self.setObjectName("PageHeader")
        layout = QHBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(16)

        text_layout = QVBoxLayout()
        text_layout.setContentsMargins(0, 0, 0, 0)
        text_layout.setSpacing(2)
        self.title_label = QLabel(title)
        self.title_label.setObjectName("PageTitle")
        self.subtitle_label = QLabel(subtitle)
        self.subtitle_label.setObjectName("PageSubtitle")
        self.subtitle_label.setVisible(bool(subtitle))
        text_layout.addWidget(self.title_label)
        text_layout.addWidget(self.subtitle_label)
        layout.addLayout(text_layout)
        layout.addStretch(1)

        self.actions = QHBoxLayout()
        self.actions.setSpacing(8)
        layout.addLayout(self.actions)

    def add_action(self, button: QPushButton) -> None:
        self.actions.addWidget(button)

    def set_subtitle(self, text: str) -> None:
        self.subtitle_label.setText(text)
        self.subtitle_label.setVisible(bool(text))


class SectionCard(QFrame):
    """Секция карточки: заголовок и содержимое."""

    def __init__(self, title: str = "", parent=None) -> None:
        super().__init__(parent)
        self.setObjectName("Card")
        self.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Preferred)
        self.layout_box = QVBoxLayout(self)
        self.layout_box.setContentsMargins(16, 14, 16, 16)
        self.layout_box.setSpacing(10)
        if title:
            title_label = QLabel(title)
            title_label.setObjectName("SectionTitle")
            self.layout_box.addWidget(title_label)

    def content_layout(self):
        return self.layout_box


class EmptyState(QWidget):
    """Пустое состояние списка с одним действием."""

    action_triggered = pyqtSignal()

    def __init__(self, parent=None) -> None:
        super().__init__(parent)
        self.setObjectName("emptyState")
        self.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Expanding)
        layout = QVBoxLayout(self)
        layout.setContentsMargins(24, 48, 24, 48)
        layout.setSpacing(10)
        layout.setAlignment(Qt.AlignmentFlag.AlignCenter)

        self.title_label = QLabel()
        self.title_label.setObjectName("EmptyTitle")
        self.title_label.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.message_label = QLabel()
        self.message_label.setObjectName("EmptyMessage")
        self.message_label.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.message_label.setWordWrap(True)
        self.message_label.setMaximumWidth(560)
        self.action_button = QPushButton()
        self.action_button.setObjectName("PrimaryAction")
        self.action_button.setVisible(False)
        self.action_button.clicked.connect(self.action_triggered.emit)

        layout.addWidget(self.title_label)
        layout.addWidget(self.message_label, 0, Qt.AlignmentFlag.AlignHCenter)
        layout.addWidget(self.action_button, 0, Qt.AlignmentFlag.AlignHCenter)

    def set_state(self, title: str, message: str, action_text: str = "") -> None:
        self.title_label.setText(title)
        self.message_label.setText(message)
        self.action_button.setText(action_text)
        self.action_button.setVisible(bool(action_text))


class NoticeLabel(QLabel):
    """Немодальное сообщение об ошибке на экране или в форме."""

    def __init__(self, object_name: str = "ErrorText", parent=None) -> None:
        super().__init__(parent)
        self.setObjectName(object_name)
        self.setWordWrap(True)
        self.setTextFormat(Qt.TextFormat.PlainText)
        self.setVisible(False)
        self.setProperty("kind", "error")

    def show_message(self, text: str) -> None:
        self.setText(text)
        self.setVisible(bool(text))

    def clear_message(self) -> None:
        self.setText("")
        self.setVisible(False)


class StatusBadge(QLabel):
    """Текстовый статус записи с цветовой меткой."""

    _KEYS = {
        RecordStatus.PLANNED.value: "planned",
        RecordStatus.CONFIRMED.value: "confirmed",
        RecordStatus.IN_PROGRESS.value: "in_progress",
        RecordStatus.COMPLETED.value: "completed",
        RecordStatus.CANCELLED.value: "cancelled",
        RecordStatus.NO_SHOW.value: "no_show",
    }

    def __init__(self, status: str = "", parent=None) -> None:
        super().__init__(parent)
        self.setObjectName("StatusBadge")
        self.setAlignment(Qt.AlignmentFlag.AlignCenter)
        if status:
            self.set_status(status)

    def set_status(self, status: str) -> None:
        self.setText(status)
        self.setProperty("statusKey", self._KEYS.get(status, "planned"))
        self.style().unpolish(self)
        self.style().polish(self)


def value_label(text: str = "—") -> QLabel:
    label = QLabel(text)
    label.setObjectName("ValueText")
    label.setWordWrap(True)
    label.setTextFormat(Qt.TextFormat.PlainText)
    label.setTextInteractionFlags(Qt.TextInteractionFlag.TextSelectableByMouse)
    return label


def hint_label(text: str = "") -> QLabel:
    label = QLabel(text)
    label.setObjectName("HintText")
    label.setWordWrap(True)
    return label


def section_title(text: str) -> QLabel:
    label = QLabel(text)
    label.setObjectName("SectionTitle")
    return label


def horizontal_rule() -> QFrame:
    line = QFrame()
    line.setObjectName("Rule")
    line.setFrameShape(QFrame.Shape.HLine)
    line.setStyleSheet(f"background-color: {PALETTE.rule};")
    return line
