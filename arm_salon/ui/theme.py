"""Дизайн-система «бумага и тушь».

Токены собраны в одном месте. Никаких градиентов, теней, стекла и
скруглений больше 6 px. Деньги и количества вводятся только через
``MoneyEdit``/``QuantityEdit`` (целые копейки/тысячные).
"""

from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path
from string import Template

from PyQt6.QtGui import QFont
from PyQt6.QtWidgets import QApplication


@dataclass(frozen=True)
class Palette:
    paper: str = "#F3EEE4"
    paper_raised: str = "#FCF9F2"
    paper_sunken: str = "#E9E1D3"
    paper_alt: str = "#F7F2E8"
    ink: str = "#211D18"
    ink_soft: str = "#5C554A"
    ink_muted: str = "#8B8173"
    rule: str = "#D6CCBC"
    rule_strong: str = "#B9AC98"
    accent: str = "#8C3A2C"
    accent_dark: str = "#6E2B20"
    accent_soft: str = "#F0DDD7"
    success: str = "#3E5B42"
    success_soft: str = "#DDE7DA"
    warning: str = "#85561F"
    warning_soft: str = "#F2E3CB"
    danger: str = "#8C2F2F"
    danger_soft: str = "#F2DAD7"
    info: str = "#354C5F"
    info_soft: str = "#DCE5EA"


PALETTE = Palette()
RADIUS = 6
FONT_FAMILY = "Segoe UI"
TITLE_FAMILY = "Georgia"
ASSET_DIR = Path(__file__).resolve().parent / "widgets" / "assets"


