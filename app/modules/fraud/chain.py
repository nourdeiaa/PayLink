"""Chain of Responsibility: every rule checks one thing and passes the payment on.

Order: blocked account -> single-payment limits -> daily limit -> velocity.
The first rule that refuses raises Rejection with a clear, customer-readable reason.
"""

from abc import ABC, abstractmethod
from dataclasses import dataclass
from datetime import datetime, timedelta
from decimal import Decimal

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.core.clock import utcnow
from app.core.errors import Rejection
from app.core.money import money
from app.modules.audit import service as audit
from app.modules.config import service as config
from app.modules.payments.models import Payment
from app.modules.wallet.models import Customer

COUNTED_FOR_DAILY_LIMIT = ("FUNDS_HELD", "SENT_TO_BILLER", "COMPLETED", "UNKNOWN")


@dataclass
class FraudContext:
    session: Session
    customer: Customer
    amount: Decimal
    now: datetime
    current_payment_id: int | None = None


class Rule(ABC):
    def __init__(self) -> None:
        self._next: Rule | None = None

    def then(self, nxt: "Rule") -> "Rule":
        self._next = nxt
        return nxt

    def handle(self, ctx: FraudContext) -> None:
        self.check(ctx)
        if self._next is not None:
            self._next.handle(ctx)

    @abstractmethod
    def check(self, ctx: FraudContext) -> None: ...


class BlockedAccountRule(Rule):
    def check(self, ctx: FraudContext) -> None:
        c = ctx.customer
        if c.status == "BLOCKED" or (c.blocked_until and c.blocked_until > ctx.now):
            raise Rejection("Account is blocked")


class SingleLimitRule(Rule):
    def check(self, ctx: FraudContext) -> None:
        lo = config.get_decimal(ctx.session, "min_payment")
        hi = config.get_decimal(ctx.session, "max_payment")
        if ctx.amount < lo:
            raise Rejection(f"Amount is below the minimum payment of {lo} EGP")
        if ctx.amount > hi:
            raise Rejection(f"Amount exceeds the single-payment limit of {hi} EGP")


class DailyLimitRule(Rule):
    def check(self, ctx: FraudContext) -> None:
        key = "daily_limit_verified" if ctx.customer.verification_level == "VERIFIED" else "daily_limit_basic"
        limit = config.get_decimal(ctx.session, key)
        day_start = ctx.now.replace(hour=0, minute=0, second=0, microsecond=0)
        used = ctx.session.execute(
            select(func.coalesce(func.sum(Payment.amount), 0)).where(
                Payment.customer_id == ctx.customer.id,
                Payment.created_at >= day_start,
                Payment.status.in_(COUNTED_FOR_DAILY_LIMIT),
                Payment.id != (ctx.current_payment_id or -1),
            )
        ).scalar_one()
        used = money(used)
        if used + ctx.amount > limit:
            raise Rejection(
                f"Daily limit of {limit} EGP exceeded (already used {used} EGP today)"
            )


class VelocityRule(Rule):
    """More than N payments in W seconds: block the account for M minutes."""

    def check(self, ctx: FraudContext) -> None:
        s = ctx.session
        max_payments = config.get_int(s, "velocity_max_payments")
        window = config.get_int(s, "velocity_window_seconds")
        minutes = config.get_int(s, "velocity_block_minutes")
        recent = s.execute(
            select(func.count(Payment.id)).where(
                Payment.customer_id == ctx.customer.id,
                Payment.created_at >= ctx.now - timedelta(seconds=window),
                Payment.id != (ctx.current_payment_id or -1),
            )
        ).scalar_one()
        if recent >= max_payments:
            ctx.customer.blocked_until = ctx.now + timedelta(minutes=minutes)
            audit.record(s, actor="system", action="ACCOUNT_AUTO_BLOCKED",
                         reason=f"More than {max_payments} payments in {window} seconds",
                         details={"customer_id": ctx.customer.id, "minutes": minutes})
            raise Rejection(
                f"Too many payments in a short time; the account is blocked for {minutes} minutes"
            )


def build_chain() -> Rule:
    head = BlockedAccountRule()
    head.then(SingleLimitRule()).then(DailyLimitRule()).then(VelocityRule())
    return head


def check(session: Session, customer: Customer, amount: Decimal, current_payment_id: int | None = None,
          now: datetime | None = None) -> None:
    """Raises Rejection when any rule refuses the payment."""
    build_chain().handle(FraudContext(session, customer, money(amount), now or utcnow(), current_payment_id))
