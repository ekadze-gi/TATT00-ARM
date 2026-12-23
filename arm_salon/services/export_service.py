"""Экспорт готового отчёта в CSV (A12, AC-25).

Сервис не обращается к базе данных: он получает уже сформированный
документ отчёта, пишет его во временный файл рядом с целевым и атомарно
заменяет целевой файл. Кодировка UTF-8-sig, разделитель ``;``, переводы
строк CRLF.
"""

from __future__ import annotations

import csv
import os
import tempfile
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Mapping, Sequence

from arm_salon.domain.dates import parse_iso
from arm_salon.domain.enums import RecordStatus
from arm_salon.domain.errors import AppError
from arm_salon.domain.formatting import format_datetime, format_money, format_phone

REPORT_EMPTY = "REPORT_EMPTY"
EXPORT_FAILED = "EXPORT_FAILED"

COLUMN_TEXT = "text"
COLUMN_MONEY = "money"
COLUMN_INT = "int"
COLUMN_DATETIME = "datetime"
COLUMN_PHONE = "phone"

# Excel/LibreOffice formula prefixes; TAB and CR also open formula contexts.
_DANGEROUS_PREFIXES = frozenset({"=", "+", "-", "@", "\t", "\r"})

_COLUMN_KIND_ALIASES = {
    "text": COLUMN_TEXT,
    "string": COLUMN_TEXT,
    "str": COLUMN_TEXT,
    "money": COLUMN_MONEY,
    "currency": COLUMN_MONEY,
    "amount": COLUMN_MONEY,
    "int": COLUMN_INT,
    "integer": COLUMN_INT,
    "number": COLUMN_INT,
    "datetime": COLUMN_DATETIME,
    "date": COLUMN_DATETIME,
    "time": COLUMN_DATETIME,
    "phone": COLUMN_PHONE,
    "tel": COLUMN_PHONE,
    "telephone": COLUMN_PHONE,
}

# Columns whose values are numbers, money, dates or phone numbers must be
# written byte-for-byte as before (AC-SEC-2). Everything else is text.
_NON_TEXT_COLUMNS = {
    "№": COLUMN_INT,
    "количество": COLUMN_INT,
    "дней": COLUMN_INT,
    "длит. план, мин": COLUMN_INT,
    "длит. факт, мин": COLUMN_INT,
    "длительность": COLUMN_INT,
    "длит.": COLUMN_INT,
    "число": COLUMN_INT,
    "кол-во": COLUMN_INT,
    "count": COLUMN_INT,
    "quantity": COLUMN_INT,
    "days": COLUMN_INT,
    "стоимость": COLUMN_MONEY,
    "оплачено": COLUMN_MONEY,
    "остаток": COLUMN_MONEY,
    "выручка": COLUMN_MONEY,
    "средний чек": COLUMN_MONEY,
    "себестоимость материалов": COLUMN_MONEY,
    "себестоимость": COLUMN_MONEY,
    "маржа": COLUMN_MONEY,
    "долг": COLUMN_MONEY,
    "сумма": COLUMN_MONEY,
    "сумма, ₽": COLUMN_MONEY,
    "сумма, руб.": COLUMN_MONEY,
    "цена": COLUMN_MONEY,
    "цена, ₽": COLUMN_MONEY,
    "цена, руб.": COLUMN_MONEY,
    "стоимость, ₽": COLUMN_MONEY,
    "стоимость, руб.": COLUMN_MONEY,
    "деньги": COLUMN_MONEY,
    "итого": COLUMN_MONEY,
    "всего": COLUMN_MONEY,
    "прибыль": COLUMN_MONEY,
    "доход": COLUMN_MONEY,
    "расход": COLUMN_MONEY,
    "баланс": COLUMN_MONEY,
    "total": COLUMN_MONEY,
    "sum": COLUMN_MONEY,
    "price": COLUMN_MONEY,
    "cost": COLUMN_MONEY,
    "revenue": COLUMN_MONEY,
    "margin": COLUMN_MONEY,
    "debt": COLUMN_MONEY,
    "дата/время": COLUMN_DATETIME,
    "дата и время": COLUMN_DATETIME,
    "плановая дата/время": COLUMN_DATETIME,
    "плановая дата и время": COLUMN_DATETIME,
    "дата": COLUMN_DATETIME,
    "время": COLUMN_DATETIME,
    "период": COLUMN_DATETIME,
    "телефон": COLUMN_PHONE,
    "телефон клиента": COLUMN_PHONE,
    "тел.": COLUMN_PHONE,
}

