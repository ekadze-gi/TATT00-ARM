"""Сервис отчётов Р-1…Р-3 без экрана и без экспорта (срез 1)."""

from __future__ import annotations

from contextlib import closing
from pathlib import Path

from arm_salon import config
from arm_salon.db.connection import open_db
from arm_salon.domain.clock import Clock, SystemClock
from arm_salon.domain.dates import to_iso
from arm_salon.domain.errors import AppError, ErrorCode
from arm_salon.domain.models import (
    IssueReportRow,
    MasterReportRow,
    RecordListResult,
    ReportResult,
    ServiceReportRow,
)
from arm_salon.repositories.report_repo import ReportRepository, sum_issue_rows
from arm_salon.services.record_service import RecordService

WIDE_FROM = "0001-01-01T00:00:00"
WIDE_TO = "9999-12-31T23:59:59"


def _period(date_from: str | None, date_to: str | None) -> tuple[str, str]:
    start = to_iso(date_from) if date_from is not None else WIDE_FROM
    end = to_iso(date_to) if date_to is not None else WIDE_TO
    if start > end:
        raise AppError(
            ErrorCode.REPORT_PERIOD_INVALID,
            "Дата начала не может быть позже даты окончания.",
        )
    return start, end


def _totals(rows: list[object]) -> dict[str, int]:
    records = sum(int(row.records_count) for row in rows)  # type: ignore[attr-defined]
    revenue = sum(int(row.revenue_kopecks) for row in rows)  # type: ignore[attr-defined]
    materials = sum(
        int(row.materials_cost_kopecks) for row in rows  # type: ignore[attr-defined]
    )
    margin = sum(int(row.margin_kopecks) for row in rows)  # type: ignore[attr-defined]
    average = (revenue + records // 2) // records if records else 0
    return {
        "records_count": records,
        "revenue_kopecks": revenue,
        "average_check_kopecks": average,
        "materials_cost_kopecks": materials,
        "margin_kopecks": margin,
    }


class ReportService:
    def __init__(
        self,
        db_path: str | Path | None = None,
        clock: Clock | None = None,
    ) -> None:
        self.db_path = Path(db_path) if db_path is not None else config.DB_PATH
        self.clock = clock or SystemClock()

    def record_report(self, **filters: object) -> RecordListResult:
        """Р-1: данные SQL-01 через RecordService (без UI)."""

        _period(
            filters.get("date_from"),  # type: ignore[arg-type]
            filters.get("date_to"),  # type: ignore[arg-type]
        )
        return RecordService(self.db_path, self.clock).list_records(**filters)  # type: ignore[arg-type]

    def by_master(
        self,
        *,
        date_from: str | None = None,
        date_to: str | None = None,
    ) -> ReportResult:
        start, end = _period(date_from, date_to)
        with closing(open_db(self.db_path)) as conn:
            raw = ReportRepository(conn).by_master(start, end)
        rows = tuple(MasterReportRow.from_row(row) for row in raw)
        return ReportResult(rows=rows, totals=_totals(list(rows)))

    def by_service(
        self,
        *,
        date_from: str | None = None,
        date_to: str | None = None,
    ) -> ReportResult:
        start, end = _period(date_from, date_to)
        with closing(open_db(self.db_path)) as conn:
            raw = ReportRepository(conn).by_service(start, end)
        rows = tuple(ServiceReportRow.from_row(row) for row in raw)
        return ReportResult(rows=rows, totals=_totals(list(rows)))

    def issues(self) -> ReportResult:
        with closing(open_db(self.db_path)) as conn:
            raw = ReportRepository(conn).issues()
        rows = tuple(IssueReportRow.from_row(row) for row in raw)
        return ReportResult(rows=rows, totals=sum_issue_rows(raw))
