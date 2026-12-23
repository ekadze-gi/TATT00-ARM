"""Даты и время.

Все даты в БД — TEXT в формате ISO ``YYYY-MM-DDTHH:MM:SS`` без смещения,
локальное время. Сравнение ISO-строк лексикографически совпадает со
сравнением моментов времени.
"""

from __future__ import annotations

from datetime import date, datetime, timedelta

from .errors import validation_error

ISO_FORMAT = "%Y-%m-%dT%H:%M:%S"
DISPLAY_FORMAT = "%d.%m.%Y %H:%M"


def to_iso(value: datetime | str) -> str:
    if isinstance(value, str):
        return parse_iso(value).strftime(ISO_FORMAT)
    if not isinstance(value, datetime):
        raise validation_error("Ожидается дата-время или ISO-строка.")
    if value.tzinfo is not None:
        raise validation_error("Дата-время должна быть локальной, без часового пояса.")
    return value.replace(microsecond=0).strftime(ISO_FORMAT)


def parse_iso(value: str) -> datetime:
    if not isinstance(value, str) or not value:
        raise validation_error("Ожидается непустая ISO-строка даты-времени.")
    try:
        parsed = datetime.strptime(value, ISO_FORMAT)
    except ValueError as exc:
        raise validation_error(
            f"Некорректная дата-время {value!r}; ожидается YYYY-MM-DDTHH:MM:SS."
        ) from exc
    return parsed


def is_iso(value: object) -> bool:
    if not isinstance(value, str):
        return False
    try:
        parse_iso(value)
    except Exception:
        return False
    return True


def format_datetime(value: datetime | str | None, *, empty: str = "—") -> str:
    if value is None or value == "":
        return empty
    if isinstance(value, str):
        value = parse_iso(value)
    return value.strftime(DISPLAY_FORMAT)


def format_date(value: datetime | str | date | None, *, empty: str = "—") -> str:
    if value is None or value == "":
        return empty
    if isinstance(value, date) and not isinstance(value, datetime):
        return value.strftime("%d.%m.%Y")
    parsed = parse_iso(value) if isinstance(value, str) else value
    return parsed.strftime("%d.%m.%Y")


def add_minutes(value: datetime | str, minutes: int) -> str:
    if not isinstance(minutes, int) or isinstance(minutes, bool):
        raise validation_error("Количество минут должно быть целым числом.")
    base = parse_iso(value) if isinstance(value, str) else value
    return to_iso(base + timedelta(minutes=minutes))


def add_days(value: datetime | str, days: int) -> str:
    if not isinstance(days, int) or isinstance(days, bool):
        raise validation_error("Количество дней должно быть целым числом.")
    base = parse_iso(value) if isinstance(value, str) else value
    return to_iso(base + timedelta(days=days))


def start_of_day(value: datetime | str) -> str:
    base = parse_iso(value) if isinstance(value, str) else value
    return to_iso(base.replace(hour=0, minute=0, second=0, microsecond=0))


def next_day_start(value: datetime | str) -> str:
    base = parse_iso(value) if isinstance(value, str) else value
    return to_iso(
        (base + timedelta(days=1)).replace(hour=0, minute=0, second=0, microsecond=0)
    )


def now_iso(clock: object | None = None) -> str:
    if clock is not None and hasattr(clock, "now_iso"):
        return str(clock.now_iso())
    return to_iso(datetime.now())


def day_difference_later_minus_earlier(later: datetime | str, earlier: datetime | str) -> int:
    later_dt = parse_iso(later) if isinstance(later, str) else later
    earlier_dt = parse_iso(earlier) if isinstance(earlier, str) else earlier
    return (later_dt.date() - earlier_dt.date()).days
