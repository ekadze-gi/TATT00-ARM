"""AC-8: переходы статусов, терминальность и история изменений."""

from __future__ import annotations

import unittest

from arm_salon.domain.enums import RecordStatus
from arm_salon.domain.errors import ErrorCode

from tests.support import DatabaseTestCase

P = RecordStatus.PLANNED.value
C = RecordStatus.CONFIRMED.value
I = RecordStatus.IN_PROGRESS.value
D = RecordStatus.COMPLETED.value
X = RecordStatus.CANCELLED.value
N = RecordStatus.NO_SHOW.value


class Ac8TransitionsIntegrationTest(DatabaseTestCase):
    def test_allowed_chain_writes_exactly_one_history_row_per_transition(self) -> None:
        record_id = 43  # seed: «Запланирована», истории нет
        self.assertEqual(self.records.history(record_id), [])

        self.records.confirm(record_id, P, changed_at="2027-01-10T10:00:00")
        history = self.records.history(record_id)
        self.assertEqual(len(history), 1)
        self.assertEqual((history[0].from_status, history[0].to_status), (P, C))
        self.assertEqual(history[0].changed_at, "2027-01-10T10:00:00")
        self.assertEqual(self.records.get_card(record_id).status, C)

        self.records.start(
            record_id, C, actual_start="2027-01-15T12:01:00"
        )
        history = self.records.history(record_id)
        self.assertEqual(len(history), 2)
        self.assertEqual((history[1].from_status, history[1].to_status), (C, I))
        card = self.records.get_card(record_id)
        self.assertEqual(card.status, I)
        self.assertEqual(card.actual_start, "2027-01-15T12:01:00")

        self.records.complete(record_id, I, actual_end="2027-01-15T13:01:00")
        history = self.records.history(record_id)
        self.assertEqual(len(history), 3)
        self.assertEqual((history[2].from_status, history[2].to_status), (I, D))
        card = self.records.get_card(record_id)
        self.assertEqual(card.status, D)
        self.assertEqual(card.actual_end, "2027-01-15T13:01:00")

        self.assertEqual(
            [(row.from_status, row.to_status) for row in history],
            [(P, C), (C, I), (I, D)],
        )

    def test_planned_to_in_progress_is_forbidden(self) -> None:
        error = self.assert_app_error(
            ErrorCode.INVALID_TRANSITION, self.records.start, 43, P
        )
        self.assertEqual(error.details["from_status"], P)
        self.assertEqual(error.details["to_status"], I)
        self.assertEqual(self.records.get_card(43).status, P)
        self.assertEqual(self.records.history(43), [])

    def test_confirmed_to_completed_is_forbidden(self) -> None:
        self.records.confirm(43, P)
        error = self.assert_app_error(
            ErrorCode.INVALID_TRANSITION,
            self.records.complete,
            43,
            C,
            "2027-01-15T13:00:00",
        )
        self.assertEqual(error.details["from_status"], C)
        self.assertEqual(error.details["to_status"], D)
        card = self.records.get_card(43)
        self.assertEqual(card.status, C)
        self.assertIsNone(card.actual_end)
        self.assertEqual(len(self.records.history(43)), 1)

    def test_terminal_statuses_are_immutable(self) -> None:
        terminal = ((1, D), (27, X), (35, N))
        for record_id, status in terminal:
            history_before = len(self.records.history(record_id))
            payments_before = len(self.records.payments(record_id))
            operations = (
                ("confirm", lambda: self.records.confirm(record_id, status)),
                ("start", lambda: self.records.start(record_id, status)),
                (
                    "cancel",
                    lambda: self.records.cancel(
                        record_id, status, confirm_refund=True
                    ),
                ),
                (
                    "mark_no_show",
                    lambda: self.records.mark_no_show(record_id, status),
                ),
            )
            for name, operation in operations:
                with self.subTest(record_id=record_id, status=status, operation=name):
                    self.assert_app_error(
                        ErrorCode.INVALID_TRANSITION, operation
                    )
                    self.assertEqual(self.records.get_card(record_id).status, status)
                    self.assertEqual(
                        len(self.records.history(record_id)), history_before
                    )
                    self.assertEqual(
                        len(self.records.payments(record_id)), payments_before
                    )

    def test_stale_expected_status_is_rejected(self) -> None:
        error = self.assert_app_error(
            ErrorCode.STALE_STATE, self.records.confirm, 43, C
        )
        self.assertEqual(error.details["record_id"], 43)
        self.assertEqual(error.details["actual_status"], P)
        self.assertEqual(error.details["expected_status"], C)
        self.assertEqual(self.records.get_card(43).status, P)
        self.assertEqual(self.records.history(43), [])

    def test_no_show_is_forbidden_from_planned_and_allowed_from_confirmed(self) -> None:
        first = self.make_booking(planned_start="2026-12-20T10:00:00")
        error = self.assert_app_error(
            ErrorCode.INVALID_TRANSITION,
            self.records.mark_no_show,
            first.record_id,
            P,
        )
        self.assertEqual(error.details["from_status"], P)
        self.assertEqual(error.details["to_status"], N)
        self.assertEqual(self.records.get_card(first.record_id).status, P)
        self.assertEqual(self.records.history(first.record_id), [])

        second = self.make_booking(planned_start="2026-12-21T10:00:00")
        self.records.confirm(second.record_id, P)
        card = self.records.mark_no_show(second.record_id, C)
        self.assertEqual(card.status, N)
        self.assertEqual(
            [
                (row.from_status, row.to_status)
                for row in self.records.history(second.record_id)
            ],
            [(P, C), (C, N)],
        )


