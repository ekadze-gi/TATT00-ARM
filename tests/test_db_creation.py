"""SEC-03: атомарное пересоздание БД через ``create_database(force=True)``."""

from __future__ import annotations

import unittest
from contextlib import closing
from pathlib import Path
from unittest import mock

from arm_salon import config
from arm_salon.db import connection
from arm_salon.db.connection import (
    EXPECTED_INDEX,
    EXPECTED_TABLES,
    EXPECTED_VIEW,
    check_ready,
    create_database,
    object_names,
    open_db,
    table_names,
)
from arm_salon.domain.errors import ErrorCode

from tests.support import DatabaseTestCase

SIDECARS = ("-wal", "-shm", "-journal")


class Sec03AtomicRecreateTest(DatabaseTestCase):
    def _write_sidecars(self) -> None:
        for suffix in SIDECARS:
            self._sidecar_path(suffix).write_bytes(f"sidecar{suffix}".encode("utf-8"))

    def _sidecar_path(self, suffix: str) -> Path:
        return Path(str(self.db_path) + suffix)

    def _sidecar_snapshot(self) -> dict[str, bytes]:
        return {
            suffix: self._sidecar_path(suffix).read_bytes()
            for suffix in SIDECARS
            if self._sidecar_path(suffix).exists()
        }

    def _temp_artifacts(self) -> list[str]:
        prefix = self.db_path.name + ".new"
        return sorted(
            path.name
            for path in self.db_path.parent.iterdir()
            if path.name.startswith(prefix)
        )

    def _custom_schema(self, text: str) -> Path:
        path = Path(self._tmp.name) / "custom-schema.sql"
        path.write_text(text, encoding="utf-8")
        return path

    def _assert_original_intact(
        self, original: bytes, sidecars: dict[str, bytes]
    ) -> None:
        self.assertEqual(self.db_path.read_bytes(), original)
        self.assertEqual(self._sidecar_snapshot(), sidecars)
        self.assertEqual(self._temp_artifacts(), [])

    def test_missing_schema_is_reported_before_touching_database(self) -> None:
        self._write_sidecars()
        original = self.db_path.read_bytes()
        sidecars = self._sidecar_snapshot()
        missing_schema = Path(self._tmp.name) / "missing-schema.sql"

        with mock.patch.object(config, "SCHEMA_PATH", missing_schema):
            error = self.assert_app_error(
                ErrorCode.DB_UNAVAILABLE, create_database, self.db_path, force=True
            )

        self.assertIn("схем", error.message.casefold())
        self._assert_original_intact(original, sidecars)

    def test_broken_schema_keeps_original_and_removes_temp(self) -> None:
        self._write_sidecars()
        original = self.db_path.read_bytes()
        sidecars = self._sidecar_snapshot()
        broken_schema = self._custom_schema("CREATE TABLE broken (")

        with mock.patch.object(config, "SCHEMA_PATH", broken_schema):
            self.assert_app_error(
                ErrorCode.CONSTRAINT, create_database, self.db_path, force=True
            )

        self._assert_original_intact(original, sidecars)

    def test_wrong_user_version_is_rejected_before_replace(self) -> None:
        self._write_sidecars()
        original = self.db_path.read_bytes()
        sidecars = self._sidecar_snapshot()
        schema = config.SCHEMA_PATH.read_text(encoding="utf-8").replace(
            "PRAGMA user_version = 1;", "PRAGMA user_version = 7;"
        )
        custom = self._custom_schema(schema)

        with mock.patch.object(config, "SCHEMA_PATH", custom):
            error = self.assert_app_error(
                ErrorCode.CONSTRAINT, create_database, self.db_path, force=True
            )

        self.assertIn("user_version", error.message)
        self._assert_original_intact(original, sidecars)

    def test_missing_view_is_rejected_before_replace(self) -> None:
        self._write_sidecars()
        original = self.db_path.read_bytes()
        sidecars = self._sidecar_snapshot()
        schema = config.SCHEMA_PATH.read_text(encoding="utf-8")
        custom = self._custom_schema(schema + "\nDROP VIEW v_record_card;\n")

        with mock.patch.object(config, "SCHEMA_PATH", custom):
            error = self.assert_app_error(
                ErrorCode.CONSTRAINT, create_database, self.db_path, force=True
            )

        self.assertIn(EXPECTED_VIEW, error.message)
        self._assert_original_intact(original, sidecars)

    def test_missing_index_is_rejected_before_replace(self) -> None:
        self._write_sidecars()
        original = self.db_path.read_bytes()
        sidecars = self._sidecar_snapshot()
        schema = config.SCHEMA_PATH.read_text(encoding="utf-8")
        custom = self._custom_schema(
            schema + f"\nDROP INDEX {EXPECTED_INDEX};\n"
        )

        with mock.patch.object(config, "SCHEMA_PATH", custom):
            error = self.assert_app_error(
                ErrorCode.CONSTRAINT, create_database, self.db_path, force=True
            )

        self.assertIn(EXPECTED_INDEX, error.message)
        self._assert_original_intact(original, sidecars)

    def test_force_rebuild_replaces_database_and_removes_stale_sidecars(self) -> None:
        original = self.db_path.read_bytes()
        self._write_sidecars()

        result = create_database(self.db_path, force=True)

        self.assertEqual(result, self.db_path)
        self.assertNotEqual(self.db_path.read_bytes(), original)
        self.assertEqual(self._temp_artifacts(), [])
        self.assertEqual(self._sidecar_snapshot(), {})

        with closing(open_db(self.db_path)) as conn:
            self.assertEqual(
                conn.execute("PRAGMA user_version").fetchone()[0],
                config.DB_USER_VERSION,
            )
            self.assertEqual(set(table_names(conn)), set(EXPECTED_TABLES))
            self.assertEqual(len(table_names(conn)), 10)
            self.assertIn(EXPECTED_VIEW, object_names(conn, "view"))
            self.assertIn(EXPECTED_INDEX, object_names(conn, "index"))
            self.assertEqual(
                conn.execute("SELECT COUNT(*) FROM record").fetchone()[0], 0
            )

        info = check_ready(self.db_path)
        self.assertEqual(info["user_version"], config.DB_USER_VERSION)
        self.assertEqual(len(info["tables"]), 10)

    def test_refusal_without_force_keeps_database_and_data(self) -> None:
        original = self.db_path.read_bytes()
        records_before = self.count("record")

        error = self.assert_app_error(
            ErrorCode.VALIDATION, create_database, self.db_path
        )

        self.assertIn("--force", error.message)
        self.assertEqual(self.db_path.read_bytes(), original)
        self.assertEqual(self.count("record"), records_before)
        self.assertEqual(self._temp_artifacts(), [])

    def test_replace_failure_keeps_original_and_removes_temp(self) -> None:
        self._write_sidecars()
        original = self.db_path.read_bytes()
        sidecars = self._sidecar_snapshot()
        replace_calls: list[tuple[Path, Path]] = []

        def failing_replace(source, target) -> None:
            replace_calls.append((Path(source), Path(target)))
            raise OSError("target is busy")

        with mock.patch.object(
            connection.os, "replace", side_effect=failing_replace
        ):
            error = self.assert_app_error(
                ErrorCode.DB_UNAVAILABLE, create_database, self.db_path, force=True
            )

        self.assertIn("заменить", error.message.casefold())
        self.assertEqual(len(replace_calls), 1)
        temp_path, target_path = replace_calls[0]
        self.assertEqual(temp_path.name, self.db_path.name + ".new")
        self.assertEqual(target_path, self.db_path)
        self.assertFalse(temp_path.exists(), "временная БД должна быть удалена")
        self._assert_original_intact(original, sidecars)


if __name__ == "__main__":
    unittest.main()
