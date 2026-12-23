"""Регистронезависимый поиск по нескольким признакам."""

from __future__ import annotations

from typing import Iterable


def normalize_search(text: str) -> str:
    return text.strip().casefold().replace("ё", "е")


def search_tokens(text: str) -> list[str]:
    return [token for token in normalize_search(text).split() if token]


def phone_digits(text: str | None) -> str:
    return "".join(char for char in (text or "") if char.isdigit())


def matches_tokens(
    values: Iterable[str | None],
    tokens: list[str],
    *,
    phone: str | None = None,
) -> bool:
    if not tokens:
        return True
    haystack = normalize_search(" ".join(value or "" for value in values))
    digits = phone_digits(phone)
    for token in tokens:
        if token in haystack:
            continue
        token_digits = phone_digits(token)
        if len(token_digits) >= 3 and token_digits in digits:
            continue
        return False
    return True
