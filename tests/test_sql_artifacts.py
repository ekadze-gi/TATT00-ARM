"""AC-13: SQL-артефакты SQL-01…SQL-12, VIEW, индекс и EXPLAIN QUERY PLAN."""

from __future__ import annotations

import unittest

import scripts.run_sql as run_sql
from arm_salon.db.connection import object_names
from arm_salon.db.sql_loader import SQL_IDS, load_sql, sql_path

from tests.support import DatabaseTestCase


class Ac13SqlArtifactsIntegrationTest(DatabaseTestCase):
    def test_twelve_artifacts_exist_and_are_non_empty(self) -> None:
        self.assertEqual(len(SQL_IDS), 12)
        self.assertEqual(
            SQL_IDS, tuple(f"SQL-{number:02d}" for number in range(1, 13))
        )
        for sql_id in SQL_IDS:
            with self.subTest(sql_id=sql_id):
                self.assertTrue(sql_path(sql_id).exists())
                self.assertTrue(load_sql(sql_id).strip())

    def test_every_artifact_has_a_category_header(self) -> None:
        categories: list[str] = []
        for sql_id in SQL_IDS:
            with self.subTest(sql_id=sql_id):
                text = load_sql(sql_id)
                lines = [
                    line for line in text.splitlines()
                    if line.startswith("-- Категория:")
                ]
                self.assertEqual(len(lines), 1)
                category = lines[0].split(":", 1)[1].strip()
                self.assertTrue(category)
                categories.append(category)
                self.assertIn("-- Применение:", text)
        self.assertEqual(len(set(categories)), 12)

    def test_every_artifact_executes_on_seed_database(self) -> None:
        with self.db() as conn:
            for sql_id in SQL_IDS:
                with self.subTest(sql_id=sql_id):
                    params = run_sql.prepare_params(
                        sql_id, run_sql.build_params(conn, sql_id)
                    )
                    sql = run_sql.resolve_sql(sql_id, None, None)
                    if sql_id in run_sql.WRITE_IDS:
                        conn.execute("BEGIN IMMEDIATE")
                        try:
                            cursor = conn.execute(sql, params)
                            cursor.fetchall()
                            description = cursor.description
                        finally:
                            conn.execute("ROLLBACK")
                    else:
                        cursor = conn.execute(sql, params)
                        cursor.fetchall()
                        description = cursor.description
                    self.assertIsNotNone(description)
                    self.assertGreater(len(description or ()), 0)

    def test_at_least_one_view_is_used_by_a_query(self) -> None:
        with self.db() as conn:
            self.assertIn("v_record_card", object_names(conn, "view"))
        self.assertIn("v_record_card", load_sql("SQL-03"))
        self.assertTrue(
            any("v_record_card" in load_sql(sql_id) for sql_id in SQL_IDS)
        )

    def test_index_is_used_by_explain_query_plan(self) -> None:
        with self.db() as conn:
            self.assertIn(
                "idx_record_master_planned_start", object_names(conn, "index")
            )
            self.assertIn(
                "INDEXED BY idx_record_master_planned_start", load_sql("SQL-05")
            )
            params = run_sql.prepare_params(
                "SQL-05", run_sql.build_params(conn, "SQL-05")
            )
            sql = run_sql.resolve_sql("SQL-05", None, None)
            plan = conn.execute("EXPLAIN QUERY PLAN " + sql, params).fetchall()
        details = " ".join(str(row[3]) for row in plan)
        self.assertIn("idx_record_master_planned_start", details)


if __name__ == "__main__":
    unittest.main()