_STYLE = Template(
    """
    QWidget {
        font-family: "$font";
        font-size: 13px;
        color: $ink;
    }
    QMainWindow, QDialog {
        background-color: $paper;
    }
    QWidget#recordsPage, QWidget#recordsListPage, QWidget#recordCardPage,
    QWidget#clientsPage, QWidget#mastersPage, QWidget#servicesPage,
    QWidget#materialsPage, QWidget#sketchesPage {
        background-color: $paper;
    }
    QMainWindow::separator {
        background: $rule;
    }
    QWidget#Sidebar {
        background-color: $paper_sunken;
        border-right: 1px solid $rule;
    }
    QLabel#Brand {
        font-family: "$title";
        font-size: 20px;
        font-weight: 700;
        color: $ink;
    }
    QLabel#BrandHint {
        font-size: 11px;
        color: $ink_muted;
    }
    QLabel#PageTitle {
        font-family: "$title";
        font-size: 26px;
        font-weight: 700;
        color: $ink;
    }
    QLabel#PageSubtitle {
        font-size: 12px;
        color: $ink_muted;
    }
    QLabel#cardTitle {
        font-family: "$title";
        font-size: 24px;
        font-weight: 700;
        color: $ink;
    }
    QLabel#DialogTitle {
        font-family: "$title";
        font-size: 20px;
        font-weight: 700;
    }
    QLabel#SectionTitle {
        font-family: "$title";
        font-size: 16px;
        font-weight: 700;
    }
    QLabel#FieldLabel {
        font-size: 12px;
        color: $ink_soft;
    }
    QLabel#ValueText {
        font-size: 13px;
        color: $ink;
    }
    QLabel#HintText {
        font-size: 11px;
        color: $ink_muted;
    }
    QLabel#ErrorText, QLabel#pageNotice, QLabel#cardNotice {
        color: $danger;
        background-color: $danger_soft;
        border: 1px solid $danger;
        border-radius: ${radius}px;
        padding: 8px 10px;
    }
    QLabel#InfoText {
        color: $ink_soft;
        background-color: $paper_alt;
        border: 1px solid $rule;
        border-radius: ${radius}px;
        padding: 8px 10px;
    }
    QLabel#EmptyTitle {
        font-family: "$title";
        font-size: 18px;
        font-weight: 700;
    }
    QLabel#EmptyMessage {
        color: $ink_soft;
        font-size: 13px;
    }
    QLabel#TotalsText, QLabel#recordsTotals {
        color: $ink_soft;
        font-size: 12px;
    }
    QLabel#StatusBadge, QLabel#cardStatus {
        border-radius: ${radius}px;
        padding: 3px 10px;
        font-weight: 600;
        font-size: 12px;
    }
    QLabel#StatusBadge[statusKey="planned"], QLabel#cardStatus[statusKey="planned"] {
        background-color: $paper_sunken;
        color: $ink_soft;
        border: 1px solid $rule_strong;
    }
    QLabel#StatusBadge[statusKey="confirmed"], QLabel#cardStatus[statusKey="confirmed"] {
        background-color: $info_soft;
        color: $info;
        border: 1px solid $info;
    }
    QLabel#StatusBadge[statusKey="in_progress"], QLabel#cardStatus[statusKey="in_progress"] {
        background-color: $warning_soft;
        color: $warning;
        border: 1px solid $warning;
    }
    QLabel#StatusBadge[statusKey="completed"], QLabel#cardStatus[statusKey="completed"] {
        background-color: $success_soft;
        color: $success;
        border: 1px solid $success;
    }
    QLabel#StatusBadge[statusKey="cancelled"], QLabel#cardStatus[statusKey="cancelled"] {
        background-color: $danger_soft;
        color: $danger;
        border: 1px solid $danger;
    }
    QLabel#StatusBadge[statusKey="no_show"], QLabel#cardStatus[statusKey="no_show"] {
        background-color: $accent_soft;
        color: $accent_dark;
        border: 1px solid $accent;
    }
    QFrame#Card {
        background-color: $paper_raised;
        border: 1px solid $rule;
        border-radius: ${radius}px;
    }
    QFrame#FilterCard {
        background-color: $paper_raised;
        border: 1px solid $rule;
        border-radius: ${radius}px;
    }
    QFrame#Rule {
        background-color: $rule;
        max-height: 1px;
        min-height: 1px;
        border: none;
    }
    QLineEdit, QComboBox, QDateEdit, QTimeEdit, QDateTimeEdit, QSpinBox,
    QPlainTextEdit {
        background-color: $paper_raised;
        border: 1px solid $rule;
        border-radius: ${radius}px;
        padding: 5px 8px;
        selection-background-color: $accent_soft;
        selection-color: $ink;
    }
    QLineEdit:focus, QComboBox:focus, QDateEdit:focus, QTimeEdit:focus,
    QDateTimeEdit:focus, QSpinBox:focus, QPlainTextEdit:focus {
        border: 1px solid $accent;
    }
    QLineEdit:disabled, QComboBox:disabled, QDateEdit:disabled,
    QTimeEdit:disabled, QDateTimeEdit:disabled, QSpinBox:disabled,
    QPlainTextEdit:disabled {
        color: $ink_muted;
        background-color: $paper_sunken;
    }
    QComboBox QAbstractItemView {
        background-color: $paper_raised;
        border: 1px solid $rule_strong;
        selection-background-color: $accent_soft;
        selection-color: $ink;
        outline: none;
    }
    QPushButton {
        background-color: $paper_raised;
        border: 1px solid $rule_strong;
        border-radius: ${radius}px;
        padding: 6px 14px;
        color: $ink;
    }
    QPushButton:hover {
        border-color: $ink_soft;
        background-color: $paper_alt;
    }
    QPushButton:pressed {
        background-color: $paper_sunken;
    }
    QPushButton:focus {
        border: 1px solid $accent;
    }
    QPushButton:disabled {
        color: $ink_muted;
        border-color: $rule;
        background-color: $paper_sunken;
    }
    QPushButton#PrimaryAction {
        background-color: $ink;
        color: $paper_raised;
        border: 1px solid $ink;
        font-weight: 600;
    }
    QPushButton#PrimaryAction:hover {
        background-color: $accent_dark;
        border-color: $accent_dark;
    }
    QPushButton#PrimaryAction:pressed {
        background-color: $accent;
        border-color: $accent;
    }
    QPushButton#DangerAction, QPushButton[danger="true"] {
        color: $danger;
        border-color: $danger;
        background-color: transparent;
    }
    QPushButton#DangerAction:hover, QPushButton[danger="true"]:hover {
        background-color: $danger_soft;
    }
    QPushButton[navItem="true"] {
        text-align: left;
        padding: 10px 14px;
        border: none;
        border-left: 3px solid transparent;
        border-radius: 0;
        background-color: transparent;
        color: $ink_soft;
    }
    QPushButton[navItem="true"]:hover {
        background-color: $paper_alt;
        color: $ink;
    }
    QPushButton[navItem="true"]:checked {
        background-color: $paper_raised;
        border-left: 3px solid $accent;
        color: $ink;
        font-weight: 600;
    }
    QPushButton[navItem="true"]:disabled {
        color: $ink_muted;
        background-color: transparent;
    }
    QListWidget {
        background-color: $paper_raised;
        alternate-background-color: $paper_alt;
        border: 1px solid $rule;
        border-radius: ${radius}px;
        outline: none;
    }
    QListWidget::item {
        padding: 4px 6px;
    }
    QListWidget::item:selected {
        background-color: $accent_soft;
        color: $ink;
    }
    QTableView {
        background-color: $paper_raised;
        alternate-background-color: $paper_alt;
        border: 1px solid $rule;
        border-radius: ${radius}px;
        gridline-color: $rule;
        selection-background-color: $accent_soft;
        selection-color: $ink;
        outline: none;
    }
    QTableView::item {
        padding: 4px 6px;
        border: none;
    }
    QHeaderView {
        background-color: transparent;
    }
    QHeaderView::section {
        background-color: $paper_raised;
        color: $ink_soft;
        border: none;
        border-bottom: 1px solid $rule_strong;
        padding: 8px 6px;
        font-weight: 600;
        font-size: 12px;
    }
    QTableCornerButton::section {
        background-color: $paper_raised;
        border: none;
        border-bottom: 1px solid $rule_strong;
    }
    QScrollArea {
        border: none;
        background-color: transparent;
    }
    QScrollArea > QWidget > QWidget {
        background-color: transparent;
    }
    QScrollBar:vertical {
        background-color: $paper_sunken;
        width: 10px;
        margin: 0;
        border: none;
    }
    QScrollBar::handle:vertical {
        background-color: $rule_strong;
        border-radius: 5px;
        min-height: 24px;
    }
    QScrollBar::add-line:vertical, QScrollBar::sub-line:vertical {
        height: 0;
    }
    QScrollBar:horizontal {
        background-color: $paper_sunken;
        height: 10px;
        margin: 0;
        border: none;
    }
    QScrollBar::handle:horizontal {
        background-color: $rule_strong;
        border-radius: 5px;
        min-width: 24px;
    }
    QScrollBar::add-line:horizontal, QScrollBar::sub-line:horizontal {
        width: 0;
    }
    QCalendarWidget QWidget {
        background-color: $paper_raised;
        color: $ink;
    }
    QCalendarWidget QAbstractItemView:enabled {
        background-color: $paper_raised;
        color: $ink;
        selection-background-color: $accent_soft;
        selection-color: $ink;
    }
    QCalendarWidget QToolButton {
        background-color: transparent;
        color: $ink;
        border: none;
    }
    QCalendarWidget QMenu {
        background-color: $paper_raised;
        color: $ink;
    }
    QCalendarWidget QSpinBox {
        background-color: $paper_raised;
        color: $ink;
    }
    QCheckBox {
        spacing: 7px;
    }
    QCheckBox::indicator {
        width: 16px;
        height: 16px;
        border: 1px solid $rule_strong;
        border-radius: 3px;
        background-color: $paper_raised;
    }
    QCheckBox::indicator:hover {
        border-color: $ink_soft;
    }
    QCheckBox::indicator:checked {
        background-color: $accent;
        border-color: $accent;
        image: url("$check_icon");
    }
    QCheckBox::indicator:disabled {
        background-color: $paper_sunken;
        border-color: $rule;
    }
    QToolTip {
        background-color: $ink;
        color: $paper_raised;
        border: 1px solid $ink;
        padding: 5px 7px;
    }
    QMessageBox {
        background-color: $paper;
    }
    """
)


def stylesheet() -> str:
    palette = PALETTE
    check_icon = (ASSET_DIR / "check.svg").as_posix()
    return _STYLE.substitute(
        font=FONT_FAMILY,
        title=TITLE_FAMILY,
        radius=RADIUS,
        check_icon=check_icon,
        **palette.__dict__,
    )


def apply_theme(app: QApplication) -> None:
    app.setStyle("Fusion")
    app.setFont(QFont(FONT_FAMILY, 10))
    app.setStyleSheet(stylesheet())
