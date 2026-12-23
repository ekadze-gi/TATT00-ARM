"""Соединение с SQLite, транзакции и проверка готовности БД.

Каждое соединение включает ``PRAGMA foreign_keys = ON``. Приложение не
создаёт БД автоматически: создание выполняет только явная команда
``scripts/init_db.py`` (``create_database``).
"""

from __future__ import annotations

import os
import sqlite3
from contextlib import contextmanager
from pathlib import Path
from typing import Any, Iterator

from arm_salon import config
from arm_salon.domain.errors import AppError, ErrorCode

EXPECTED_TABLES = frozenset(
    {
        "client",
        "master",
        "service",
        "sketch",
        "record",
        "payment",
        "material",
        "material_expense",
        "master_service",
        "record_history",
    }
)
EXPECTED_VIEW = "v_record_card"
EXPECTED_INDEX = "idx_record_master_planned_start"


def _db_unavailable(message: str, **details: Any) -> AppError:
    return AppError(ErrorCode.DB_UNAVAILABLE, message, details or None)


def _set_pragmas(conn: sqlite3.Connection) -> None:
    conn.execute("PRAGMA foreign_keys = ON")
    conn.execute("PRAGMA busy_timeout = 5000")


def _row_factory(conn: sqlite3.Connection) -> None:
    conn.row_factory = sqlite3.Row


def connect(db_path: str | Path, *, require_exists: bool = True) -> sqlite3.Connection:
    """Открывает существующую БД с включёнными FK."""

    path = Path(db_path)
    if require_exists and not path.exists():
        raise _db_unavailable(
            f"Файл базы данных не найден: {path}. Выполните init_db.py.",
            path=str(path),
        )
    try:
        conn = sqlite3.connect(str(path), isolation_level=None, timeout=10.0)
    except sqlite3.Error as exc:
        raise _db_unavailable(f"Не удалось открыть базу данных: {path}.", path=str(path)) from exc
    _row_factory(conn)
    try:
        _set_pragmas(conn)
        if conn.execute("PRAGMA foreign_keys").fetchone()[0] != 1:
            raise _db_unavailable("Не удалось включить PRAGMA foreign_keys.")
    except sqlite3.Error as exc:
        conn.close()
        raise _db_unavailable(f"Ошибка настройки соединения: {exc}", path=str(path)) from exc
    except AppError:
        conn.close()
        raise
    return conn


def open_db(db_path: str | Path, *, require_version: bool = True) -> sqlite3.Connection:
    """Открывает БД для работы сервисов и проверяет версию схемы."""

    conn = connect(db_path)
    if not require_version:
        return conn
    try:
        version = conn.execute("PRAGMA user_version").fetchone()[0]
        if version != config.DB_USER_VERSION:
            raise _db_unavailable(
                f"Ожидается схема версии {config.DB_USER_VERSION}, найдена {version}.",
                user_version=version,
            )
    except sqlite3.Error as exc:
        conn.close()
        raise _db_unavailable(f"Не удалось прочитать версию схемы: {exc}") from exc
    except AppError:
        conn.close()
        raise
    return conn


@contextmanager
def transaction(conn: sqlite3.Connection) -> Iterator[sqlite3.Connection]:
    """Транзакция записи ``BEGIN IMMEDIATE`` с откатом при исключении."""

    if conn.in_transaction:
        raise AppError(
            ErrorCode.CONSTRAINT,
            "Вложенная транзакция не поддерживается.",
        )
    conn.execute("BEGIN IMMEDIATE")
    try:
        yield conn
    except BaseException:
        try:
            conn.execute("ROLLBACK")
        except sqlite3.Error:
            pass
        raise
    else:
        conn.execute("COMMIT")


def table_names(conn: sqlite3.Connection) -> list[str]:
    rows = conn.execute(
        "SELECT name FROM sqlite_master "
        "WHERE type = 'table' AND name NOT LIKE 'sqlite_%' ORDER BY name"
    ).fetchall()
    return [str(row[0]) for row in rows]


def object_names(conn: sqlite3.Connection, object_type: str) -> list[str]:
    rows = conn.execute(
        "SELECT name FROM sqlite_master WHERE type = ? AND name NOT LIKE 'sqlite_%' ORDER BY name",
        (object_type,),
    ).fetchall()
    return [str(row[0]) for row in rows]


