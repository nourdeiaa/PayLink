
"""Fees and commissions (FR-16, FR-17, FR-24)."""

from datetime import datetime
from decimal import Decimal

from app.modules.config import service as config
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.clock import utcnow
from app.core.errors import NotFound, ValidationFailed
from app.core.money import ZERO, money
from app.modules.audit import service as audit
from app.modules.catalog.models import Service
from app.modules.fees.models import Commission, FeeRule
from app.modules.fees.strategies import NoFee, strategy_for
from app.modules.wallet import service as wallet


def _has_active_promotion(rule: FeeRule, now: datetime) -> bool:
    """Check whether a promotion is active at the given time."""
    return (
        rule.is_promotion
        and rule.start_date is not None
        and rule.end_date is not None
        and rule.start_date <= now <= rule.end_date
    )


def calculate(
    session: Session,
    service_id: int,
    amount: Decimal,
    on: datetime | None = None,
) -> Decimal:
    """Calculate the payment fee using the active promotion or fee rule."""

    now = on or utcnow()

    rules = (
        session.execute(
            select(FeeRule).where(FeeRule.service_id == service_id)
        )
        .scalars()
        .all()
    )

    # Promotions take priority over regular fee rules.
    for rule in rules:
        if _has_active_promotion(rule, now):
            return NoFee().fee(amount)

    regular_rules = [rule for rule in rules if not rule.is_promotion]

    if not regular_rules:
        raise ValidationFailed(
            f"No fee rule configured for service {service_id}"
        )

    # Use the most recently created regular rule.
    latest_rule = max(regular_rules, key=lambda rule: rule.id)

    return strategy_for(latest_rule).fee(amount)


def list_rules(session: Session) -> list[FeeRule]:
    """Return all fee rules ordered by ID."""
    return list(
        session.execute(
            select(FeeRule).order_by(FeeRule.id)
        ).scalars()
    )


def create_rule(
    session: Session,
    service_id: int,
    fee_type: str,
    fee_value: Decimal,
    actor: str,
    reason: str,
    **extra,
) -> FeeRule:
    """Create and validate a fee rule."""

    if session.get(Service, service_id) is None:
        raise NotFound(f"Service {service_id} not found")

    rule = FeeRule(
        service_id=service_id,
        fee_type=fee_type.upper(),
        fee_value=fee_value,
        **extra,
    )

    strategy_for(rule)

    session.add(rule)

    audit.record(
        session,
        actor=actor,
        action="FEE_RULE_CREATED",
        reason=reason,
        details={
            "service_id": service_id,
            "fee_type": rule.fee_type,
        },
    )

    session.commit()
    return rule


def update_rule(
    session: Session,
    rule_id: int,
    actor: str,
    reason: str,
    **values,
) -> FeeRule:
    """Update an existing fee rule and record the changes."""

    rule = session.get(FeeRule, rule_id)

    if rule is None:
        raise NotFound(f"Fee rule {rule_id} not found")

    old_values = {
        key: str(getattr(rule, key))
        for key in values
    }

    for key, value in values.items():
        if value is not None:
            setattr(rule, key, value)

    strategy_for(rule)

    audit.record(
        session,
        actor=actor,
        action="FEE_RULE_CHANGED",
        reason=reason,
        details={
            "rule_id": rule_id,
            "old": old_values,
            "new": {key: str(value) for key, value in values.items()},
        },
    )

    session.commit()
    return rule


def create_promotion(
    session: Session,
    biller_id: int,
    start: datetime,
    end: datetime,
    actor: str,
    reason: str,
) -> list[FeeRule]:
    """Create zero-fee promotion rules for all services of one biller."""

    if end <= start:
        raise ValidationFailed("Promotion end must be after its start")

    services = (
        session.execute(
            select(Service).where(Service.biller_id == biller_id)
        )
        .scalars()
        .all()
    )

    if not services:
        raise NotFound(f"Biller {biller_id} has no services")

    promotion_rules = [
        FeeRule(
            service_id=service.id,
            fee_type="FIXED",
            fee_value=ZERO,
            is_promotion=True,
            start_date=start,
            end_date=end,
        )
        for service in services
    ]

    session.add_all(promotion_rules)

    audit.record(
        session,
        actor=actor,
        action="PROMOTION_CREATED",
        reason=reason,
        details={
            "biller_id": biller_id,
            "start": start.isoformat(),
            "end": end.isoformat(),
        },
    )

    session.commit()
    return promotion_rules


def credit_commission(
    session: Session,
    payment_id: int,
    fee: Decimal,
    agent_id: int,
    actor: str,
) -> Decimal:
    """Calculate and credit the agent's configured share of the service fee."""

    commission_rate = config.get_decimal(session, "commission_rate")
    commission_amount = money(fee * commission_rate)

    if commission_amount <= ZERO:
        return ZERO

    agent_wallet = wallet.wallet_of_agent(session, agent_id)

    wallet.credit(
        session,
        agent_wallet.id,
        commission_amount,
        "COMMISSION",
        "Agent commission",
        actor,
        payment_id,
    )

    session.add(
        Commission(
            payment_id=payment_id,
            agent_id=agent_id,
            amount=commission_amount,
        )
    )

    return commission_amount
