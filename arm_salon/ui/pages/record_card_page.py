"""Карточка записи: статусы, оплаты, завершение и история."""

from __future__ import annotations

import logging

from PyQt6.QtCore import Qt, pyqtSignal
from PyQt6.QtWidgets import (
    QGridLayout,
    QHBoxLayout,
    QLabel,
    QPushButton,
    QScrollArea,
    QTableView,
    QVBoxLayout,
    QWidget,
)

from arm_salon.domain.enums import RecordStatus
from arm_salon.domain.errors import AppError, ErrorCode
from arm_salon.domain.formatting import format_datetime, format_money, format_quantity
from arm_salon.domain.models import (
    MaterialExpense,
    Payment,
    RecordCard,
    RecordHistoryEntry,
)
from arm_salon.services.catalog_service import CatalogService
from arm_salon.services.record_service import RecordService
from arm_salon.ui.dialogs.cancel import CancelDialog
from arm_salon.ui.dialogs.completion import CompletionDialog
from arm_salon.ui.dialogs.payment import PaymentDialog
from arm_salon.ui.dialogs.record_form import RecordFormDialog
from arm_salon.ui.dialogs.start import StartDialog
from arm_salon.ui.error_dialogs import ask_confirmation, message_for_error
from arm_salon.ui.models.catalog_table import CatalogTableModel, ColumnSpec
from arm_salon.ui.widgets.common import NoticeLabel, SectionCard, StatusBadge
from arm_salon.ui.widgets.tables import configure_table, stretch_columns

from arm_salon.domain.commands import NoShowRecordCommand, TransitionCommand

_LOG = logging.getLogger("arm_salon.ui")


