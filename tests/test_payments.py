"""AC-11: платежи, лимиты и возвраты."""

from __future__ import annotations

import unittest

from arm_salon.domain.enums import RecordStatus
from arm_salon.domain.errors import ErrorCode

from tests.support import DatabaseTestCase

D = RecordStatus.COMPLETED.value
X = RecordStatus.CANCELLED.value
N = RecordStatus.NO_SHOW.value


class Ac11PaymentsIntegrationTest(DatabaseTestCase):
    def test_payment_sequence_tracks_remaining(self) -> None:
        # Цена 2 000 ₽. 500 ₽ = 50 000 копеек, 1 500 ₽ = 150 000,
        # 0,01 ₽ = 1 копейка.
        booking = self.make_booking(
            planned_start="2026-12-20T10:00:00", price_kopecks=200_000
        )
        self.records.add_payment(booking.record_id, 50_000)
        card = self.records.get_card(booking.record_id)
        self.assertEqual(card.payments_kopecks, 50_000)
        self.assertEqual(card.refund_kopecks, 0)
        self.assertEqual(card.paid_kopecks, 50_000)
        self.assertEqual(card.net_paid_kopecks, 50_000)
        self.assertEqual(card.remaining_kopecks, 150_000)

        self.records.add_payment(booking.record_id, 150_000)
        card = self.records.get_card(booking.record_id)
        self.assertEqual(card.payments_kopecks, 200_000)
        self.assertEqual(card.paid_kopecks, 200_000)
        self.assertEqual(card.remaining_kopecks, 0)

        payments = self.records.payments(booking.record_id)
        self.assertEqual([row.amount_kopecks for row in payments], [50_000, 150_000])
        self.assertEqual(sum(row.amount_kopecks for row in payments), 200_000)

        error = self.assert_app_error(
            ErrorCode.PAYMENT_LIMIT,
            self.records.add_payment,
            booking.record_id,
            1,
        )
        self.assertEqual(error.details["record_id"], booking.record_id)
        self.assertEqual(error.details["remaining_kopecks"], 0)
        self.assertEqual(error.details["amount_kopecks"], 1)
        self.assertEqual(len(self.records.payments(booking.record_id)), 2)

    def test_refund_on_non_cancelled_record_is_forbidden(self) -> None:
        booking = self.make_booking(planned_start="2026-12-20T10:00:00")
        self.records.add_payment(booking.record_id, 50_000)
        payments_before = len(self.records.payments(booking.record_id))
        error = self.assert_app_error(
            ErrorCode.PAYMENT_FORBIDDEN,
            self.records.refund,
            booking.record_id,
            1,
        )
        self.assertEqual(error.details["status"], "Запланирована")
        self.assertEqual(len(self.records.payments(booking.record_id)), payments_before)
        self.assertEqual(self.records.get_card(booking.record_id).status, "Запланирована")

    def test_refund_on_cancelled_record_without_paid_balance_is_forbidden(self) -> None:
        # seed record 27: «Отменена», платёж 500 000 полностью возвращён.
        self.assertEqual(self.records.get_card(27).net_paid_kopecks, 0)
        payments_before = len(self.records.payments(27))
        error = self.assert_app_error(
            ErrorCode.PAYMENT_LIMIT, self.records.refund, 27, 1
        )
        self.assertEqual(error.details["record_id"], 27)
        self.assertEqual(error.details["paid_kopecks"], 0)
        self.assertEqual(error.details["amount_kopecks"], 1)
        self.assertEqual(len(self.records.payments(27)), payments_before)

    def test_refund_cannot_exceed_net_paid(self) -> None:
        # Фикстура БД: на отменённую запись 27 добавлена не возвращённая оплата.
        # Через сервис такое состояние недостижимо (платёж после отмены запрещён),
        # но оно проверяет именно правило «возврат не больше оплаченного».
        with self.db() as conn:
            conn.execute(
                "INSERT INTO payment "
                "(record_id, kind, amount_kopecks, paid_at, comment, created_at) "
                "VALUES (27, 'payment', 1000, '2026-06-01T10:00:00', 'fixture', "
                "'2026-06-01T10:00:00')"
            )
        self.assertEqual(self.records.get_card(27).net_paid_kopecks, 1_000)

        error = self.assert_app_error(
            ErrorCode.PAYMENT_LIMIT, self.records.refund, 27, 1_001
        )
        self.assertEqual(error.details["paid_kopecks"], 1_000)
        self.assertEqual(error.details["amount_kopecks"], 1_001)

        payment = self.records.refund(27, 1_000)
        self.assertEqual(payment.kind, "refund")
        self.assertEqual(payment.amount_kopecks, 1_000)
        self.assertEqual(self.records.get_card(27).net_paid_kopecks, 0)

    def test_payment_after_cancellation_is_forbidden(self) -> None:
        payments_before = len(self.records.payments(27))
        error = self.assert_app_error(
            ErrorCode.PAYMENT_FORBIDDEN, self.records.add_payment, 27, 1
        )
        self.assertEqual(error.details["status"], X)
        self.assertEqual(len(self.records.payments(27)), payments_before)
        self.assertEqual(self.records.get_card(27).status, X)

    def test_payment_after_no_show_is_forbidden(self) -> None:
        payments_before = len(self.records.payments(35))
        error = self.assert_app_error(
            ErrorCode.PAYMENT_FORBIDDEN, self.records.add_payment, 35, 1
        )
        self.assertEqual(error.details["status"], N)
        self.assertEqual(len(self.records.payments(35)), payments_before)
        self.assertEqual(self.records.get_card(35).status, N)

    def test_payment_after_completion_with_debt_is_allowed(self) -> None:
        # seed record 5: «Завершена», цена 1 200 000, оплачено 300 000.
        card_before = self.records.get_card(5)
        self.assertEqual(card_before.status, D)
        self.assertEqual(card_before.debt_kopecks, 900_000)
        payments_before = len(self.records.payments(5))

        self.records.add_payment(5, 900_000)
        card = self.records.get_card(5)
        self.assertEqual(card.paid_kopecks, 1_200_000)
        self.assertEqual(card.debt_kopecks, 0)
        self.assertEqual(card.remaining_kopecks, 0)

        error = self.assert_app_error(
            ErrorCode.PAYMENT_LIMIT, self.records.add_payment, 5, 1
        )
        self.assertEqual(error.details["remaining_kopecks"], 0)
        self.assertEqual(len(self.records.payments(5)), payments_before + 1)


if __name__ == "__main__":
    unittest.main()