_EMPTY_MESSAGE = "В отчёте нет данных для экспорта."
_FAILED_MESSAGE = (
    "Не удалось сохранить отчёт в файл. Проверьте путь и попробуйте ещё раз."
)

_ACTIVE_REMAINING_STATUSES = frozenset(
    {
        RecordStatus.PLANNED.value,
        RecordStatus.CONFIRMED.value,
        RecordStatus.IN_PROGRESS.value,
        RecordStatus.COMPLETED.value,
    }
)


@dataclass(frozen=True)
class ExportResult:
    """Результат успешной выгрузки."""

    path: Path
    rows_written: int
    bytes_written: int

    @property
    def row_count(self) -> int:
        return self.rows_written

    @property
    def size_bytes(self) -> int:
        return self.bytes_written


@dataclass(frozen=True)
class ReportDocument:
    """Готовый к выгрузке отчёт: шапка, колонки, строки и итоги.

    ``column_kinds`` необязателен: если он не задан или не совпадает по
    длине с ``columns``, тип колонки определяется по заголовку. Неизвестные
    колонки считаются текстовыми, чтобы не пропустить формулу.
    """

    title: str
    period: str
    filters: tuple[str, ...]
    columns: tuple[str, ...]
    rows: tuple[tuple[str, ...], ...]
    totals: tuple[tuple[str, str], ...] = ()
    column_kinds: tuple[str, ...] = ()


def _column_key(value: object) -> str:
    return str(value).strip().casefold()


def _normalize_column_kind(value: object) -> str:
    return _COLUMN_KIND_ALIASES.get(_column_key(value), COLUMN_TEXT)


def _kind_for_header(header: object) -> str:
    key = _column_key(header)
    if key in _COLUMN_KIND_ALIASES:
        return _COLUMN_KIND_ALIASES[key]
    return _NON_TEXT_COLUMNS.get(key, COLUMN_TEXT)


def column_kinds_for(document: ReportDocument) -> tuple[str, ...]:
    """Типы колонок документа: явные или выведенные из заголовков."""

    explicit = tuple(document.column_kinds)
    if explicit and len(explicit) == len(document.columns):
        return tuple(_normalize_column_kind(kind) for kind in explicit)
    return tuple(_kind_for_header(header) for header in document.columns)


def neutralize_csv_cell(value: Any, column_kind: str = COLUMN_TEXT) -> Any:
    """Экранирует формулу в текстовой ячейке, не меняя саму строку.

    Опасным считается первый символ значения или первый символ после
    ``lstrip()``. Пробелы и прочие символы не удаляются: добавляется только
    ведущий апостроф. Нетекстовые колонки возвращаются без изменений.
    """

    if (
        _normalize_column_kind(column_kind) != COLUMN_TEXT
        or not isinstance(value, str)
    ):
        return value
    if value[:1] in _DANGEROUS_PREFIXES:
        return "'" + value
    stripped = value.lstrip()
    if stripped and stripped[0] in _DANGEROUS_PREFIXES:
        return "'" + value
    return value


