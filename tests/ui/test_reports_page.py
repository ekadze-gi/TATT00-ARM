"""AC-15, AC-19, AC-21…AC-25 (UI): экран отчётов, пустые состояния и экспорт."""

from __future__ import annotations

import csv
import io
import re
import sys
import unittest
from collections import Counter
from pathlib import Path
from unittest import mock

from PyQt6.QtCore import QDate, Qt
from PyQt6.QtTest import QTest
from PyQt6.QtWidgets import QLabel, QLineEdit

from arm_salon.domain.commands import CreateRecordCommand, MaterialUsage
from arm_salon.domain.enums import RecordStatus
from arm_salon.ui.models.report_table import REPORT_R1, REPORT_R2, REPORT_R3
from arm_salon.ui.pages import reports_page as reports_page_module
from tests.ui.support import (
    SeededUiCase,
    assert_buttons_have_handlers,
    assert_no_forbidden_text,
    assert_widget_inside_window,
    auto_dialog,
)

P = RecordStatus.PLANNED.value
C = RecordStatus.CONFIRMED.value
I = RecordStatus.IN_PROGRESS.value

PERIOD_ERROR = "Дата начала не может быть позже даты окончания."

R1_HEADERS = (
    "№",
    "Дата/время",
    "Клиент",
    "Телефон",
    "Мастер",
    "Услуга",
    "Статус",
    "Длит. план, мин",
    "Длит. факт, мин",
    "Стоимость",
    "Оплачено",
    "Остаток",
)
R2_HEADERS = (
    "Группа",
    "Количество",
    "Выручка",
    "Средний чек",
    "Себестоимость материалов",
    "Маржа",
)
R3_HEADERS = (
    "Тип",
    "Клиент",
    "Телефон",
    "Мастер",
    "Плановая дата/время",
    "Статус",
    "Стоимость",
    "Оплачено",
    "Долг",
    "Дней",
)

STATUSES = {
    "Запланирована",
    "Подтверждена",
    "В работе",
    "Завершена",
    "Отменена",
    "Неявка",
}
MONEY_RE = re.compile(r"^-?\d{1,3}(?: \d{3})*,\d{2} ₽$")
DATETIME_RE = re.compile(r"^\d{2}\.\d{2}\.\d{4} \d{2}:\d{2}$")
DURATION_RE = re.compile(r"^\d+ мин$")
DAYS_RE = re.compile(r"^\d+$")

# seed-запись 1 (A16/A18): 15.08.2026T12:00, услуга 1, без долга.
R1_SINGLE_DAY_ROW = (
    "1",
    "15.08.2026 12:00",
    "Щукин Пётр Андреевич",
    "+7 (999) 123-45-67",
    "Ёлкин Артём Викторович",
    "Тату-реализм",
    "Завершена",
    "240 мин",
    "240 мин",
    "18 000,00 ₽",
    "18 000,00 ₽",
    "0,00 ₽",
)
R1_SINGLE_DAY_TOTALS = (
    "Итого: 1 запись · Σ план: 240 мин · Σ факт: 240 мин · "
    "Стоимость: 18 000,00 ₽ · Оплачено: 18 000,00 ₽ · Остаток: 0,00 ₽"
)
R2_SINGLE_DAY_ROW = (
    "Ёлкин Артём Викторович",
    "1",
    "18 000,00 ₽",
    "18 000,00 ₽",
    "329,75 ₽",
    "17 670,25 ₽",
)
R2_SINGLE_DAY_TOTALS = (
    "Итого: 1 запись · Выручка: 18 000,00 ₽ · Средний чек: 18 000,00 ₽ · "
    "Себестоимость: 329,75 ₽ · Маржа: 17 670,25 ₽"
)