def _trial_write(conn: sqlite3.Connection) -> None:
    """Пробная запись в реальную таблицу с немедленным откатом.

    Строка в ``master`` не имеет UNIQUE-полей, поэтому проверка не зависит
    от пользовательских данных. После ROLLBACK изменений не остаётся.
    """

    conn.execute("BEGIN IMMEDIATE")
    try:
        conn.execute(
            "INSERT INTO master (last_name, first_name, created_at) "
            "VALUES ('__check__', '__check__', '1970-01-01T00:00:00')"
        )
        conn.execute("ROLLBACK")
    except BaseException:
        try:
            conn.execute("ROLLBACK")
        except sqlite3.Error:
            pass
        raise


def check_ready(db_path: str | Path) -> dict[str, Any]:
    """Проверяет файл, версию схемы, FK и пробную запись.

    Возвращает сводку для CLI. Не создаёт и не изменяет БД (пробная запись
    откатывается).
    """

    path = Path(db_path)
    if not path.exists() or not path.is_file():
        raise _db_unavailable(f"Файл базы данных не найден: {path}.", path=str(path))
    if path.stat().st_size == 0:
        raise _db_unavailable(f"Файл базы данных пуст: {path}.", path=str(path))

    conn = connect(path)
    try:
        version = int(conn.execute("PRAGMA user_version").fetchone()[0])
        if version != config.DB_USER_VERSION:
            raise _db_unavailable(
                f"Ожидается схема версии {config.DB_USER_VERSION}, найдена {version}.",
                user_version=version,
            )
        if int(conn.execute("PRAGMA foreign_keys").fetchone()[0]) != 1:
            raise _db_unavailable("PRAGMA foreign_keys не включён.")

        tables = table_names(conn)
        missing = EXPECTED_TABLES.difference(tables)
        if missing:
            raise _db_unavailable(
                "Схема не инициализирована: отсутствуют таблицы " + ", ".join(sorted(missing)),
                missing_tables=sorted(missing),
            )
        extra = set(tables).difference(EXPECTED_TABLES)
        if extra:
            raise _db_unavailable(
                "В БД есть лишние пользовательские таблицы: " + ", ".join(sorted(extra)),
                extra_tables=sorted(extra),
            )
        views = object_names(conn, "view")
        if EXPECTED_VIEW not in views:
            raise _db_unavailable(f"Не найдено представление {EXPECTED_VIEW}.")
        indexes = object_names(conn, "index")
        if EXPECTED_INDEX not in indexes:
            raise _db_unavailable(f"Не найден индекс {EXPECTED_INDEX}.")

        try:
            _trial_write(conn)
        except sqlite3.Error as exc:
            raise _db_unavailable(f"Пробная запись не выполнена: {exc}") from exc

        sqlite_version = conn.execute("SELECT sqlite_version()").fetchone()[0]
        return {
            "path": str(path),
            "user_version": version,
            "foreign_keys": 1,
            "tables": tables,
            "views": views,
            "indexes": indexes,
            "sqlite_version": sqlite_version,
        }
    finally:
        conn.close()


def _temporary_database_path(path: Path) -> Path:
    return path.with_name(path.name + ".new")


def _remove_database_files(path: Path) -> None:
    """Удаляет файл БД и его sidecar-файлы, если они есть."""

    for suffix in ("", "-wal", "-shm", "-journal"):
        candidate = Path(str(path) + suffix)
        try:
            candidate.unlink()
        except FileNotFoundError:
            pass


def _remove_sidecars(path: Path) -> None:
    """Удаляет только sidecar-файлы, не трогая основной файл."""

    for suffix in ("-wal", "-shm", "-journal"):
        candidate = Path(str(path) + suffix)
        try:
            candidate.unlink()
        except FileNotFoundError:
            pass


