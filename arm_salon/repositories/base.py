"""Базовый репозиторий: только параметризованный SQL и перевод ошибок БД."""

from __future__ import annotations

import sqlite3
from typing import Any, Iterable, Mapping, Sequence

from arm_salon.domain.errors import AppError, ErrorCode

_UNIQUE_MESSAGES = (
    ("UNIQUE constraint failed: client.phone", ErrorCode.DUPLICATE_PHONE,
     "Клиент с таким телефоном уже существует."),
    ("UNIQUE constraint failed: service.name", ErrorCode.DUPLICATE_SERVICE,
     "Услуга с таким названием уже существует."),
    ("UNIQUE constraint failed: material.name", ErrorCode.DUPLICATE_MATERIAL,
     "Материал с таким названием уже существует."),
    ("UNIQUE constraint failed: master_service.master_id, master_service.service_id",
     ErrorCode.DUPLICATE_MASTER_SERVICE,
     "У мастера уже есть эта услуга."),
    ("UNIQUE constraint failed: material_expense.record_id, material_expense.material_id",
     ErrorCode.CONSTRAINT,
     "Этот материал уже списан по записи."),
)


def translate_integrity_error(exc: sqlite3.IntegrityError) -> AppError:
    message = str(exc)
    for fragment, code, text in _UNIQUE_MESSAGES:
        if fragment in message:
            return AppError(code, text, {"db_error": message})
    if "FOREIGN KEY constraint failed" in message:
        return AppError(
            ErrorCode.FK_MISSING,
            "Связанная запись не найдена или на неё есть ссылки.",
            {"db_error": message},
        )
    if "CHECK constraint failed" in message:
        return AppError(
            ErrorCode.CONSTRAINT,
            "Операция нарушает ограничения базы данных.",
            {"db_error": message},
        )
    if "NOT NULL constraint failed" in message:
        return AppError(
            ErrorCode.CONSTRAINT,
            "Не заполнено обязательное поле.",
            {"db_error": message},
        )
    return AppError(
        ErrorCode.CONSTRAINT,
        "Операция нарушает ограничения базы данных.",
        {"db_error": message},
    )


class BaseRepository:
    def __init__(self, conn: sqlite3.Connection) -> None:
        self.conn = conn

    def execute(
        self,
        sql: str,
        params: Mapping[str, Any] | Sequence[Any] = (),
    ) -> sqlite3.Cursor:
        try:
            return self.conn.execute(sql, params)
        except sqlite3.IntegrityError as exc:
            raise translate_integrity_error(exc) from exc
        except sqlite3.OperationalError as exc:
            raise AppError(
                ErrorCode.DB_UNAVAILABLE,
                f"Ошибка выполнения запроса: {exc}",
                {"db_error": str(exc)},
            ) from exc

    def execute_many(
        self,
        sql: str,
        rows: Iterable[Sequence[Any]],
    ) -> sqlite3.Cursor:
        try:
            return self.conn.executemany(sql, rows)
        except sqlite3.IntegrityError as exc:
            raise translate_integrity_error(exc) from exc
        except sqlite3.OperationalError as exc:
            raise AppError(
                ErrorCode.DB_UNAVAILABLE,
                f"Ошибка выполнения запроса: {exc}",
                {"db_error": str(exc)},
            ) from exc

    def one(
        self,
        sql: str,
        params: Mapping[str, Any] | Sequence[Any] = (),
    ) -> sqlite3.Row | None:
        return self.execute(sql, params).fetchone()

    def all(
        self,
        sql: str,
        params: Mapping[str, Any] | Sequence[Any] = (),
    ) -> list[sqlite3.Row]:
        return list(self.execute(sql, params).fetchall())

    def scalar(
        self,
        sql: str,
        params: Mapping[str, Any] | Sequence[Any] = (),
    ) -> Any:
        row = self.one(sql, params)
        return row[0] if row is not None else None
