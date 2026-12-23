"""F7: единое правило остатка для VIEW, карточки, Р-1 и CSV."""

from __future__ import annotations

import csv
import io
import unittest
from pathlib import Path

from arm_salon.domain.commands import CreateRecordCommand
from arm_salon.domain.enums import RecordStatus
from arm_salon.domain.formatting import format_money
from arm_salon.services.export_service import ExportService

from tests.support import DatabaseTestCase

P = RecordStatus.PLANNED.value
C = RecordStatus.CONFIRMED.value
I = RecordStatus.IN_PROGRESS.value
D = RecordStatus.COMPLETED.value
X = RecordStatus.CANCELLED.value
N = RecordStatus.NO_SHOW.value

PRICE = 200_000


class RemainingRuleIntegrationTest(DatabaseTestCase):
    def _booking(self, suffix: str) -> int:
        client = self.create_client(last_name="Остаток", first_name=f"Клиент{suffix}")
        service = self.create_service(
            name=f"Остаток-{suffix}", price_kopecks=PRICE, duration_minutes=60
        )
        master = self.create_master(service_ids=(service.id,))
        card = self.records.create(
            CreateRecordCommand(
                client_id=client.id,
                master_id=master.id,
                service_id=service.id,
                planned_start="2026-12-20T10:00:00",
            )
        )
        return card.record_id

    def _prepare_cards(self) -> dict[int, str]:
        """Создаёт по записи на каждый статус и возвращает id → статус."""

        cards: dict[int, str] = {}

        planned = self._booking("planned")
        self.records.add_payment(planned, 50_000)
        cards[planned] = P

        confirmed = self._booking("confirmed")
        self.records.confirm(confirmed, P)
        cards[confirmed] = C

        in_progress = self._booking("in-progress")
        self.records.add_payment(in_progress, PRICE)
        self.records.confirm(in_progress, P)
        self.records.start(in_progress, C, actual_start="2026-12-20T10:05:00")
        cards[in_progress] = I

        completed = self._booking("completed")
        self.records.add_payment(completed, 50_000)
        self.records.confirm(completed, P)
        self.records.start(completed, C, actual_start="2026-12-20T10:05:00")
        self.records.complete(completed, I, "2026-12-20T11:05:00")
        cards[completed] = D

        cancelled = self._booking("cancelled")
        self.records.add_payment(cancelled, 50_000)
        self.records.cancel(cancelled, P, confirm_refund=True)
        cards[cancelled] = X

        no_show = self._booking("no-show")
        self.records.confirm(no_show, P)
        self.records.mark_no_show(no_show, C)
        cards[no_show] = N

        return cards

    @staticmethod
    def _expected_remaining(status: str, net_paid: int) -> int:
        if status in (X, N):
            return 0
        return max(PRICE - net_paid, 0)

    def test_view_and_card_follow_status_rule(self) -> None:
        cards = self._prepare_cards()
        with self.db() as conn:
            view_rows = conn.execute(
                "SELECT record_id, remaining_kopecks FROM v_record_card "
                "WHERE record_id IN (" + ", ".join("?" for _ in cards) + ")",
                tuple(cards),
            ).fetchall()
        view = {int(row[0]): int(row[1]) for row in view_rows}
        self.assertEqual(set(view), set(cards))

        for record_id, status in cards.items():
            with self.subTest(status=status):
                card = self.records.get_card(record_id)
                expected = self._expected_remaining(status, card.net_paid_kopecks)
                self.assertEqual(card.status, status)
                self.assertEqual(card.remaining_kopecks, expected)
                self.assertEqual(view[record_id], expected)
                if status in (X, N):
                    self.assertEqual(card.remaining_kopecks, 0)

    def test_r1_and_csv_show_the_same_remaining_as_card(self) -> None:
        cards = self._prepare_cards()
        card_values = {
            record_id: self.records.get_card(record_id) for record_id in cards
        }

        report = self.reports.record_report(
            date_from="2026-12-20T00:00:00",
            date_to="2026-12-21T00:00:00",
        )
        r1 = {card.record_id: card.remaining_kopecks for card in report.rows}
        self.assertEqual(set(r1), set(cards))

        target = Path(self._tmp.name) / "remaining.csv"
        ExportService().export_csv(
            report,
            target,
            title="Р-1. Записи за период",
            period="20.12.2026 — 20.12.2026",
        )
        rows = list(
            csv.reader(
                io.StringIO(target.read_text(encoding="utf-8-sig")),
                delimiter=";",
            )
        )
        self.assertEqual(rows[4][11], "Остаток")
        csv_remaining = {
            row[2]: row[11] for row in rows[5 : 5 + len(cards)]
        }
        self.assertEqual(len(csv_remaining), len(cards))

        for record_id, status in cards.items():
            with self.subTest(status=status):
                card = card_values[record_id]
                expected = self._expected_remaining(status, card.net_paid_kopecks)
                self.assertEqual(card.remaining_kopecks, expected)
                self.assertEqual(r1[record_id], card.remaining_kopecks)
                self.assertEqual(
                    csv_remaining[card.client_full_name],
                    format_money(card.remaining_kopecks),
                )


if __name__ == "__main__":
    unittest.main()
