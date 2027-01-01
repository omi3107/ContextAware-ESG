"""Exact decimal helpers. No floating point anywhere."""

from __future__ import annotations

import re
from decimal import Context, Decimal

CONTEXT = Context(prec=50)
_PLAIN_NUMBER = re.compile(r"[+-]?(\d+(\.\d*)?|\.\d+)([eE][+-]?\d{1,3})?")


def parse_number(text: str) -> Decimal | None:
    """A plain decimal number, or None. Commas and words are not guessed at."""
    text = text.strip()
    return Decimal(text) if _PLAIN_NUMBER.fullmatch(text) else None


def multiply(a: Decimal, b: Decimal) -> Decimal:
    return CONTEXT.multiply(a, b)


def divide(a: Decimal, b: Decimal) -> Decimal:
    return CONTEXT.divide(a, b)


def total(values: list[Decimal]) -> Decimal:
    result = Decimal(0)
    for value in values:
        result = CONTEXT.add(result, value)
    return result


def show(value: Decimal | None, digits: int | None = None) -> str | None:
    """Plain notation without an exponent or needless zeros, optionally to `digits` significant."""
    if value is None:
        return None
    if digits:
        value = Context(prec=digits).plus(value)
    text = format(value, "f")
    return text.rstrip("0").rstrip(".") if "." in text else text


def same_after_rounding(a: Decimal, b: Decimal, precision_a: Decimal, precision_b: Decimal) -> bool:
    """Equal at the precision of the less precise value."""
    return abs(CONTEXT.subtract(a, b)) * 2 <= max(precision_a, precision_b)


def within(a: Decimal, b: Decimal, tolerance: Decimal) -> bool:
    """`a` is within a share `tolerance` of `b`."""
    return abs(CONTEXT.subtract(a, b)) <= multiply(tolerance, abs(b))


def ratio_within(a: Decimal, b: Decimal, limit: Decimal) -> bool:
    """`a` and `b` are at most `limit` times apart. False if either is not above zero."""
    if a <= 0 or b <= 0:
        return False
    return a <= multiply(b, limit) and b <= multiply(a, limit)
