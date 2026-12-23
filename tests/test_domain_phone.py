"""Телефонные номера (unit): внутренний формат ``+7 (999) 123-45-67``."""

from __future__ import annotations

import unittest

from arm_salon.domain.errors import AppError, ErrorCode
from arm_salon.domain.phone import format_phone, is_valid_phone, normalize_phone


class PhoneUnitTest(unittest.TestCase):
    def test_normalization_accepts_common_forms(self) -> None:
        for value in (
            "+7 (999) 123-45-67",
            "8 999 123 45 67",
            "9991234567",
            "7-999-123-45-67",
        ):
            with self.subTest(value=value):
                self.assertEqual(normalize_phone(value), "9991234567")

    def test_format_is_canonical(self) -> None:
        self.assertEqual(format_phone("89991234567"), "+7 (999) 123-45-67")
        self.assertTrue(is_valid_phone("+7 (999) 123-45-67"))

    def test_wrong_digit_count_rejected(self) -> None:
        for value in ("123", "+7 (999) 123-45", "99912345678"):
            with self.subTest(value=value):
                with self.assertRaises(AppError) as ctx:
                    normalize_phone(value)
                self.assertEqual(ctx.exception.code, ErrorCode.VALIDATION)


if __name__ == "__main__":
    unittest.main()
