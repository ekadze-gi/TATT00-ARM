"""Единое представление ошибок и подтверждений.

Ни один экран не показывает машинные коды, трассировки и технические
подробности. Для известных ``AppError`` используется русский текст по коду.
"""

from __future__ import annotations

import logging
import sys
from typing import Callable, TypeVar

from PyQt6.QtCore import Qt
from PyQt6.QtWidgets import QApplication, QMessageBox, QWidget

from arm_salon.domain.errors import AppError, ErrorCode


_LOG = logging.getLogger("arm_salon.ui")
T = TypeVar("T")


_MESSAGES: dict[str, str] = {
    ErrorCode.NOT_FOUND: "Объект не найден. Обновите данные и повторите действие.",
    ErrorCode.DUPLICATE_PHONE: "Клиент с таким телефоном уже существует.",
    ErrorCode.DUPLICATE_SERVICE: "Услуга с таким названием уже существует.",
    ErrorCode.DUPLICATE_MATERIAL: "Материал с таким названием уже существует.",
    ErrorCode.DUPLICATE_MASTER_SERVICE: "Мастер уже допущен к этой услуге.",
    ErrorCode.FK_MISSING: "Связанный объект не найден. Обновите данные и выберите его заново.",
    ErrorCode.CONSTRAINT: "Действие нарушает ограничения базы данных.",
    ErrorCode.MASTER_NOT_ALLOWED: "Мастер не допущен к выбранной услуге.",
    ErrorCode.TIME_OVERLAP: "Время пересекается с другой записью мастера.",
    ErrorCode.PLANNED_IN_PAST: "Нельзя планировать запись в прошлом.",
    ErrorCode.INVALID_TRANSITION: "Это действие недопустимо для текущего статуса записи.",
    ErrorCode.STALE_STATE: "Статус записи уже изменился. Обновите данные и повторите действие.",
    ErrorCode.REFUND_REQUIRED: "Для отмены записи с оплатой нужно подтвердить возврат.",
    ErrorCode.PAYMENT_FORBIDDEN: "Платёж или возврат по записи в этом статусе запрещён.",
    ErrorCode.RECORD_NOT_DELETABLE: "Удалить можно только запланированную запись без платежей, расхода материалов и истории.",
    ErrorCode.DB_UNAVAILABLE: "База данных недоступна. Проверьте файл базы данных и повторите попытку.",
    ErrorCode.INVALID_ACTUAL_TIME: "Фактическое окончание должно быть позже фактического начала.",
    ErrorCode.REPORT_PERIOD_INVALID: "Период отчёта указан неверно.",
}

# Коды, для которых сообщение сервиса содержит важные подробности
# (тип и количество связей, нехватка материала, остаток к оплате).
_DETAILED_CODES = frozenset(
    {
        ErrorCode.VALIDATION,
        ErrorCode.HAS_RELATIONS,
        ErrorCode.STOCK_SHORTAGE,
        ErrorCode.PAYMENT_LIMIT,
        ErrorCode.REFUND_REQUIRED,
    }
)


def message_for_error(error: AppError) -> str:
    if error.code in _DETAILED_CODES and error.message.strip():
        return error.message.strip()
    return _MESSAGES.get(error.code, error.message.strip() or "Не удалось выполнить действие.")


def show_error(parent: QWidget | None, error: AppError, title: str = "Не удалось выполнить действие") -> None:
    box = QMessageBox(parent)
    box.setObjectName("errorDialog")
    box.setIcon(QMessageBox.Icon.Critical)
    box.setWindowTitle(title)
    box.setTextFormat(Qt.TextFormat.PlainText)
    box.setText(message_for_error(error))
    box.setStandardButtons(QMessageBox.StandardButton.Ok)
    ok_button = box.button(QMessageBox.StandardButton.Ok)
    if ok_button is not None:
        ok_button.setText("Понятно")
    box.exec()


def show_unexpected(parent: QWidget | None, error: BaseException) -> None:
    _LOG.error(
        "Непредвиденная ошибка интерфейса",
        exc_info=(type(error), error, error.__traceback__),
    )
    box = QMessageBox(parent)
    box.setObjectName("errorDialog")
    box.setIcon(QMessageBox.Icon.Critical)
    box.setWindowTitle("Непредвиденная ошибка")
    box.setTextFormat(Qt.TextFormat.PlainText)
    box.setText("Не удалось выполнить действие. Попробуйте ещё раз.")
    box.setStandardButtons(QMessageBox.StandardButton.Ok)
    ok_button = box.button(QMessageBox.StandardButton.Ok)
    if ok_button is not None:
        ok_button.setText("Понятно")
    box.exec()


def ask_confirmation(
    parent: QWidget | None,
    title: str,
    text: str,
    *,
    confirm_text: str = "Подтвердить",
    cancel_text: str = "Отмена",
) -> bool:
    box = QMessageBox(parent)
    box.setObjectName("confirmDialog")
    box.setIcon(QMessageBox.Icon.Question)
    box.setWindowTitle(title)
    box.setTextFormat(Qt.TextFormat.PlainText)
    box.setText(text)
    confirm_button = box.addButton(confirm_text, QMessageBox.ButtonRole.AcceptRole)
    cancel_button = box.addButton(cancel_text, QMessageBox.ButtonRole.RejectRole)
    box.setDefaultButton(cancel_button)
    box.exec()
    return box.clickedButton() is confirm_button


def run_guarded(
    parent: QWidget | None,
    action: Callable[[], T],
    *,
    on_error: Callable[[str], None] | None = None,
    title: str = "Не удалось выполнить действие",
) -> T | None:
    """Выполняет действие, показывая понятное сообщение вместо исключения."""

    try:
        return action()
    except AppError as exc:
        text = message_for_error(exc)
        if on_error is not None:
            on_error(text)
        else:
            show_error(parent, exc, title)
        return None
    except Exception as exc:  # noqa: BLE001 - граница интерфейса
        _LOG.exception("Непредвиденная ошибка интерфейса")
        if on_error is not None:
            on_error("Не удалось выполнить действие. Попробуйте ещё раз.")
        else:
            show_unexpected(parent, exc)
        return None


def install_exception_hook() -> None:
    previous = sys.excepthook

    def hook(exc_type, exc_value, exc_traceback):  # noqa: ANN001 - sys.excepthook
        if issubclass(exc_type, KeyboardInterrupt):
            previous(exc_type, exc_value, exc_traceback)
            return
        _LOG.error("Необработанная ошибка", exc_info=(exc_type, exc_value, exc_traceback))
        if QApplication.instance() is not None:
            show_unexpected(None, exc_value)
        else:
            previous(exc_type, exc_value, exc_traceback)

    sys.excepthook = hook
