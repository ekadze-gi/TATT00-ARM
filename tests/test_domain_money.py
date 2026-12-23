"""AC-4: денежные расчёты (unit).

Проверяются формат ``1 234,56 ₽``, точная десятичная арифметика,
округление half-up, правила оплаты/остатка и стоимость материалов.
"""

from __future__ import annotations

import unittest
from decimal import Decimal

from arm_salon.domain.errors import AppError, ErrorCode
from arm_salon.domain.formatting import format_money, format_quantity
from arm_salon.domain.money import (
    format_kopecks_plain,
    kopecks_to_rubles,
    material_cost_kopecks,
    money_to_kopecks,
    require_non_negative_kopecks,
    require_positive_kopecks,
    sum_kopecks,
)
from arm_salon.domain.policy import net_paid_kopecks, remaining_to_pay


class MoneyFormattingUnitTest(unittest.TestCase):
    """Формат денег для показа и обратный разбор."""

    def test_format_money_uses_space_thousands_and_comma(self) -> None:
        self.assertEqual(format_money(123_456), "1 234,56 ₽")
        self.assertEqual(format_money(0), "0,00 ₽")
        self.assertEqual(format_money(100_000_000), "1 000 000,00 ₽")

    def test_money_round_trip_keeps_kopecks(self) -> None:
        for value in (0, 1, 99, 100, 123_456, 100_000_000):
            with self.subTest(value=value):
                self.assertEqual(money_to_kopecks(format_money(value)), value)
        self.assertEqual(money_to_kopecks("1 234,56 ₽"), 123_456)
        self.assertEqual(money_to_kopecks("1 234,56"), 123_456)

    def test_format_quantity_does_not_keep_trailing_zeros(self) -> None:
        self.assertEqual(format_quantity(1_500), "1,5")
        self.assertEqual(format_quantity(1_000), "1")
        self.assertEqual(format_quantity(1), "0,001")
        self.assertEqual(format_quantity(-1_500), "-1,5")

    def test_plain_and_ruble_helpers_agree_with_format(self) -> None:
        self.assertEqual(format_kopecks_plain(123_456), "1 234,56")
        self.assertEqual(kopecks_to_rubles(123_456), Decimal("1234.56"))


class MoneyArithmeticUnitTest(unittest.TestCase):
    """Точность и округление денег."""

    def test_decimal_tenths_add_exactly(self) -> None:
        self.assertEqual(
            money_to_kopecks("0.10") + money_to_kopecks("0.20"),
            money_to_kopecks("0.30"),
        )
        self.assertEqual(money_to_kopecks("0.30"), 30)

    def test_rounding_is_half_up(self) -> None:
        self.assertEqual(money_to_kopecks("10.005"), 1_001)
        self.assertEqual(money_to_kopecks("10.0049"), 1_000)
        self.assertEqual(money_to_kopecks("0.005"), 1)

    def test_material_cost_rounds_half_up_to_kopeck(self) -> None:
        # 3,500 * 850 копеек / 1000 = 2975 ровно
        self.assertEqual(material_cost_kopecks(3_500, 850), 2_975)
        # 0,500 * 1 = 0,5 копейки -> half-up 1
        self.assertEqual(material_cost_kopecks(500, 1), 1)
        self.assertEqual(material_cost_kopecks(499, 1), 0)
        self.assertEqual(material_cost_kopecks(1_500, 1), 2)

    def test_paid_and_remaining_follow_rules(self) -> None:
        self.assertEqual(net_paid_kopecks(500, 200), 300)
        self.assertEqual(net_paid_kopecks(500, 500), 0)
        self.assertEqual(remaining_to_pay(2_000, 500), 1_500)
        self.assertEqual(remaining_to_pay(500, 500), 0)
        self.assertEqual(remaining_to_pay(500, 700), 0)

    def test_sum_and_validators(self) -> None:
        self.assertEqual(sum_kopecks(1, 2, 3), 6)
        self.assertEqual(require_positive_kopecks(1), 1)
        self.assertEqual(require_non_negative_kopecks(0), 0)
        for invalid in (0, -1):
            with self.subTest(invalid=invalid):
                with self.assertRaises(AppError) as ctx:
                    require_positive_kopecks(invalid)
                self.assertEqual(ctx.exception.code, ErrorCode.VALIDATION)

    def test_non_finite_and_non_numeric_money_rejected(self) -> None:
        for value in (True, "NaN", "Infinity", "", "abc"):
            with self.subTest(value=value):
                with self.assertRaises(AppError) as ctx:
                    money_to_kopecks(value)
                self.assertEqual(ctx.exception.code, ErrorCode.VALIDATION)


if __name__ == "__main__":
    unittest.main()
