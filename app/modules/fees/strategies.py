
"""Strategy pattern: one class per fee rule type."""

from abc import ABC, abstractmethod
from decimal import Decimal

from app.core.errors import ValidationFailed
from app.core.money import ZERO, money


class FeeStrategy(ABC):
    """Base class for all fee calculation strategies."""

    @abstractmethod
    def fee(self, amount: Decimal) -> Decimal:
        """Calculate the fee for a given payment amount."""
        ...


class FixedFee(FeeStrategy):
    """Returns a constant fee regardless of payment amount."""

    def __init__(self, value: Decimal):
        self.value = money(value)

    def fee(self, amount: Decimal) -> Decimal:
        return self.value


class PercentFee(FeeStrategy):
    """Calculates a percentage fee with an optional minimum."""

    def __init__(self, rate: Decimal, minimum: Decimal | None):
        self.rate = Decimal(rate)
        self.minimum = money(minimum) if minimum is not None else ZERO

    def fee(self, amount: Decimal) -> Decimal:
        percentage_fee = money(Decimal(amount) * self.rate)
        return max(percentage_fee, self.minimum)


class TieredFee(FeeStrategy):
    """Applies a low fee up to the threshold and a high fee above it."""

    def __init__(self, threshold: Decimal, low: Decimal, high: Decimal):
        self.threshold = money(threshold)
        self.low = money(low)
        self.high = money(high)

    def fee(self, amount: Decimal) -> Decimal:
        if Decimal(amount) <= self.threshold:
            return self.low

        return self.high


class NoFee(FeeStrategy):
    """Returns zero during an active promotion."""

    def fee(self, amount: Decimal) -> Decimal:
        return ZERO


def strategy_for(rule) -> FeeStrategy:
    """Create the appropriate strategy based on a fee rule."""

    if rule.fee_type == "FIXED":
        return FixedFee(rule.fee_value)

    if rule.fee_type == "PERCENT":
        return PercentFee(rule.fee_value, rule.min_fee)

    if rule.fee_type == "TIERED":
        if rule.tier_threshold is None or rule.fee_value_high is None:
            raise ValidationFailed(
                "Tiered fee rule needs tier_threshold and fee_value_high"
            )

        return TieredFee(
            rule.tier_threshold,
            rule.fee_value,
            rule.fee_value_high,
        )

    raise ValidationFailed(f"Unknown fee type '{rule.fee_type}'")