class ExportService:
    """Пишет CSV без частичных файлов и без изменения базы данных."""

    def export_csv(
        self,
        result: Any,
        path: str | Path,
        *,
        title: str | None = None,
        period: str | None = None,
        filters: Sequence[str] | None = None,
    ) -> ExportResult:
        try:
            document = _as_document(
                result,
                title=title,
                period=period,
                filters=filters,
            )
        except AppError:
            raise
        except Exception as exc:  # noqa: BLE001 - граница подготовки выгрузки
            raise AppError(EXPORT_FAILED, _FAILED_MESSAGE) from exc
        if not document.rows:
            raise AppError(REPORT_EMPTY, _EMPTY_MESSAGE)

        if path is None or not str(path).strip():
            raise AppError(EXPORT_FAILED, "Не указан путь для сохранения отчёта.")
        target = Path(path).expanduser()
        if target.exists() and target.is_dir():
            raise AppError(EXPORT_FAILED, "Укажите файл, а не папку.")
        if not document.columns:
            raise AppError(EXPORT_FAILED, "В отчёте не заданы колонки.")

        parent = target.parent if str(target.parent) else Path(".")
        if not parent.exists():
            raise AppError(
                EXPORT_FAILED,
                "Папка для сохранения отчёта не найдена.",
            )

        tmp_path: Path | None = None
        try:
            handle, tmp_name = tempfile.mkstemp(
                prefix=f".{target.stem}-",
                suffix=".tmp",
                dir=str(parent),
            )
            os.close(handle)
            tmp_path = Path(tmp_name)
            with open(tmp_path, "w", encoding="utf-8-sig", newline="") as stream:
                writer = csv.writer(
                    stream,
                    delimiter=";",
                    lineterminator="\r\n",
                    quoting=csv.QUOTE_MINIMAL,
                )
                writer.writerow([document.title])
                writer.writerow(["Период", document.period or "—"])
                writer.writerow(
                    [
                        "Фильтры",
                        "; ".join(document.filters) if document.filters else "нет",
                    ]
                )
                writer.writerow([])
                writer.writerow(list(document.columns))
                kinds = column_kinds_for(document)
                for row in document.rows:
                    writer.writerow(
                        [
                            neutralize_csv_cell(
                                value,
                                kinds[index] if index < len(kinds) else COLUMN_TEXT,
                            )
                            for index, value in enumerate(row)
                        ]
                    )
                if document.totals:
                    writer.writerow([])
                    writer.writerow(["Итоги"])
                    for label, value in document.totals:
                        writer.writerow([label, value])
                stream.flush()
                os.fsync(stream.fileno())
            size = tmp_path.stat().st_size
            os.replace(tmp_path, target)
            tmp_path = None
        except AppError:
            _remove_temp(tmp_path)
            raise
        except Exception as exc:  # noqa: BLE001 - граница файловой операции
            _remove_temp(tmp_path)
            raise AppError(EXPORT_FAILED, _FAILED_MESSAGE, {"path": str(target)}) from exc

        return ExportResult(
            path=target,
            rows_written=len(document.rows),
            bytes_written=size,
        )


def _remove_temp(path: Path | None) -> None:
    if path is None:
        return
    try:
        path.unlink(missing_ok=True)
    except OSError:
        pass


def _as_document(
    result: Any,
    *,
    title: str | None,
    period: str | None,
    filters: Sequence[str] | None,
) -> ReportDocument:
    if isinstance(result, ReportDocument):
        return result

    rows = getattr(result, "rows", None)
    if rows is None:
        raise AppError(EXPORT_FAILED, "Некорректный результат отчёта.")
    rows_tuple = tuple(rows)
    filters_tuple = tuple(filters or ())
    if not rows_tuple:
        return ReportDocument(
            title=title or "Отчёт",
            period=period or "",
            filters=filters_tuple,
            columns=(),
            rows=(),
        )

    first = rows_tuple[0]
    if hasattr(first, "issue_type"):
        return _issue_document(rows_tuple, title, period, filters_tuple)
    if hasattr(first, "client_full_name") and hasattr(first, "status"):
        return _record_document(rows_tuple, title, period, filters_tuple)
    if hasattr(first, "master_id") and hasattr(first, "master_name"):
        return _grouped_document(
            rows_tuple,
            title or "Р-2. Сводка по мастерам",
            period,
            filters_tuple,
            "master_name",
        )
    if hasattr(first, "service_id") and hasattr(first, "service_name"):
        return _grouped_document(
            rows_tuple,
            title or "Р-2. Сводка по услугам",
            period,
            filters_tuple,
            "service_name",
        )

    return _mapping_document(rows_tuple, title, period, filters_tuple)


