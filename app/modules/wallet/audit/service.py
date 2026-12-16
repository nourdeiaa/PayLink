"""Audit log: who did it, when, and why. Money movements call this from the ledger itself."""

from decimal import Decimal

from sqlalchemy.orm import Session

from app.modules.audit.models import AuditLog


def parse_actor(actor: str) -> tuple[str, int | None]:
    """'customer:12' -> ('customer', 12); 'system' -> ('system', None)."""
    kind, _, raw = actor.partition(":")
    return kind or "system", int(raw) if raw.isdigit() else None


def record(
    session: Session,
    *,
    actor: str,
    action: str,
    reason: str,
    wallet_id: int | None = None,
    payment_id: int | None = None,
    amount: Decimal | None = None,
    details: dict | None = None,
) -> AuditLog:
    actor_type, actor_id = parse_actor(actor)
    row = AuditLog(
        actor_type=actor_type,
        actor_id=actor_id,
        action=action,
        reason=reason,
        wallet_id=wallet_id,
        payment_id=payment_id,
        amount=amount,
        details=details,
    )
    session.add(row)
    return row
