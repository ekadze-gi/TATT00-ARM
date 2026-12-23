"""Форматы отображения (A4): деньги, телефон, дата-время, количество."""

from __future__ import annotations

from decimal import Decimal

from .dates import format_date, format_datetime, parse_iso
from .errors import validation_error
from .phone import format_phone, normalize_phone

__all__ = [
    "format_money",
    "format_phone",
    "normalize_phone",
    "format_datetime",
    "format_date",
    "format_quantity",
]


def format_money(kopecks: int) -> str:
    """``1 234,56 ₽``; разделитель тысяч — обычный пробел."""

    if not isinstance(kopecks, int) or isinstance(kopecks, bool):
        raise validation_error("Копейки должны быть целым числом.")
    sign = "-" if kopecks < 0 else ""
    rubles, cents = divmod(abs(kopecks), 100)
    groups = f"{rubles:,}".replace(",", " ")
    return f"{sign}{groups},{cents:02d} ₽"


def format_quantity(thousandths: int) -> str:
    """Количество с точностью до тысячных, без лишних нулей: 1,5."""

    if not isinstance(thousandths, int) or isinstance(thousandths, bool):
        raise validation_error("Количество должно быть целым числом тысячных.")
    sign = "-" if thousandths < 0 else ""
    whole, frac = divmod(abs(thousandths), 1000)
    if frac == 0:
        return f"{sign}{whole}"
    frac_text = f"{frac:03d}".rstrip("0")
    return f"{sign}{whole},{frac_text}"


def format_datetime_short(value: str) -> str:
    """Сокращённый формат даты без времени (для таблиц)."""

    return format_date(parse_iso(value))
