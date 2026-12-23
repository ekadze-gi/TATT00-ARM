"""AC-8 и AC-9: таблица переходов статусов и полуинтервалы (unit).

Таблица переходов взята из ``arm_salon.domain.policy`` как реализация AC-8;
здесь она зафиксирована целиком, чтобы падение сигнализировало о любом
изменении поведения.
"""

from __future__ import annotations

import unittest

from arm_salon.domain import policy
from arm_salon.domain.enums import RecordStatus
from arm_salon.domain.errors import AppError, ErrorCode

P = RecordStatus.PLANNED.value
C = RecordStatus.CONFIRMED.value
I = RecordStatus.IN_PROGRESS.value
D = RecordStatus.COMPLETED.value
X = RecordStatus.CANCELLED.value
N = RecordStatus.NO_SHOW.value

EXPECTED_TRANSITIONS: dict[str, set[str]] = {
    P: {C, X},
    C: {I, X, N},
    I: {D},
    D: set(),
    X: set(),
    N: set(),
}


class TransitionTableUnitTest(unittest.TestCase):
    def test_every_status_pair_follows_the_transition_table(self) -> None:
        for source in policy.ALL_STATUSES:
            for target in policy.ALL_STATUSES:
                with self.subTest(source=source, target=target):
                    if target in EXPECTED_TRANSITIONS[source]:
                        policy.assert_transition(source, target)
                    else:
                        with self.assertRaises(AppError) as ctx:
                            policy.assert_transition(source, target)
                        self.assertEqual(
                            ctx.exception.code, ErrorCode.INVALID_TRANSITION
                        )

    def test_terminal_statuses_have_no_outgoing_transitions(self) -> None:
        self.assertEqual(policy.TERMINAL_STATUSES, frozenset({D, X, N}))
        for status in policy.TERMINAL_STATUSES:
            with self.subTest(status=status):
                self.assertTrue(policy.is_terminal(status))
                self.assertEqual(policy.ALLOWED_TRANSITIONS[status], frozenset())
        for status in policy.ACTIVE_STATUSES:
            with self.subTest(status=status):
                self.assertFalse(policy.is_terminal(status))

    def test_unknown_status_rejected(self) -> None:
        with self.assertRaises(AppError) as ctx:
            policy.normalize_status("Отпуск")
        self.assertEqual(ctx.exception.code, ErrorCode.VALIDATION)


class IntervalOverlapUnitTest(unittest.TestCase):
    def test_one_minute_overlap_is_detected(self) -> None:
        self.assertTrue(
            policy.intervals_overlap(
                "2026-12-08T10:00:00",
                "2026-12-08T11:00:00",
                "2026-12-08T10:59:00",
                "2026-12-08T11:30:00",
            )
        )

    def test_touching_boundaries_do_not_overlap(self) -> None:
        self.assertFalse(
            policy.intervals_overlap(
                "2026-12-08T10:00:00",
                "2026-12-08T11:00:00",
                "2026-12-08T11:00:00",
                "2026-12-08T12:00:00",
            )
        )
        self.assertFalse(
            policy.intervals_overlap(
                "2026-12-08T11:00:00",
                "2026-12-08T12:00:00",
                "2026-12-08T10:00:00",
                "2026-12-08T11:00:00",
            )
        )

    def test_containment_overlaps(self) -> None:
        self.assertTrue(
            policy.intervals_overlap(
                "2026-12-08T10:00:00",
                "2026-12-08T12:00:00",
                "2026-12-08T10:30:00",
                "2026-12-08T11:00:00",
            )
        )

    def test_empty_interval_rejected(self) -> None:
        with self.assertRaises(AppError) as ctx:
            policy.intervals_overlap(
                "2026-12-08T10:00:00",
                "2026-12-08T10:00:00",
                "2026-12-08T11:00:00",
                "2026-12-08T12:00:00",
            )
        self.assertEqual(ctx.exception.code, ErrorCode.VALIDATION)


if __name__ == "__main__":
    unittest.main()
