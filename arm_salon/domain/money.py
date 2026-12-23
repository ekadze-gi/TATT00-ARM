"""Денежные и количественные расчёты.

Деньги хранятся только в INTEGER копейках, количества — в INTEGER
тысячных. Никаких float: разбор строк идёт через Decimal, округление —
half-up, деление — целочисленное.
"""

from __future__ import annotations

from decimal import Decimal, InvalidOperation, ROUND_HALF_UP

from .errors import ErrorCode, AppError, validation_error

_KOPECKS_IN_RUBLE = Decimal(100)
_THOUSANDTHS_IN_UNIT = Decimal(1000)
_MONEY_QUANTUM = Decimal("0.01")
_QUANTITY_QUANTUM = Decimal("0.001")

_SPACE_CHARS = "\u0020\u00a0\u202f\t\r\n"
_MONEY_STRIP_CHARS = _SPACE_CHARS + "₽руб"


def _to_decimal(value: object, *, what: str) -> Decimal:
    if isinstance(value, bool):
        raise validation_error(f"Некорректное значение {what}: ожидается число.")
    if isinstance(value, int):
        return Decimal(value)
    if isinstance(value, Decimal):
        result = value
    elif isinstance(value, str):
        cleaned = value.strip()
        for char in _MONEY_STRIP_CHARS:
            cleaned = cleaned.replace(char, "")
        cleaned = cleaned.replace(",", ".")
        if not cleaned:
            raise validation_error(f"Пустое значение {what}.")
        try:
            result = Decimal(cleaned)
        except InvalidOperation as exc:
            raise validation_error(f"Некорректное значение {what}: {value!r}.") from exc
    else:
        raise validation_error(f"Некорректное значение {what}: ожидается строка или число.")
    if not result.is_finite():
        raise validation_error(f"Некорректное значение {what}: {value!r}.")
    return result


def money_to_kopecks(value: object) -> int:
    """Переводит рубли в копейки.

    ``int`` трактуется как уже копейки. Строка/Decimal — как рубли;
    лишние знаки после запятой округляются half-up.
    """

    if isinstance(value, int) and not isinstance(value, bool):
        return value
    rubles = _to_decimal(value, what="денежной суммы")
    kopecks = (rubles * _KOPECKS_IN_RUBLE).quantize(Decimal("1"), rounding=ROUND_HALF_UP)
    return int(kopecks)


def kopecks_to_rubles(kopecks: int) -> Decimal:
    if not isinstance(kopecks, int) or isinstance(kopecks, bool):
        raise validation_error("Копейки должны быть целым числом.")
    return (Decimal(kopecks) / _KOPECKS_IN_RUBLE).quantize(_MONEY_QUANTUM)


def parse_money(value: object) -> int:
    """Синоним ``money_to_kopecks`` для читаемости в командах."""

    return money_to_kopecks(value)


def quantity_to_thousandths(value: object) -> int:
    """Переводит количество в тысячные (0,001).

    ``int`` трактуется как уже тысячные.
    """

    if isinstance(value, int) and not isinstance(value, bool):
        return value
    quantity = _to_decimal(value, what="количества")
    thousandths = (quantity * _THOUSANDTHS_IN_UNIT).quantize(
        Decimal("1"), rounding=ROUND_HALF_UP
    )
    return int(thousandths)


def material_cost_kopecks(quantity_thousandths: int, unit_cost_kopecks: int) -> int:
    """Стоимость материалов: quantity * цена, half-up до копейки."""

    if quantity_thousandths < 0 or unit_cost_kopecks < 0:
        raise validation_error("Количество и цена материала не могут быть отрицательными.")
    return (quantity_thousandths * unit_cost_kopecks + 500) // 1000


def sum_kopecks(*values: int) -> int:
    return sum(values)


def format_kopecks_plain(kopecks: int) -> str:
    """Строка без символа валюты: 1234,56."""

    if not isinstance(kopecks, int) or isinstance(kopecks, bool):
        raise validation_error("Копейки должны быть целым числом.")
    sign = "-" if kopecks < 0 else ""
    rubles, cents = divmod(abs(kopecks), 100)
    groups = f"{rubles:,}".replace(",", " ")
    return f"{sign}{groups},{cents:02d}"


def require_positive_kopecks(value: int, *, what: str = "Сумма") -> int:
    if not isinstance(value, int) or isinstance(value, bool):
        raise validation_error(f"{what} должна быть целым числом копеек.")
    if value <= 0:
        raise validation_error(f"{what} должна быть больше нуля.")
    return value


def require_non_negative_kopecks(value: int, *, what: str = "Сумма") -> int:
    if not isinstance(value, int) or isinstance(value, bool):
        raise validation_error(f"{what} должна быть целым числом копеек.")
    if value < 0:
        raise validation_error(f"{what} не может быть отрицательной.")
    return value


def ensure_error_code(code: str) -> str:
    """Внутренняя проверка: используемые коды входят в A4 §4."""

    known = {
        value
        for name, value in vars(ErrorCode).items()
        if not name.startswith("_") and isinstance(value, str)
    }
    if code not in known:
        raise AppError(ErrorCode.CONSTRAINT, f"Неизвестный код ошибки: {code}")
    return code
