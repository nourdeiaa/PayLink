"""Event bus with a transactional outbox.

publish()  stores the event in the same transaction as the business change.
dispatch_pending() delivers a bounded batch; failed events remain pending for a later pass.

Who calls dispatch_pending is a deployment choice (ADR-002):
  EVENT_DISPATCH=inline  the API process delivers right after its own commit (tests, dev)
  EVENT_DISPATCH=worker  a separate worker container delivers (docker compose)
Notifications and Reconciliation only ever talk to the rest of the system through this bus.
"""

import logging
from collections.abc import Callable

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.config import settings
from app.core.clock import utcnow
from app.modules.events.models import EventOutbox

log = logging.getLogger("paylink.events")

Handler = Callable[[Session, dict], None]
_subscribers: dict[str, list[Handler]] = {}

PAYMENT_COMPLETED = "PaymentCompleted"
PAYMENT_FAILED = "PaymentFailed"
SETTLEMENT_UPLOADED = "SettlementUploaded"


def subscribe(event_type: str, handler: Handler) -> None:
    handlers = _subscribers.setdefault(event_type, [])
    if handler not in handlers:
        handlers.append(handler)


def clear_subscribers() -> None:
    _subscribers.clear()


def publish(session: Session, event_type: str, payload: dict) -> EventOutbox:
    row = EventOutbox(event_type=event_type, payload=payload)
    session.add(row)
    return row


def dispatch_pending(session: Session, limit: int = 100) -> int:
    """Attempt one bounded batch of pending events.

    Delivery is at-least-once: an event is marked processed only after every
    subscriber succeeds. Failed events remain pending for the next worker pass.
    Subscribers must therefore be idempotent. Selecting the batch only once
    prevents a failing event from being retried in a tight loop in this pass.
    """
    if limit < 1:
        raise ValueError("limit must be positive")

    rows = (
        session.execute(
            select(EventOutbox)
            .where(EventOutbox.processed_at.is_(None))
            .order_by(EventOutbox.id)
            .limit(limit)
            .with_for_update(skip_locked=True)
        )
        .scalars()
        .all()
    )
    if not rows:
        session.rollback()
        return 0

    delivered = 0
    for event in rows:
        errors = []
        for handler in _subscribers.get(event.event_type, []):
            try:
                with session.begin_nested():
                    handler(session, event.payload)
            except Exception as exc:  # isolate subscribers; retry the event later
                log.exception("handler %s failed for event %s", handler.__name__, event.id)
                errors.append(f"{handler.__name__}: {exc}")

        event.attempts += 1
        if errors:
            event.last_error = "; ".join(errors)[:500]
            # Keep processed_at NULL so the next worker pass can retry it.
        else:
            event.processed_at = utcnow()
            event.last_error = None
            delivered += 1

    session.commit()
    return delivered


def flush(session: Session) -> None:
    """Called by use cases after their commit. A no-op when a worker process delivers."""
    if settings.event_dispatch == "inline":
        dispatch_pending(session)
