"""Источник текущего времени (инъекция для тестов и seed)."""

from __future__ import annotations

from datetime import datetime
from typing import Protocol

from .dates import to_iso


class Clock(Protocol):
    def now(self) -> datetime: ...

    def now_iso(self) -> str: ...


class SystemClock:
    """Локальное системное время, точность — секунды."""

    def now(self) -> datetime:
        return datetime.now().replace(microsecond=0)

    def now_iso(self) -> str:
        return to_iso(self.now())


class FixedClock:
    """Фиксированное время для детерминированных проверок."""

    def __init__(self, value: datetime | str) -> None:
        if isinstance(value, str):
            from .dates import parse_iso

            value = parse_iso(value)
        self._value = value.replace(microsecond=0)

    def now(self) -> datetime:
        return self._value

    def now_iso(self) -> str:
        return to_iso(self._value)