def _verify_created_database(conn: sqlite3.Connection, target_path: Path) -> None:
    """Проверяет схему во временной БД до её публикации."""

    version = int(conn.execute("PRAGMA user_version").fetchone()[0])
    if version != config.DB_USER_VERSION:
        raise AppError(
            ErrorCode.CONSTRAINT,
            f"Проверка схемы не пройдена: user_version={version}, "
            f"ожидается {config.DB_USER_VERSION}.",
            {"path": str(target_path), "user_version": version},
        )

    tables = set(table_names(conn))
    missing = EXPECTED_TABLES.difference(tables)
    extra = tables.difference(EXPECTED_TABLES)
    if missing:
        raise AppError(
            ErrorCode.CONSTRAINT,
            "Проверка схемы не пройдена: отсутствуют таблицы "
            + ", ".join(sorted(missing))
            + ".",
            {"path": str(target_path), "missing_tables": sorted(missing)},
        )
    if extra:
        raise AppError(
            ErrorCode.CONSTRAINT,
            "Проверка схемы не пройдена: лишние таблицы "
            + ", ".join(sorted(extra))
            + ".",
            {"path": str(target_path), "extra_tables": sorted(extra)},
        )
    if EXPECTED_VIEW not in object_names(conn, "view"):
        raise AppError(
            ErrorCode.CONSTRAINT,
            f"Проверка схемы не пройдена: не найдено представление {EXPECTED_VIEW}.",
            {"path": str(target_path)},
        )
    if EXPECTED_INDEX not in object_names(conn, "index"):
        raise AppError(
            ErrorCode.CONSTRAINT,
            f"Проверка схемы не пройдена: не найден индекс {EXPECTED_INDEX}.",
            {"path": str(target_path)},
        )


def create_database(db_path: str | Path, *, force: bool = False) -> Path:
    """Создаёт новую БД схемы v1. Только для явной команды init_db.

    При ``force=True`` существующая БД не удаляется и не изменяется, пока
    новая схема не собрана и не проверена во временном файле рядом. После
    успешной проверки временный файл публикуется через ``os.replace``.
    """

    path = Path(db_path)
    if not force and path.exists() and path.stat().st_size > 0:
        raise AppError(
            ErrorCode.VALIDATION,
            f"Файл базы данных уже существует: {path}. Используйте --force для пересоздания.",
            {"path": str(path)},
        )

    # Источник схемы проверяется до любых операций с целевой БД и sidecar-файлами.
    schema_path = config.SCHEMA_PATH
    if not schema_path.is_file():
        raise _db_unavailable(f"Не найден файл схемы: {schema_path}.")
    try:
        schema = schema_path.read_text(encoding="utf-8")
    except (OSError, UnicodeError) as exc:
        raise _db_unavailable(f"Не удалось прочитать файл схемы: {schema_path}.") from exc

    path.parent.mkdir(parents=True, exist_ok=True)
    temp_path = _temporary_database_path(path)
    conn: sqlite3.Connection | None = None
    try:
        try:
            _remove_database_files(temp_path)
        except OSError as exc:
            raise _db_unavailable(
                "Не удалось подготовить временный файл базы данных.",
                path=str(path),
            ) from exc

        try:
            conn = sqlite3.connect(str(temp_path), isolation_level=None, timeout=10.0)
        except sqlite3.Error as exc:
            raise _db_unavailable(
                f"Не удалось создать базу данных: {path}.",
                path=str(path),
            ) from exc
        _row_factory(conn)
        try:
            _set_pragmas(conn)
            conn.executescript(schema)
            _verify_created_database(conn, path)
        except sqlite3.Error as exc:
            raise AppError(
                ErrorCode.CONSTRAINT,
                f"Не удалось применить схему: {exc}",
                {"path": str(path)},
            ) from exc
        finally:
            try:
                conn.close()
            except sqlite3.Error:
                pass
            conn = None

        try:
            os.replace(str(temp_path), str(path))
        except OSError as exc:
            raise _db_unavailable(
                f"Не удалось заменить файл базы данных: {path}.",
                path=str(path),
            ) from exc

        try:
            _remove_sidecars(path)
        except OSError as exc:
            raise _db_unavailable(
                f"База данных создана, но не удалось удалить старые служебные файлы: {path}.",
                path=str(path),
            ) from exc
        return path
    finally:
        if conn is not None:
            try:
                conn.close()
            except sqlite3.Error:
                pass
        try:
            _remove_database_files(temp_path)
        except OSError:
            # Основная ошибка уже обрабатывается; не маскируем её ошибкой очистки.
            pass


def integrity_report(conn: sqlite3.Connection) -> tuple[str, list[Any]]:
    integrity = conn.execute("PRAGMA integrity_check").fetchone()[0]
    fk_rows = conn.execute("PRAGMA foreign_key_check").fetchall()
    return str(integrity), [tuple(row) for row in fk_rows]
