"""All money is an exact Decimal with two places. Floats are refused on purpose."""

from decimal import ROUND_HALF_UP, Decimal

CENT = Decimal("0.01")
ZERO = Decimal("0.00")


def money(value) -> Decimal:
    if isinstance(value, float):
        raise TypeError("floating point money is not allowed; use str, int or Decimal")
    return Decimal(str(value)).quantize(CENT, rounding=ROUND_HALF_UP)
