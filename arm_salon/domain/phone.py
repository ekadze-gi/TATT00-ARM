"""Нормализация и формат телефонных номеров.

Внутренний формат: ``+7 (999) 123-45-67``. Принимаются 10 цифр, 11 цифр
с ведущей 7/8, а также произвольная пунктуация.
"""

from __future__ import annotations

import re

from .errors import validation_error

_DIGITS_RE = re.compile(r"\D+")


def normalize_phone(value: str) -> str:
    if not isinstance(value, str):
        raise validation_error("Телефон должен быть строкой.")
    digits = _DIGITS_RE.sub("", value)
    if len(digits) == 11 and digits[0] in {"7", "8"}:
        national = digits[1:]
    elif len(digits) == 10:
        national = digits
    else:
        raise validation_error(
            "Телефон должен содержать 10 цифр (или 11 с кодом 7/8)."
        )
    if len(national) != 10:
        raise validation_error("Телефон должен содержать 10 цифр после кода страны.")
    return national


def format_phone(value: str) -> str:
    national = normalize_phone(value)
    return (
        f"+7 ({national[0:3]}) {national[3:6]}-{national[6:8]}-{national[8:10]}"
    )


def is_valid_phone(value: str) -> bool:
    try:
        normalize_phone(value)
    except Exception:
        return False
    return True