class RecordCardPage(QWidget):
    back_requested = pyqtSignal()
    record_changed = pyqtSignal()
    record_deleted = pyqtSignal()

    def __init__(
        self,
        catalog: CatalogService,
        records: RecordService,
        parent=None,
    ) -> None:
        super().__init__(parent)
        self.setObjectName("recordCardPage")
        self.catalog = catalog
        self.records = records
        self.record_id: int | None = None
        self.card: RecordCard | None = None
        self._has_relations = False

        root = QVBoxLayout(self)
        root.setContentsMargins(24, 20, 24, 20)
        root.setSpacing(12)

        header = QHBoxLayout()
        header.setSpacing(10)
        self.back_button = QPushButton("К списку")
        self.back_button.setObjectName("cardBackAction")
        self.title_label = QLabel("Запись")
        self.title_label.setObjectName("cardTitle")
        self.status_badge = StatusBadge()
        self.status_badge.setObjectName("cardStatus")
        self.status_badge.setVisible(False)
        header.addWidget(self.back_button)
        header.addWidget(self.title_label)
        header.addWidget(self.status_badge)
        header.addStretch(1)

        self.confirm_button = self._action("Подтвердить", "cardConfirmAction")
        self.edit_button = self._action("Редактировать", "cardEditAction")
        self.start_button = self._action("Начать", "cardStartAction")
        self.complete_button = self._action("Завершить", "cardCompleteAction")
        self.cancel_button = self._action("Отменить", "cardCancelAction")
        self.no_show_button = self._action("Неявка", "cardNoShowAction")
        self.payment_button = self._action("Добавить платёж", "cardPaymentAction")
        self.refund_button = self._action("Оформить возврат", "cardRefundAction")
        self.delete_button = self._action("Удалить", "cardDeleteAction")
        self.delete_button.setProperty("danger", True)
        for button in (
            self.confirm_button,
            self.edit_button,
            self.start_button,
            self.complete_button,
            self.cancel_button,
            self.no_show_button,
            self.payment_button,
            self.refund_button,
            self.delete_button,
        ):
            header.addWidget(button)
        root.addLayout(header)

        self.notice = NoticeLabel("cardNotice")
        root.addWidget(self.notice)

        scroll = QScrollArea()
        scroll.setWidgetResizable(True)
        scroll.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        body = QWidget()
        body_layout = QVBoxLayout(body)
        body_layout.setContentsMargins(0, 0, 0, 0)
        body_layout.setSpacing(12)

        client_card = SectionCard("Клиент")
        client_grid = QGridLayout()
        client_grid.setHorizontalSpacing(14)
        client_grid.setVerticalSpacing(6)
        client_grid.setColumnStretch(0, 0)
        client_grid.setColumnStretch(1, 1)
        client_grid.setColumnStretch(2, 0)
        self.client_name = self._info_row(client_grid, 0, "ФИО")
        self.client_phone = self._info_row(client_grid, 1, "Телефон")
        client_card.layout_box.addLayout(client_grid)
        body_layout.addWidget(client_card)

        work_card = SectionCard("Мастер и услуга")
        work_grid = QGridLayout()
        work_grid.setHorizontalSpacing(14)
        work_grid.setVerticalSpacing(6)
        work_grid.setColumnStretch(0, 0)
        work_grid.setColumnStretch(1, 1)
        work_grid.setColumnStretch(2, 0)
        self.master_name = self._info_row(work_grid, 0, "Мастер")
        self.service_name = self._info_row(work_grid, 1, "Услуга")
        self.service_price = self._info_row(work_grid, 2, "Стоимость")
        self.service_duration = self._info_row(work_grid, 3, "Длительность")
        work_card.layout_box.addLayout(work_grid)
        body_layout.addWidget(work_card)

        time_card = SectionCard("Время")
        time_grid = QGridLayout()
        time_grid.setHorizontalSpacing(14)
        time_grid.setVerticalSpacing(6)
        time_grid.setColumnStretch(0, 0)
        time_grid.setColumnStretch(1, 1)
        time_grid.setColumnStretch(2, 0)
        self.planned_start = self._info_row(time_grid, 0, "Плановое начало")
        self.planned_end = self._info_row(time_grid, 1, "Плановое окончание")
        self.actual_start = self._info_row(time_grid, 2, "Фактическое начало")
        self.actual_end = self._info_row(time_grid, 3, "Фактическое окончание")
        time_card.layout_box.addLayout(time_grid)
        body_layout.addWidget(time_card)

        payment_card = SectionCard("Оплата")
        payment_grid = QGridLayout()
        payment_grid.setHorizontalSpacing(18)
        payment_grid.setVerticalSpacing(6)
        payment_grid.setColumnStretch(0, 0)
        payment_grid.setColumnStretch(1, 1)
        payment_grid.setColumnStretch(2, 0)
        self.price_value = self._info_row(payment_grid, 0, "Стоимость")
        self.payments_value = self._info_row(payment_grid, 1, "Платежи")
        self.refunds_value = self._info_row(payment_grid, 2, "Возвраты")
        self.paid_value = self._info_row(payment_grid, 3, "Оплачено")
        self.remaining_value = self._info_row(payment_grid, 4, "Остаток")
        self.debt_value = self._info_row(payment_grid, 5, "Долг")
        self.overpaid_value = self._info_row(payment_grid, 6, "Переплата")
        payment_card.layout_box.addLayout(payment_grid)

        self.payments_hint = QLabel("Платежей пока нет.")
        self.payments_hint.setObjectName("HintText")
        payment_card.layout_box.addWidget(self.payments_hint)
        self.payments_model = CatalogTableModel(
            [
                ColumnSpec("Дата", lambda row: format_datetime(row.paid_at)),
                ColumnSpec(
                    "Вид",
                    lambda row: "Оплата" if row.kind == "payment" else "Возврат",
                    alignment=Qt.AlignmentFlag.AlignCenter,
                ),
                ColumnSpec(
                    "Сумма",
                    lambda row: format_money(row.amount_kopecks),
                    alignment=Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter,
                ),
                ColumnSpec("Комментарий", lambda row: row.comment or "—"),
            ]
        )
        self.payments_table = QTableView()
        self.payments_table.setObjectName("cardPaymentsTable")
        self.payments_table.setModel(self.payments_model)
        self.payments_table.setMaximumHeight(180)
        configure_table(self.payments_table)
        stretch_columns(self.payments_table, [3])
        payment_card.layout_box.addWidget(self.payments_table)
        body_layout.addWidget(payment_card)

        materials_card = SectionCard("Материалы")
        self.materials_hint = QLabel("Материалы не списывались.")
        self.materials_hint.setObjectName("HintText")
        materials_card.layout_box.addWidget(self.materials_hint)
        self.materials_model = CatalogTableModel(
            [
                ColumnSpec("Материал", lambda row: row.material_name or "—"),
                ColumnSpec(
                    "Количество",
                    lambda row: f"{format_quantity(row.quantity_thousandths)} {row.unit or ''}".strip(),
                    alignment=Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter,
                ),
                ColumnSpec(
                    "Цена",
                    lambda row: format_money(row.unit_cost_kopecks),
                    alignment=Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter,
                ),
                ColumnSpec(
                    "Стоимость",
                    lambda row: format_money(row.total_cost_kopecks),
                    alignment=Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter,
                ),
            ]
        )
        self.materials_table = QTableView()
        self.materials_table.setObjectName("cardMaterialsTable")
        self.materials_table.setModel(self.materials_model)
        self.materials_table.setMaximumHeight(190)
        configure_table(self.materials_table)
        stretch_columns(self.materials_table, [0])
        materials_card.layout_box.addWidget(self.materials_table)
        self.materials_total = QLabel("Итого по материалам: 0,00 ₽")
        self.materials_total.setObjectName("TotalsText")
        materials_card.layout_box.addWidget(self.materials_total)
        body_layout.addWidget(materials_card)

        history_card = SectionCard("История")
        self.history_hint = QLabel("Изменений пока нет.")
        self.history_hint.setObjectName("HintText")
        history_card.layout_box.addWidget(self.history_hint)
        self.history_model = CatalogTableModel(
            [
                ColumnSpec("Когда", lambda row: format_datetime(row.changed_at)),
                ColumnSpec("Было", lambda row: row.from_status or "—"),
                ColumnSpec("Стало", lambda row: row.to_status),
                ColumnSpec("Комментарий", lambda row: row.comment or "—"),
            ]
        )
        self.history_table = QTableView()
        self.history_table.setObjectName("cardHistoryTable")
        self.history_table.setModel(self.history_model)
        self.history_table.setMaximumHeight(200)
        configure_table(self.history_table)
        stretch_columns(self.history_table, [3])
        history_card.layout_box.addWidget(self.history_table)
        body_layout.addWidget(history_card)

        comment_card = SectionCard("Комментарий")
        self.comment_value = QLabel("—")
        self.comment_value.setObjectName("ValueText")
        self.comment_value.setWordWrap(True)
        self.comment_value.setTextFormat(Qt.TextFormat.PlainText)
        comment_card.layout_box.addWidget(self.comment_value)
        body_layout.addWidget(comment_card)

        body_layout.addStretch(1)
        scroll.setWidget(body)
        root.addWidget(scroll, 1)

        self.back_button.clicked.connect(self.back_requested.emit)
        self.confirm_button.clicked.connect(self.confirm_record)
        self.edit_button.clicked.connect(self.edit_record)
        self.start_button.clicked.connect(self.start_record)
        self.complete_button.clicked.connect(self.complete_record)
        self.cancel_button.clicked.connect(self.cancel_record)
        self.no_show_button.clicked.connect(self.mark_no_show)
        self.payment_button.clicked.connect(self.add_payment)
        self.refund_button.clicked.connect(self.add_refund)
        self.delete_button.clicked.connect(self.delete_record)

        self._update_actions()

    @staticmethod
    def _action(text: str, object_name: str) -> QPushButton:
        button = QPushButton(text)
        button.setObjectName(object_name)
        return button

    @staticmethod
    def _info_row(grid: QGridLayout, row: int, title: str) -> QLabel:
        label = QLabel(title)
        label.setObjectName("FieldLabel")
        label.setMinimumWidth(180)
        value = QLabel("—")
        value.setObjectName("ValueText")
        value.setWordWrap(True)
        value.setTextFormat(Qt.TextFormat.PlainText)
        value.setTextInteractionFlags(Qt.TextInteractionFlag.TextSelectableByMouse)
        grid.addWidget(label, row, 0)
        grid.addWidget(value, row, 1)
        return value

    def open_record(self, record_id: int) -> None:
        self.record_id = int(record_id)
        self.notice.clear_message()
        self.reload()

    def refresh(self) -> None:
        if self.record_id is not None:
            self.reload()

    def reload(self) -> None:
        if self.record_id is None:
            return
        try:
            card = self.records.get_card(self.record_id)
            payments = self.records.payments(self.record_id)
            materials = self.records.materials(self.record_id)
            history = self.records.history(self.record_id)
        except AppError as exc:
            self.notice.show_message(message_for_error(exc))
            self._clear_values()
            return
        except Exception:  # noqa: BLE001 - граница экрана
            _LOG.exception("Не удалось загрузить карточку записи")
            self.notice.show_message("Не удалось загрузить запись. Попробуйте ещё раз.")
            self._clear_values()
            return
        self.card = card
        self._fill(card, payments, materials, history)

    def _clear_values(self) -> None:
        self.card = None
        self._has_relations = False
        self.title_label.setText("Запись")
        self.status_badge.setText("")
        self.status_badge.setVisible(False)
        for label in (
            self.client_name,
            self.client_phone,
            self.master_name,
            self.service_name,
            self.service_price,
            self.service_duration,
            self.planned_start,
            self.planned_end,
            self.actual_start,
            self.actual_end,
            self.price_value,
            self.payments_value,
            self.refunds_value,
            self.paid_value,
            self.remaining_value,
            self.debt_value,
            self.overpaid_value,
        ):
            label.setText("—")
        self.comment_value.setText("—")
        self.payments_model.set_rows([])
        self.payments_table.setVisible(False)
        self.payments_hint.setVisible(True)
        self.materials_model.set_rows([])
        self.materials_table.setVisible(False)
        self.materials_hint.setVisible(True)
        self.materials_total.setText("Итого по материалам: 0,00 ₽")
        self.history_model.set_rows([])
        self.history_table.setVisible(False)
        self.history_hint.setVisible(True)
        self._update_actions()

    def _fill(
        self,
        card: RecordCard,
        payments: list[Payment],
        materials: list[MaterialExpense],
        history: list[RecordHistoryEntry],
    ) -> None:
        self.title_label.setText(f"Запись №{card.record_id}")
        self.status_badge.set_status(card.status)
        self.status_badge.setVisible(True)
        self.client_name.setText(card.client_full_name)
        self.client_phone.setText(card.client_phone)
        self.master_name.setText(card.master_name)
        self.service_name.setText(card.service_name)
        self.service_price.setText(format_money(card.price_kopecks))
        self.service_duration.setText(f"{card.duration_minutes} мин")
        self.planned_start.setText(format_datetime(card.planned_start))
        self.planned_end.setText(format_datetime(card.planned_end))
        self.actual_start.setText(format_datetime(card.actual_start))
        self.actual_end.setText(format_datetime(card.actual_end))
        self.price_value.setText(format_money(card.price_kopecks))
        self.payments_value.setText(format_money(card.payments_kopecks))
        self.refunds_value.setText(format_money(card.refund_kopecks))
        self.paid_value.setText(format_money(card.net_paid_kopecks))
        self.remaining_value.setText(format_money(card.remaining_kopecks))
        self.debt_value.setText(format_money(card.debt_kopecks))
        self.overpaid_value.setText(format_money(card.overpaid_kopecks))
        self.comment_value.setText(card.comment or "—")

        self.payments_model.set_rows(payments)
        has_payments = bool(payments)
        self.payments_table.setVisible(has_payments)
        self.payments_hint.setVisible(not has_payments)

        self.materials_model.set_rows(materials)
        has_materials = bool(materials)
        self.materials_table.setVisible(has_materials)
        self.materials_hint.setVisible(not has_materials)
        total_materials = sum(row.total_cost_kopecks for row in materials)
        self.materials_total.setText(f"Итого по материалам: {format_money(total_materials)}")

        self.history_model.set_rows(history)
        has_history = bool(history)
        self.history_table.setVisible(has_history)
        self.history_hint.setVisible(not has_history)

        self._has_relations = has_payments or has_materials or has_history
        self._update_actions()

    def _update_actions(self) -> None:
        card = self.card
        if card is None:
            for button in (
                self.confirm_button,
                self.edit_button,
                self.start_button,
                self.complete_button,
                self.cancel_button,
                self.no_show_button,
                self.payment_button,
                self.refund_button,
                self.delete_button,
            ):
                button.setVisible(False)
            self.delete_button.setEnabled(False)
            return
        status = card.status
        self.confirm_button.setVisible(status == RecordStatus.PLANNED.value)
        self.edit_button.setVisible(
            status in (RecordStatus.PLANNED.value, RecordStatus.CONFIRMED.value)
        )
        self.start_button.setVisible(status == RecordStatus.CONFIRMED.value)
        self.complete_button.setVisible(status == RecordStatus.IN_PROGRESS.value)
        self.cancel_button.setVisible(
            status in (RecordStatus.PLANNED.value, RecordStatus.CONFIRMED.value)
        )
        self.no_show_button.setVisible(status == RecordStatus.CONFIRMED.value)
        self.payment_button.setVisible(
            status
            in (
                RecordStatus.PLANNED.value,
                RecordStatus.CONFIRMED.value,
                RecordStatus.IN_PROGRESS.value,
                RecordStatus.COMPLETED.value,
            )
            and card.remaining_kopecks > 0
        )
        self.refund_button.setVisible(
            status == RecordStatus.CANCELLED.value and card.net_paid_kopecks > 0
        )
        can_delete = status == RecordStatus.PLANNED.value and not self._has_relations
        self.delete_button.setVisible(can_delete)
        self.delete_button.setEnabled(can_delete)

    def _after_change(self) -> None:
        self.notice.clear_message()
        self.reload()
        self.record_changed.emit()

    def _action_error(self, error: AppError) -> None:
        self.notice.show_message(message_for_error(error))
        if error.code in (ErrorCode.STALE_STATE, ErrorCode.NOT_FOUND):
            self.reload()

    def confirm_record(self) -> None:
        if self.card is None:
            return
        try:
            self.records.confirm(
                TransitionCommand(self.card.record_id, self.card.status)
            )
        except AppError as exc:
            self._action_error(exc)
            return
        self._after_change()

    def edit_record(self) -> None:
        if self.card is None:
            return
        try:
            dialog = RecordFormDialog(self.catalog, self.records, record=self.card, parent=self)
        except AppError as exc:
            self._action_error(exc)
            return
        if dialog.exec():
            self._after_change()

    def start_record(self) -> None:
        if self.card is None:
            return
        dialog = StartDialog(self.records, self.card, parent=self)
        if dialog.exec():
            self._after_change()

    def complete_record(self) -> None:
        if self.card is None:
            return
        try:
            dialog = CompletionDialog(self.catalog, self.records, self.card, parent=self)
        except AppError as exc:
            self._action_error(exc)
            return
        if dialog.exec():
            self._after_change()

    def cancel_record(self) -> None:
        if self.card is None:
            return
        dialog = CancelDialog(self.records, self.card, parent=self)
        if dialog.exec():
            self._after_change()

    def mark_no_show(self) -> None:
        if self.card is None:
            return
        confirmed = ask_confirmation(
            self,
            "Неявка клиента",
            f"Отметить неявку клиента по записи №{self.card.record_id}?",
            confirm_text="Отметить неявку",
        )
        if not confirmed:
            return
        try:
            self.records.mark_no_show(
                NoShowRecordCommand(self.card.record_id, self.card.status)
            )
        except AppError as exc:
            self._action_error(exc)
            return
        self._after_change()

    def add_payment(self) -> None:
        if self.card is None:
            return
        dialog = PaymentDialog(self.records, self.card, kind="payment", parent=self)
        if dialog.exec():
            self._after_change()

    def add_refund(self) -> None:
        if self.card is None:
            return
        dialog = PaymentDialog(self.records, self.card, kind="refund", parent=self)
        if dialog.exec():
            self._after_change()

    def delete_record(self) -> None:
        if self.card is None:
            return
        confirmed = ask_confirmation(
            self,
            "Удаление записи",
            f"Удалить запись №{self.card.record_id}? Действие нельзя отменить.",
            confirm_text="Удалить",
        )
        if not confirmed:
            return
        try:
            self.records.delete(self.card.record_id)
        except AppError as exc:
            self._action_error(exc)
            return
        self.record_deleted.emit()
