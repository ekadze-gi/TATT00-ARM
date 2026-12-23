"""AC-2 и AC-4 (данные): состав и денежная целостность демо-данных."""

from __future__ import annotations

import unittest

from arm_salon.domain.enums import RecordStatus

from tests.support import FIXED_NOW, DatabaseTestCase

P = RecordStatus.PLANNED.value
C = RecordStatus.CONFIRMED.value
I = RecordStatus.IN_PROGRESS.value
D = RecordStatus.COMPLETED.value
X = RecordStatus.CANCELLED.value
N = RecordStatus.NO_SHOW.value


class Ac2SeedCompositionIntegrationTest(DatabaseTestCase):
    """AC-2: объём, статусы, долги, возвраты, время и контрольная строка."""

    def test_at_least_50_records_with_distinct_ids(self) -> None:
        cards = self.records.list_records()
        self.assertGreaterEqual(cards.total_count, 50)
        self.assertEqual(len(cards.rows), cards.total_count)
        self.assertEqual(len({card.record_id for card in cards.rows}), cards.total_count)
        self.assertEqual(self.seed_summary["records"], cards.total_count)

    def test_all_six_statuses_present_with_required_minimums(self) -> None:
        with self.db() as conn:
            statuses = {
                str(row[0]) for row in conn.execute("SELECT DISTINCT status FROM record")
            }
        self.assertEqual(
            statuses, {P, C, I, D, X, N}
        )
        self.assertGreaterEqual(self.records.list_records(status=D).total_count, 20)
        self.assertGreaterEqual(self.records.list_records(status=X).total_count, 5)
        self.assertGreaterEqual(self.records.list_records(status=N).total_count, 3)

    def test_completed_with_debt_and_cancelled_with_refund(self) -> None:
        with self.db() as conn:
            completed_debt = conn.execute(
                "SELECT COUNT(*) FROM v_record_card "
                "WHERE status = ? AND debt_kopecks > 0",
                (D,),
            ).fetchone()[0]
            cancelled_refunds = conn.execute(
                "SELECT COUNT(DISTINCT record_id) FROM payment "
                "WHERE kind = 'refund' AND record_id IN "
                "(SELECT id FROM record WHERE status = ?)",
                (X,),
            ).fetchone()[0]
        self.assertGreaterEqual(completed_debt, 5)
        self.assertGreaterEqual(cancelled_refunds, 3)

    def test_at_least_three_overdue_records_relative_to_clock(self) -> None:
        with self.db() as conn:
            overdue = conn.execute(
                "SELECT COUNT(*) FROM record "
                "WHERE status IN (?, ?) AND planned_start < ?",
                (P, C, FIXED_NOW),
            ).fetchone()[0]
        self.assertGreaterEqual(overdue, 3)

    def test_late_and_cross_midnight_records_exist(self) -> None:
        with self.db() as conn:
            at_2359 = conn.execute(
                "SELECT COUNT(*) FROM record WHERE substr(planned_start, 12, 5) = '23:59'"
            ).fetchone()[0]
            crossing = conn.execute(
                "SELECT COUNT(*) FROM record "
                "WHERE date(planned_end) > date(planned_start)"
            ).fetchone()[0]
        self.assertGreaterEqual(at_2359, 1)
        self.assertGreaterEqual(crossing, 1)

    def test_money_values_use_kopeck_precision(self) -> None:
        with self.db() as conn:
            service_row = conn.execute(
                "SELECT price_kopecks, duration_minutes FROM service WHERE id = 6"
            ).fetchone()
            record_with_kopecks = conn.execute(
                "SELECT COUNT(*) FROM record WHERE price_kopecks = 123456"
            ).fetchone()[0]
            integer_types = {
                str(row[0])
                for row in conn.execute(
                    "SELECT DISTINCT typeof(amount_kopecks) FROM payment"
                )
            }
        self.assertEqual(service_row[0], 123_456)
        self.assertEqual(service_row[1], 30)
        self.assertGreaterEqual(record_with_kopecks, 1)
        self.assertEqual(integer_types, {"integer"})

    def test_empty_relations_exist(self) -> None:
        clients_without_records = self.catalog.clients_without_records()
        self.assertGreaterEqual(len(clients_without_records), 1)
        with self.db() as conn:
            completed_without_materials = conn.execute(
                "SELECT COUNT(*) FROM record AS r "
                "WHERE r.status = ? AND NOT EXISTS "
                "(SELECT 1 FROM material_expense AS me WHERE me.record_id = r.id)",
                (D,),
            ).fetchone()[0]
            records_without_payments = conn.execute(
                "SELECT COUNT(*) FROM record AS r WHERE NOT EXISTS "
                "(SELECT 1 FROM payment AS p WHERE p.record_id = r.id)"
            ).fetchone()[0]
        self.assertGreaterEqual(completed_without_materials, 1)
        self.assertGreaterEqual(records_without_payments, 1)

    def test_control_row_exists(self) -> None:
        with self.db() as conn:
            rows = conn.execute(
                "SELECT record_id FROM v_record_card "
                "WHERE client_name = ? AND service_name = ? AND master_short_name = ?",
                ("Пётр Щукин", "Тату-реализм", "Ёлкин"),
            ).fetchall()
        self.assertTrue(rows, "контрольная строка «Пётр Щукин — Тату-реализм — Ёлкин»")
        card = self.records.get_card(1)
        self.assertEqual(card.client_name, "Пётр Щукин")
        self.assertEqual(card.service_name, "Тату-реализм")
        self.assertEqual(card.master_short_name, "Ёлкин")


class Ac4MoneyDataIntegrationTest(DatabaseTestCase):
    """AC-4: денежные формулы карточки и стоимость материалов на данных seed."""

    def test_record_card_money_formulas_hold(self) -> None:
        sql = """
            SELECT COUNT(*) FROM v_record_card
            WHERE paid_kopecks <> payments_kopecks - refund_kopecks
               OR net_paid_kopecks <> paid_kopecks
               OR remaining_kopecks <> CASE
                    WHEN status IN (?, ?) THEN 0
                    ELSE MAX(price_kopecks - paid_kopecks, 0)
                  END
               OR debt_kopecks <> CASE
                    WHEN status = ? THEN MAX(price_kopecks - paid_kopecks, 0)
                    ELSE 0
                  END
               OR overpaid_kopecks <> CASE
                    WHEN status = ? THEN MAX(paid_kopecks - price_kopecks, 0)
                    ELSE 0
                  END
        """
        with self.db() as conn:
            violations = conn.execute(sql, (X, N, D, D)).fetchone()[0]
        self.assertEqual(violations, 0)

    def test_material_expense_totals_equal_quantity_times_cost(self) -> None:
        with self.db() as conn:
            rows = conn.execute(
                "SELECT quantity_thousandths, unit_cost_kopecks, total_cost_kopecks "
                "FROM material_expense"
            ).fetchall()
        self.assertTrue(rows)
        for quantity, unit_cost, total in rows:
            with self.subTest(quantity=quantity, unit_cost=unit_cost):
                self.assertEqual(total, (quantity * unit_cost + 500) // 1000)


if __name__ == "__main__":
    unittest.main()
