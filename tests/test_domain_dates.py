"""AC-5: даты, время и границы (unit).

ISO 8601 без часового пояса, формат ``дд.мм.гггг чч:мм``, переход через
полночь, 29.02 и правило «окончание = начало + длительность».
"""

from __future__ import annotations

import unittest
from datetime import datetime, timezone

from arm_salon.domain import policy
from arm_salon.domain.dates import (
    add_days,
    add_minutes,
    format_date,
    format_datetime,
    is_iso,
    next_day_start,
    now_iso,
    parse_iso,
    start_of_day,
    to_iso,
)
from arm_salon.domain.clock import FixedClock
from arm_salon.domain.errors import AppError, ErrorCode


class DisplayFormatUnitTest(unittest.TestCase):
    def test_display_format_is_day_month_year_hour_minute(self) -> None:
        self.assertEqual(
            format_datetime("2026-12-08T10:00:00"), "08.12.2026 10:00"
        )
        self.assertEqual(format_date("2026-12-08T10:00:00"), "08.12.2026")
        self.assertEqual(format_datetime(None), "—")
        self.assertEqual(format_date(None), "—")


class IsoLocalTimeUnitTest(unittest.TestCase):
    def test_iso_round_trip_without_timezone(self) -> None:
        moment = datetime(2026, 12, 8, 10, 0, 0)
        self.assertEqual(to_iso(moment), "2026-12-08T10:00:00")
        self.assertEqual(parse_iso("2026-12-08T10:00:00"), moment)
        self.assertTrue(is_iso("2026-12-08T10:00:00"))
        self.assertFalse(is_iso("2026-12-08 10:00:00"))
        self.assertFalse(is_iso(""))

    def test_timezone_aware_values_rejected(self) -> None:
        aware = datetime(2026, 12, 8, 10, 0, 0, tzinfo=timezone.utc)
        with self.assertRaises(AppError) as ctx:
            to_iso(aware)
        self.assertEqual(ctx.exception.code, ErrorCode.VALIDATION)
        with self.assertRaises(AppError) as ctx:
            parse_iso("2026-12-08T10:00:00+03:00")
        self.assertEqual(ctx.exception.code, ErrorCode.VALIDATION)

    def test_invalid_iso_rejected(self) -> None:
        for value in ("2026-13-01T10:00:00", "2027-02-29T10:00:00", "2026-12-08T24:00:00"):
            with self.subTest(value=value):
                with self.assertRaises(AppError) as ctx:
                    parse_iso(value)
                self.assertEqual(ctx.exception.code, ErrorCode.VALIDATION)


class CalendarBoundaryUnitTest(unittest.TestCase):
    def test_add_minutes_crosses_midnight(self) -> None:
        self.assertEqual(
            add_minutes("2026-07-18T23:30:00", 60), "2026-07-19T00:30:00"
        )
        self.assertEqual(
            add_minutes("2026-12-31T23:59:00", 1), "2027-01-01T00:00:00"
        )

    def test_leap_day_is_supported(self) -> None:
        self.assertEqual(
            add_days("2028-02-28T12:00:00", 1), "2028-02-29T12:00:00"
        )
        self.assertEqual(
            add_days("2028-02-29T12:00:00", 1), "2028-03-01T12:00:00"
        )
        self.assertEqual(
            parse_iso("2028-02-29T00:00:00"), datetime(2028, 2, 29, 0, 0, 0)
        )

    def test_day_bounds(self) -> None:
        self.assertEqual(
            start_of_day("2026-12-08T23:59:59"), "2026-12-08T00:00:00"
        )
        self.assertEqual(
            next_day_start("2026-12-08T23:59:59"), "2026-12-09T00:00:00"
        )

    def test_now_iso_uses_injected_clock(self) -> None:
        self.assertEqual(now_iso(FixedClock("2026-12-08T10:00:00")), "2026-12-08T10:00:00")


class PlannedTimePolicyUnitTest(unittest.TestCase):
    def test_planned_end_equals_start_plus_duration(self) -> None:
        self.assertEqual(
            policy.planned_end_iso("2026-12-08T10:00:00", 90),
            "2026-12-08T11:30:00",
        )
        self.assertEqual(
            policy.planned_end_iso("2026-07-18T23:30:00", 60),
            "2026-07-19T00:30:00",
        )

    def test_planned_duration_must_be_positive_integer(self) -> None:
        for invalid in (0, -1, True, 1.5, "60"):
            with self.subTest(invalid=invalid):
                with self.assertRaises(AppError) as ctx:
                    policy.planned_end_iso("2026-12-08T10:00:00", invalid)  # type: ignore[arg-type]
                self.assertEqual(ctx.exception.code, ErrorCode.VALIDATION)

    def test_start_one_minute_in_past_is_detected(self) -> None:
        clock = FixedClock("2026-12-08T10:00:00")
        self.assertTrue(policy.planned_in_past("2026-12-08T09:59:00", clock.now()))
        self.assertFalse(policy.planned_in_past("2026-12-08T10:00:00", clock.now()))
        self.assertFalse(policy.planned_in_past("2026-12-08T10:01:00", clock.now()))


class FixedClockUnitTest(unittest.TestCase):
    def test_fixed_clock_is_deterministic(self) -> None:
        clock = FixedClock("2026-12-08T10:00:00")
        self.assertEqual(clock.now(), datetime(2026, 12, 8, 10, 0, 0))
        self.assertEqual(clock.now_iso(), "2026-12-08T10:00:00")
        self.assertEqual(clock.now_iso(), clock.now_iso())


if __name__ == "__main__":
    unittest.main()