class ReportsPageUiTest(SeededUiCase):
    def setUp(self) -> None:
        super().setUp()
        self.page = self.window.reports_page

    # --- помощники -------------------------------------------------------
    def open_reports(self) -> None:
        self.window.select_page(6)
        self.process()
        self.assertEqual(self.window.stack.currentIndex(), 6)
        self.assertIs(self.window.stack.currentWidget(), self.page)

    def set_kind(self, kind: str) -> None:
        index = self.page.kind_combo.findData(kind)
        self.assertGreaterEqual(index, 0, f"Нет вида отчёта {kind!r}")
        self.page.kind_combo.setCurrentIndex(index)
        self.process()

    def set_period(
        self,
        start: tuple[int, int, int],
        end: tuple[int, int, int],
    ) -> None:
        self.page.from_edit.setDate(QDate(*start))
        self.page.to_edit.setDate(QDate(*end))
        self.process()

    def set_combo_data(self, combo, data) -> None:
        index = combo.findData(data)
        self.assertGreaterEqual(index, 0, f"Нет значения {data!r}")
        combo.setCurrentIndex(index)
        self.process()

    def headers(self) -> tuple[str, ...]:
        return tuple(
            str(self.page.model.headerData(column, Qt.Orientation.Horizontal))
            for column in range(self.page.model.columnCount())
        )

    def cell(self, row: int, column: int) -> str:
        return str(self.page.model.index(row, column).data())

    def row_cells(self, row: int) -> tuple[str, ...]:
        return tuple(
            self.cell(row, column)
            for column in range(self.page.model.columnCount())
        )

    def db_snapshot(self) -> dict[str, int]:
        tables = ("record", "record_history", "payment", "material_expense")
        with self.db() as conn:
            return {
                table: int(conn.execute(f"SELECT COUNT(*) FROM {table}").fetchone()[0])
                for table in tables
            }

    # --- AC-15 -----------------------------------------------------------
    def test_ac15_reports_page_has_report_choice_parameters_table_and_export(
        self,
    ) -> None:
        self.open_reports()
        page = self.page
        self.assertEqual(page.objectName(), "reportsPage")

        expected_kinds = (
            (REPORT_R1, "Р-1. Записи за период"),
            (REPORT_R2, "Р-2. Сводка по мастерам и услугам"),
            (REPORT_R3, "Р-3. Проблемные записи"),
        )
        self.assertEqual(
            tuple(
                (page.kind_combo.itemData(index), page.kind_combo.itemText(index))
                for index in range(page.kind_combo.count())
            ),
            expected_kinds,
        )

        for name in (
            "kind_combo",
            "from_edit",
            "to_edit",
            "master_combo",
            "status_combo",
            "grouping_combo",
            "issue_type_combo",
            "sort_combo",
            "direction_combo",
            "table",
            "model",
            "empty",
            "totals_label",
            "generate_button",
            "reset_button",
            "export_button",
        ):
            with self.subTest(attribute=name):
                self.assertIsNotNone(getattr(page, name, None))
        self.assertIs(page.table.model(), page.model)
        self.assertEqual(page.export_button.text(), "Экспорт CSV")

        labels = {
            label.text()
            for label in page.findChildren(QLabel)
            if label.objectName() == "FieldLabel"
        }
        required = {"Тип отчёта *", "Дата с *", "Дата по *"}
        self.assertTrue(required <= labels, required - labels)
        self.assertEqual({text for text in labels if text.endswith("*")}, required)
        for text in labels:
            if "*" in text:
                self.assertTrue(text.endswith(" *"), f"Ярлык {text!r} без пробела перед *")

        # Раздел не требует входа, пароля и обязательных идентификаторов.
        self.assertFalse(
            any("id" in text.casefold() for text in required),
            "Среди обязательных полей не должно быть ID",
        )
        for widget in page.findChildren(QLineEdit):
            haystack = " ".join(
                (
                    widget.objectName(),
                    widget.accessibleName(),
                    widget.placeholderText(),
                )
            ).casefold()
            for forbidden in ("login", "password", "логин", "пароль"):
                self.assertNotIn(forbidden, haystack)

    # --- AC-22 -----------------------------------------------------------
    def test_ac22_r1_columns_row_and_totals(self) -> None:
        self.open_reports()
        self.set_kind(REPORT_R1)
        self.set_period((2026, 8, 15), (2026, 8, 15))

        self.assertEqual(self.headers(), R1_HEADERS)
        self.assertEqual(self.page.model.rowCount(), 1)
        self.assertEqual(self.row_cells(0), R1_SINGLE_DAY_ROW)
        self.assertEqual(self.page.totals_label.text(), R1_SINGLE_DAY_TOTALS)
        self.assertEqual(self.page.stack.currentIndex(), 0)
        self.assertTrue(self.page.export_button.isEnabled())

    def test_ac22_r1_period_includes_the_whole_end_day(self) -> None:
        self.open_reports()
        self.set_kind(REPORT_R1)
        self.set_period((2026, 8, 14), (2026, 8, 15))
        self.assertEqual(self.page.model.rowCount(), 1)
        self.assertEqual(self.row_cells(0), R1_SINGLE_DAY_ROW)

        self.set_period((2026, 8, 14), (2026, 8, 14))
        self.assertEqual(self.page.model.rowCount(), 0)
        self.assertEqual(self.page.stack.currentIndex(), 1)

    def test_ac22_r1_master_and_status_filters_apply(self) -> None:
        self.open_reports()
        self.set_kind(REPORT_R1)
        self.set_period((2026, 1, 1), (2026, 12, 31))
        total = self.page.model.rowCount()
        self.assertGreater(total, 1)

        self.set_combo_data(self.page.master_combo, 1)
        master_name = self.catalog.get_master(1).full_name
        self.assertGreater(self.page.model.rowCount(), 0)
        self.assertLess(self.page.model.rowCount(), total)
        self.assertEqual(
            {
                self.cell(row, 4)
                for row in range(self.page.model.rowCount())
            },
            {master_name},
        )

        master_count = self.page.model.rowCount()
        self.set_combo_data(self.page.status_combo, "Завершена")
        self.assertGreater(self.page.model.rowCount(), 0)
        self.assertLessEqual(self.page.model.rowCount(), master_count)
        self.assertEqual(
            {
                self.cell(row, 6)
                for row in range(self.page.model.rowCount())
            },
            {"Завершена"},
        )

    def test_ac22_r1_sort_controls_reorder_rows(self) -> None:
        self.open_reports()
        self.set_kind(REPORT_R1)
        self.set_period((2026, 1, 1), (2026, 12, 31))

        self.set_combo_data(self.page.sort_combo, "price_kopecks")
        self.assertEqual(self.page.direction_combo.currentData(), "asc")
        prices = [int(row.price_kopecks) for row in self.page.model.rows]
        self.assertEqual(prices, sorted(prices))

        self.set_combo_data(self.page.direction_combo, "desc")
        prices_desc = [int(row.price_kopecks) for row in self.page.model.rows]
        self.assertEqual(prices_desc, sorted(prices_desc, reverse=True))

    # --- AC-23 -----------------------------------------------------------
    def test_ac23_r2_by_master_revenue_cost_margin_and_totals(self) -> None:
        self.open_reports()
        self.set_kind(REPORT_R2)
        self.set_period((2026, 8, 15), (2026, 8, 15))

        self.assertEqual(self.headers(), R2_HEADERS)
        self.assertEqual(self.page.model.rowCount(), 1)
        self.assertEqual(self.row_cells(0), R2_SINGLE_DAY_ROW)
        self.assertEqual(self.page.totals_label.text(), R2_SINGLE_DAY_TOTALS)
        for text in self.row_cells(0) + (self.page.totals_label.text(),):
            lowered = text.casefold()
            for marker in ("nan", "inf", "∞"):
                self.assertNotIn(marker, lowered)

    def test_ac23_r2_grouping_by_service_switches_group_names(self) -> None:
        self.open_reports()
        self.set_kind(REPORT_R2)
        self.set_period((2026, 8, 15), (2026, 8, 15))
        self.set_combo_data(self.page.grouping_combo, "service")

        self.assertEqual(self.headers(), R2_HEADERS)
        self.assertEqual(self.page.model.rowCount(), 1)
        self.assertEqual(
            self.row_cells(0),
            ("Тату-реализм",) + R2_SINGLE_DAY_ROW[1:],
        )
        self.assertEqual(self.page.totals_label.text(), R2_SINGLE_DAY_TOTALS)

    def test_f3_r2_grouping_by_service_with_master_filter(self) -> None:
        service_a = self.create_service(
            name="F3-услуга A", price_kopecks=100_000, duration_minutes=60
        )
        service_b = self.create_service(
            name="F3-услуга B", price_kopecks=50_000, duration_minutes=60
        )
        master = self.create_master(service_ids=(service_a.id, service_b.id))
        other_master = self.create_master(service_ids=(service_a.id,))
        client = self.create_client(last_name="Ф3", first_name="Клиент")

        def complete_record(
            service, owner, planned_start: str, materials: tuple[MaterialUsage, ...]
        ) -> None:
            card = self.records.create(
                CreateRecordCommand(
                    client_id=client.id,
                    master_id=owner.id,
                    service_id=service.id,
                    planned_start=planned_start,
                )
            )
            self.records.confirm(card.record_id, P)
            self.records.start(
                card.record_id, C, actual_start=planned_start.replace(":00", ":05", 1)
            )
            self.records.complete(
                card.record_id,
                I,
                planned_start.replace("10:00:00", "11:05:00"),
                materials=materials,
            )

        complete_record(
            service_a, master, "2027-07-01T10:00:00", (MaterialUsage(1, 1000),)
        )
        complete_record(
            service_a, master, "2027-07-02T10:00:00", (MaterialUsage(1, 1000),)
        )
        complete_record(
            service_b, master, "2027-07-03T10:00:00", (MaterialUsage(2, 2000),)
        )
        # Другая запись того же периода: не должна попасть в отчёт мастера.
        complete_record(
            service_a, other_master, "2027-07-04T10:00:00", (MaterialUsage(1, 1000),)
        )
        # Незавершённая запись мастера: в Р-2 не попадает.
        self.records.create(
            CreateRecordCommand(
                client_id=client.id,
                master_id=master.id,
                service_id=service_a.id,
                planned_start="2027-07-05T10:00:00",
            )
        )

        self.open_reports()
        self.set_kind(REPORT_R2)
        self.set_combo_data(self.page.grouping_combo, "service")
        self.set_combo_data(self.page.master_combo, master.id)
        self.set_period((2027, 7, 1), (2027, 7, 31))

        self.assertEqual(self.page.model.rowCount(), 2)
        self.assertEqual(
            self.row_cells(0),
            (
                "F3-услуга A",
                "2",
                "2 000,00 ₽",
                "1 000,00 ₽",
                "17,00 ₽",
                "1 983,00 ₽",
            ),
        )
        self.assertEqual(
            self.row_cells(1),
            (
                "F3-услуга B",
                "1",
                "500,00 ₽",
                "500,00 ₽",
                "25,00 ₽",
                "475,00 ₽",
            ),
        )
        self.assertEqual(
            self.page.totals_label.text(),
            "Итого: 3 записи · Выручка: 2 500,00 ₽ · Средний чек: 833,33 ₽ · "
            "Себестоимость: 42,00 ₽ · Маржа: 2 458,00 ₽",
        )

    # --- AC-24 -----------------------------------------------------------
    def test_ac24_r3_types_days_and_totals(self) -> None:
        # A16: широкий период Р-3 — 14 строк (6 долгов, 4 неявки, 4 просрочки);
        # значения сверены с фикстурой seed_demo.
        self.open_reports()
        self.set_kind(REPORT_R3)
        self.set_period((2026, 1, 1), (2026, 12, 31))

        self.assertEqual(self.headers(), R3_HEADERS)
        rows = list(self.page.model.rows)
        self.assertEqual(
            Counter(row.issue_type for row in rows),
            {"Долг": 6, "Неявка": 4, "Просрочена": 4},
        )
        for number, row in enumerate(rows):
            with self.subTest(row=number, issue=row.issue_type):
                self.assertIsInstance(row.days, int)
                self.assertNotIsInstance(row.days, bool)
                self.assertGreaterEqual(row.days, 0)
                self.assertIn(self.cell(number, 5), STATUSES)
                self.assertRegex(self.cell(number, 4), DATETIME_RE)
                for column in (6, 7, 8):
                    self.assertRegex(self.cell(number, column), MONEY_RE)
                self.assertRegex(self.cell(number, 9), DAYS_RE)

        self.assertEqual(
            self.page.totals_label.text(),
            "Итого: 14 записей · Долг: 6 · Неявка: 4 · Просрочена: 4 · "
            "Σ долг: 64 000,00 ₽",
        )

    def test_ac24_r3_sort_by_debt_and_date(self) -> None:
        self.open_reports()
        self.set_kind(REPORT_R3)
        self.set_period((2026, 1, 1), (2026, 12, 31))

        self.set_combo_data(self.page.sort_combo, "debt_kopecks")
        self.assertEqual(self.page.direction_combo.currentData(), "desc")
        debts = [int(row.debt_kopecks) for row in self.page.model.rows]
        self.assertEqual(debts, sorted(debts, reverse=True))

        self.set_combo_data(self.page.sort_combo, "planned_start")
        self.assertEqual(self.page.direction_combo.currentData(), "asc")
        starts = [str(row.planned_start) for row in self.page.model.rows]
        self.assertEqual(starts, sorted(starts))

    # --- AC-19 -----------------------------------------------------------
    def test_ac19_empty_report_for_each_kind_shows_message_and_disables_export(
        self,
    ) -> None:
        self.open_reports()
        self.set_period((1900, 1, 1), (1900, 1, 2))
        expected = (
            (REPORT_R1, "За выбранный период записей нет. Измените период или фильтры."),
            (REPORT_R2, "За выбранный период завершённых записей нет."),
            (REPORT_R3, "Проблемных записей за выбранный период нет."),
        )
        for kind, message in expected:
            with self.subTest(kind=kind):
                self.set_kind(kind)
                self.assertEqual(self.page.stack.currentIndex(), 1)
                self.assertEqual(self.page.empty.title_label.text(), "Отчёт пуст")
                self.assertEqual(self.page.empty.message_label.text(), message)
                self.assertFalse(self.page.empty.action_button.isVisibleTo(self.page))
                self.assertEqual(self.page.totals_label.text(), "")
                self.assertEqual(self.page.model.rowCount(), 0)
                self.assertFalse(self.page.export_button.isEnabled())
                for text in (message, self.page.totals_label.text()):
                    lowered = text.casefold()
                    for marker in ("nan", "inf", "∞"):
                        self.assertNotIn(marker, lowered)

        with mock.patch.object(reports_page_module, "ExportDialog") as dialog_class:
            self.page.open_export()
            self.process()
        dialog_class.assert_not_called()
        assert_no_forbidden_text(self, self.page)

    def test_ac19_reversed_period_shows_russian_message_for_each_kind(self) -> None:
        unhandled: list[BaseException] = []
        old_hook = sys.excepthook

        def collect(exc_type, exc, tb) -> None:
            unhandled.append(exc)

        sys.excepthook = collect
        self.addCleanup(setattr, sys, "excepthook", old_hook)

        self.open_reports()
        self.set_period((2026, 12, 31), (2026, 1, 1))

        for kind in (REPORT_R1, REPORT_R2, REPORT_R3):
            with self.subTest(kind=kind):
                self.set_kind(kind)
                self.assertTrue(self.page.notice.isVisible())
                self.assertEqual(self.page.notice.text(), PERIOD_ERROR)
                self.assertEqual(
                    self.page.empty.title_label.text(), "Проверьте период"
                )
                self.assertEqual(self.page.empty.message_label.text(), PERIOD_ERROR)
                self.assertEqual(self.page.model.rowCount(), 0)
                self.assertFalse(self.page.export_button.isEnabled())
                assert_no_forbidden_text(self, self.page)
        self.assertEqual(unhandled, [])

    def test_f5_invalid_period_clears_rows_and_totals_until_fixed(self) -> None:
        self.open_reports()
        self.set_kind(REPORT_R1)
        self.set_period((2026, 8, 15), (2026, 8, 15))
        self.assertEqual(self.page.model.rowCount(), 1)
        self.assertEqual(self.page.totals_label.text(), R1_SINGLE_DAY_TOTALS)
        self.assertTrue(self.page.export_button.isEnabled())

        self.set_period((2026, 12, 31), (2026, 1, 1))
        self.assertEqual(self.page.model.rowCount(), 0)
        self.assertEqual(self.page.totals_label.text(), "")
        self.assertTrue(self.page.notice.isVisible())
        self.assertEqual(self.page.notice.text(), PERIOD_ERROR)
        self.assertEqual(self.page.empty.title_label.text(), "Проверьте период")
        self.assertFalse(self.page.export_button.isEnabled())

        self.set_period((2026, 8, 15), (2026, 8, 15))
        self.assertEqual(self.page.model.rowCount(), 1)
        self.assertEqual(self.page.totals_label.text(), R1_SINGLE_DAY_TOTALS)
        self.assertFalse(self.page.notice.isVisible())
        self.assertTrue(self.page.export_button.isEnabled())

    # --- AC-21 -----------------------------------------------------------
    def test_ac21_reports_page_has_required_labels_and_no_idle_buttons(self) -> None:
        self.open_reports()
        assert_no_forbidden_text(self, self.page)
        labels = {
            label.text()
            for label in self.page.findChildren(QLabel)
            if label.objectName() == "FieldLabel"
        }
        required = {"Тип отчёта *", "Дата с *", "Дата по *"}
        self.assertTrue(required <= labels, required - labels)
        for text in labels:
            if "*" in text:
                self.assertTrue(text.endswith(" *"), f"Ярлык {text!r} без пробела перед *")
        assert_buttons_have_handlers(self, self.page)

    def test_ac21_reports_page_fits_1280x720_without_clipping(self) -> None:
        self.assertEqual(self.window.width(), 1280)
        self.assertEqual(self.window.height(), 720)
        self.window.resize(1280, 720)
        self.open_reports()

        title = self.page.findChild(QLabel, "PageTitle")
        self.assertIsNotNone(title)
        assert_widget_inside_window(self, self.window, title, label="Заголовок отчётов")
        for label, widget in (
            ("Тип отчёта", self.page.kind_combo),
            ("Дата с", self.page.from_edit),
            ("Дата по", self.page.to_edit),
            ("Таблица отчёта", self.page.table),
            ("Итоги отчёта", self.page.totals_label),
            ("Кнопка формирования", self.page.generate_button),
            ("Кнопка экспорта", self.page.export_button),
        ):
            with self.subTest(widget=label):
                assert_widget_inside_window(self, self.window, widget, label=label)

    def test_ac21_reports_page_uses_unified_formats_and_text_statuses(self) -> None:
        self.open_reports()

        self.set_kind(REPORT_R1)
        self.set_period((2026, 8, 15), (2026, 8, 15))
        self.assertRegex(self.cell(0, 1), DATETIME_RE)
        self.assertIn(self.cell(0, 6), STATUSES)
        for column in (7, 8):
            self.assertRegex(self.cell(0, column), DURATION_RE)
        for column in (9, 10, 11):
            self.assertRegex(self.cell(0, column), MONEY_RE)

        self.set_kind(REPORT_R2)
        for column in (2, 3, 4, 5):
            self.assertRegex(self.cell(0, column), MONEY_RE)
        self.assertRegex(self.cell(0, 1), DAYS_RE)

        self.set_kind(REPORT_R3)
        self.set_period((2026, 1, 1), (2026, 12, 31))
        for row in range(self.page.model.rowCount()):
            with self.subTest(row=row):
                self.assertIn(self.cell(row, 0), {"Долг", "Неявка", "Просрочена"})
                self.assertRegex(self.cell(row, 4), DATETIME_RE)
                self.assertIn(self.cell(row, 5), STATUSES)
                for column in (6, 7, 8):
                    self.assertRegex(self.cell(row, column), MONEY_RE)
                self.assertRegex(self.cell(row, 9), DAYS_RE)

    def test_ac21_f5_refreshes_reports_page(self) -> None:
        self.open_reports()
        self.set_kind(REPORT_R1)
        self.set_period((2026, 12, 1), (2026, 12, 31))
        before = self.page.model.rowCount()

        booking = self.make_booking(planned_start="2026-12-10T10:00:00")
        self.records.confirm(booking.record_id, P)
        self.records.start(
            booking.record_id, C, actual_start="2026-12-10T10:05:00"
        )
        self.records.complete(
            booking.record_id, I, "2026-12-10T11:05:00"
        )

        self.window.activateWindow()
        self.process()
        QTest.keyClick(self.window, Qt.Key.Key_F5)
        self.process()

        self.assertEqual(self.page.model.rowCount(), before + 1)

    # --- AC-25 -----------------------------------------------------------
    def test_ac25_export_writes_title_period_filters_headers_and_screen_rows(
        self,
    ) -> None:
        self.open_reports()
        self.set_kind(REPORT_R1)
        self.set_period((2026, 8, 15), (2026, 8, 15))
        self.set_combo_data(self.page.master_combo, 1)
        self.set_combo_data(self.page.status_combo, "Завершена")
        self.assertEqual(self.page.model.rowCount(), 1)
        self.assertTrue(self.page.export_button.isEnabled())

        before = self.db_snapshot()
        target = Path(self._tmp.name) / "report.csv"

        def interact(dialog) -> None:
            dialog.path_edit.setText(str(target))
            dialog.primary_button.click()

        with auto_dialog(reports_page_module, "ExportDialog", interact):
            self.page.open_export()
        self.process()

        self.assertTrue(self.page.info_label.isVisible())
        self.assertIn(str(target), self.page.info_label.text())
        self.assertTrue(target.is_file())

        raw = target.read_bytes()
        self.assertTrue(raw.startswith(b"\xef\xbb\xbf"), "CSV должен начинаться с BOM")
        self.assertEqual(
            raw.count(b"\n"),
            raw.count(b"\r\n"),
            "Все переводы строк в CSV должны быть CRLF",
        )
        self.assertIn("Щукин".encode("utf-8"), raw)
        self.assertIn("Ёлкин".encode("utf-8"), raw)

        rows = list(
            csv.reader(
                io.StringIO(raw.decode("utf-8-sig")),
                delimiter=";",
            )
        )
        self.assertEqual(rows[0], ["Р-1. Записи за период"])
        self.assertEqual(rows[1], ["Период", "15.08.2026 — 15.08.2026"])
        self.assertEqual(rows[2][0], "Фильтры")
        filters = rows[2][1]
        self.assertIn("Мастер: Ёлкин Артём Викторович", filters)
        self.assertIn("Статус: Завершена", filters)
        self.assertIn("Сортировка: Дата/время, по возрастанию", filters)
        self.assertEqual(rows[3], [])
        self.assertEqual(tuple(rows[4]), self.headers())
        self.assertEqual(tuple(rows[5]), self.page.model.formatted_rows()[0])
        self.assertIn(["Σ стоимость", "18 000,00 ₽"], rows)

        self.assertEqual(self.db_snapshot(), before)
        self.assertEqual(list(Path(self._tmp.name).glob(".*.tmp")), [])


if __name__ == "__main__":
    unittest.main()