def _record_document(
    rows: tuple[Any, ...],
    title: str | None,
    period: str | None,
    filters: tuple[str, ...],
) -> ReportDocument:
    columns = (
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
    formatted: list[tuple[str, ...]] = []
    total_price = 0
    total_paid = 0
    total_remaining = 0
    total_planned = 0
    total_actual = 0
    for number, card in enumerate(rows, start=1):
        paid = int(card.net_paid_kopecks)
        remaining = _record_remaining(card)
        actual = _actual_minutes(card.actual_start, card.actual_end)
        total_price += int(card.price_kopecks)
        total_paid += paid
        total_remaining += remaining
        total_planned += int(card.duration_minutes)
        total_actual += actual or 0
        formatted.append(
            (
                str(number),
                format_datetime(card.planned_start),
                card.client_full_name,
                format_phone(card.client_phone),
                card.master_name,
                card.service_name,
                card.status,
                f"{card.duration_minutes} мин",
                "—" if actual is None else f"{actual} мин",
                format_money(card.price_kopecks),
                format_money(paid),
                format_money(remaining),
            )
        )
    totals = (
        ("Количество", str(len(rows))),
        ("Σ план, мин", str(total_planned)),
        ("Σ факт, мин", str(total_actual)),
        ("Σ стоимость", format_money(total_price)),
        ("Σ оплачено", format_money(total_paid)),
        ("Σ остаток", format_money(total_remaining)),
    )
    return ReportDocument(
        title=title or "Р-1. Записи за период",
        period=period or "",
        filters=filters,
        columns=columns,
        rows=tuple(formatted),
        totals=totals,
    )


def _grouped_document(
    rows: tuple[Any, ...],
    title: str,
    period: str | None,
    filters: tuple[str, ...],
    name_attr: str,
) -> ReportDocument:
    columns = (
        "Группа",
        "Количество",
        "Выручка",
        "Средний чек",
        "Себестоимость материалов",
        "Маржа",
    )
    formatted = tuple(
        (
            str(getattr(row, name_attr)),
            str(int(row.records_count)),
            format_money(int(row.revenue_kopecks)),
            format_money(int(row.average_check_kopecks)),
            format_money(int(row.materials_cost_kopecks)),
            format_money(int(row.margin_kopecks)),
        )
        for row in rows
    )
    totals = tuple(_totals_from_source(rows))
    return ReportDocument(
        title=title,
        period=period or "",
        filters=filters,
        columns=columns,
        rows=formatted,
        totals=totals,
    )


def _issue_document(
    rows: tuple[Any, ...],
    title: str | None,
    period: str | None,
    filters: tuple[str, ...],
) -> ReportDocument:
    # В IssueReportRow нет телефона/статуса/цены: экран строит полный
    # документ из v_record_card, а этот вариант нужен для прямого вызова.
    columns = (
        "Тип",
        "Клиент",
        "Мастер",
        "Плановая дата/время",
        "Долг",
        "Дней",
    )
    formatted = tuple(
        (
            str(row.issue_type),
            str(row.client_name),
            str(row.master_name),
            format_datetime(str(row.planned_start)),
            format_money(int(row.debt_kopecks)),
            str(int(row.days)),
        )
        for row in rows
    )
    counts: dict[str, int] = {}
    debt = 0
    for row in rows:
        issue_type = str(row.issue_type)
        counts[issue_type] = counts.get(issue_type, 0) + 1
        debt += int(row.debt_kopecks)
    totals = tuple(
        [("Количество: " + issue_type, str(count)) for issue_type, count in counts.items()]
        + [("Σ долг", format_money(debt))]
    )
    return ReportDocument(
        title=title or "Р-3. Проблемные записи",
        period=period or "",
        filters=filters,
        columns=columns,
        rows=formatted,
        totals=totals,
    )


def _mapping_document(
    rows: tuple[Any, ...],
    title: str | None,
    period: str | None,
    filters: tuple[str, ...],
) -> ReportDocument:
    if not all(isinstance(row, Mapping) for row in rows):
        raise AppError(EXPORT_FAILED, "Некорректный результат отчёта.")
    columns = tuple(str(key) for key in rows[0].keys())
    formatted = tuple(
        tuple(_mapping_value(row.get(key)) for key in rows[0].keys()) for row in rows
    )
    return ReportDocument(
        title=title or "Отчёт",
        period=period or "",
        filters=filters,
        columns=columns,
        rows=formatted,
    )


def _mapping_value(value: Any) -> str:
    if value is None:
        return ""
    return str(value)


def _totals_from_source(rows: tuple[Any, ...]) -> list[tuple[str, str]]:
    records = sum(int(row.records_count) for row in rows)
    revenue = sum(int(row.revenue_kopecks) for row in rows)
    materials = sum(int(row.materials_cost_kopecks) for row in rows)
    average = (revenue + records // 2) // records if records else 0
    return [
        ("Количество", str(records)),
        ("Σ выручка", format_money(revenue)),
        ("Средний чек", format_money(average)),
        ("Σ себестоимость", format_money(materials)),
        ("Σ маржа", format_money(revenue - materials)),
    ]


def _record_remaining(card: Any) -> int:
    if card.status not in _ACTIVE_REMAINING_STATUSES:
        return 0
    return max(int(card.price_kopecks) - int(card.net_paid_kopecks), 0)


def _actual_minutes(actual_start: str | None, actual_end: str | None) -> int | None:
    if not actual_start or not actual_end:
        return None
    delta = parse_iso(actual_end) - parse_iso(actual_start)
    return int(delta.total_seconds() // 60)
