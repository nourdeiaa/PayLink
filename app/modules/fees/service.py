"""Fees and commissions (FR-16, FR-17, FR-24)."""

from datetime import datetime
from decimal import Decimal

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.clock import utcnow
from app.core.errors import NotFound, ValidationFailed
from app.core.money import ZERO, money
from app.modules.audit import service as audit
from app.modules.catalog.models import Service
from app.modules.config import service as config
from app.modules.fees.models import Commission, FeeRule
from app.modules.fees.strategies import NoFee, strategy_for
from app.modules.wallet import service as wallet


def calculate(session: Session, service_id: int, amount: Decimal, on: datetime | None = None) -> Decimal:
    """Fee for one payment: promotion window first, otherwise the service's configured rule."""
    now = on or utcnow()
    rules = session.execute(select(FeeRule).where(FeeRule.service_id == service_id)).scalars().all()
    for rule in rules:
        if rule.is_promotion and rule.start_date and rule.end_date and rule.start_date <= now <= rule.end_date:
            return NoFee().fee(amount)
    regular = [r for r in rules if not r.is_promotion]
    if not regular:
        raise ValidationFailed(f"No fee rule configured for service {service_id}")
    return strategy_for(max(regular, key=lambda r: r.id)).fee(amount)


def list_rules(session: Session) -> list[FeeRule]:
    return list(session.execute(select(FeeRule).order_by(FeeRule.id)).scalars())


def create_rule(session: Session, service_id: int, fee_type: str, fee_value: Decimal, actor: str,
                reason: str, **extra) -> FeeRule:
    if session.get(Service, service_id) is None:
        raise NotFound(f"Service {service_id} not found")
    rule = FeeRule(service_id=service_id, fee_type=fee_type.upper(), fee_value=fee_value, **extra)
    strategy_for(rule)  # validates the combination
    session.add(rule)
    audit.record(session, actor=actor, action="FEE_RULE_CREATED", reason=reason,
                 details={"service_id": service_id, "fee_type": rule.fee_type})
    session.commit()
    return rule


def update_rule(session: Session, rule_id: int, actor: str, reason: str, **values) -> FeeRule:
    rule = session.get(FeeRule, rule_id)
    if rule is None:
        raise NotFound(f"Fee rule {rule_id} not found")
    old = {k: str(getattr(rule, k)) for k in values}
    for key, value in values.items():
        if value is not None:
            setattr(rule, key, value)
    strategy_for(rule)
    audit.record(session, actor=actor, action="FEE_RULE_CHANGED", reason=reason,
                 details={"rule_id": rule_id, "old": old, "new": {k: str(v) for k, v in values.items()}})
    session.commit()
    return rule


def create_promotion(session: Session, biller_id: int, start: datetime, end: datetime, actor: str,
                     reason: str) -> list[FeeRule]:
    """Fee 0 for every service of one biller between two dates."""
    if end <= start:
        raise ValidationFailed("Promotion end must be after its start")
    services = session.execute(select(Service).where(Service.biller_id == biller_id)).scalars().all()
    if not services:
        raise NotFound(f"Biller {biller_id} has no services")
    rules = [FeeRule(service_id=s.id, fee_type="FIXED", fee_value=ZERO, is_promotion=True,
                     start_date=start, end_date=end) for s in services]
    session.add_all(rules)
    audit.record(session, actor=actor, action="PROMOTION_CREATED", reason=reason,
                 details={"biller_id": biller_id, "start": start.isoformat(), "end": end.isoformat()})
    session.commit()
    return rules


def credit_commission(session: Session, payment_id: int, fee: Decimal, agent_id: int, actor: str) -> Decimal:
    """Agent earns a share of the service fee (40 % by default) when the payment completes."""
    amount = money(fee * config.get_decimal(session, "commission_rate"))
    if amount <= ZERO:
        return ZERO
    agent_wallet = wallet.wallet_of_agent(session, agent_id)
    wallet.credit(session, agent_wallet.id, amount, "COMMISSION", "Agent commission", actor, payment_id)
    session.add(Commission(payment_id=payment_id, agent_id=agent_id, amount=amount))
    return amount