class Ac8CancellationIntegrationTest(DatabaseTestCase):
    def test_cancel_with_payment_requires_refund_confirmation(self) -> None:
        booking = self.make_booking(
            planned_start="2026-12-20T10:00:00", price_kopecks=200_000
        )
        self.records.add_payment(booking.record_id, 50_000)

        error = self.assert_app_error(
            ErrorCode.REFUND_REQUIRED,
            self.records.cancel,
            booking.record_id,
            P,
        )
        self.assertEqual(error.details["record_id"], booking.record_id)
        self.assertEqual(error.details["paid_kopecks"], 50_000)
        self.assertEqual(self.records.get_card(booking.record_id).status, P)
        self.assertEqual(len(self.records.payments(booking.record_id)), 1)
        self.assertEqual(self.records.history(booking.record_id), [])

    def test_cancel_with_confirmed_refund_records_refund_status_and_history(self) -> None:
        booking = self.make_booking(
            planned_start="2026-12-20T10:00:00", price_kopecks=200_000
        )
        self.records.add_payment(booking.record_id, 50_000)

        card = self.records.cancel(
            booking.record_id,
            P,
            confirm_refund=True,
            changed_at="2026-12-19T09:00:00",
        )
        self.assertEqual(card.status, X)
        self.assertEqual(card.payments_kopecks, 50_000)
        self.assertEqual(card.refund_kopecks, 50_000)
        self.assertEqual(card.paid_kopecks, 0)
        self.assertEqual(card.net_paid_kopecks, 0)
        self.assertEqual(card.remaining_kopecks, 0)

        payments = self.records.payments(booking.record_id)
        self.assertEqual([row.kind for row in payments], ["payment", "refund"])
        self.assertEqual(payments[1].amount_kopecks, 50_000)

        history = self.records.history(booking.record_id)
        self.assertEqual(len(history), 1)
        self.assertEqual((history[0].from_status, history[0].to_status), (P, X))
        self.assertEqual(history[0].changed_at, "2026-12-19T09:00:00")

    def test_cancel_without_payment_writes_no_refund_row(self) -> None:
        booking = self.make_booking(planned_start="2026-12-20T10:00:00")
        card = self.records.cancel(booking.record_id, P)
        self.assertEqual(card.status, X)
        self.assertEqual(card.refund_kopecks, 0)
        self.assertEqual(self.records.payments(booking.record_id), [])
        self.assertEqual(len(self.records.history(booking.record_id)), 1)


if __name__ == "__main__":
    unittest.main()
