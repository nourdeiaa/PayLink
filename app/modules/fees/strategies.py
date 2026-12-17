"""Strategy pattern: one class per fee rule type, chosen by the rule's fee_type."""

from abc import ABC, abstractmethod
from decimal import Decimal

from app.core.errors import ValidationFailed
from app.core.money import ZERO, money


class FeeStrategy(ABC):
    @abstractmethod
    def fee(self, amount: Decimal) -> Decimal: ...


class FixedFee(FeeStrategy):
    def __init__(self, value: Decimal):
        self.value = money(value)

    def fee(self, amount: Decimal) -> Decimal:
        return self.value


class PercentFee(FeeStrategy):
    def __init__(self, rate: Decimal, minimum: Decimal | None):
        self.rate = Decimal(rate)
        self.minimum = money(minimum) if minimum is not None else ZERO

    def fee(self, amount: Decimal) -> Decimal:
        return max(money(Decimal(amount) * self.rate), self.minimum)


class TieredFee(FeeStrategy):
    """`low` up to and including the threshold, `high` above it."""

    def __init__(self, threshold: Decimal, low: Decimal, high: Decimal):
        self.threshold, self.low, self.high = money(threshold), money(low), money(high)

    def fee(self, amount: Decimal) -> Decimal:
        return self.low if Decimal(amount) <= self.threshold else self.high


class NoFee(FeeStrategy):
    """Used during a promotion period."""

    def fee(self, amount: Decimal) -> Decimal:
        return ZERO


def strategy_for(rule) -> FeeStrategy:
    kind = rule.fee_type
    if kind == "FIXED":
        return FixedFee(rule.fee_value)
    if kind == "PERCENT":
        return PercentFee(rule.fee_value, rule.min_fee)
    if kind == "TIERED":
        if rule.tier_threshold is None or rule.fee_value_high is None:
            raise ValidationFailed("Tiered fee rule needs tier_threshold and fee_value_high")
        return TieredFee(rule.tier_threshold, rule.fee_value, rule.fee_value_high)
    raise ValidationFailed(f"Unknown fee type '{kind}'")
