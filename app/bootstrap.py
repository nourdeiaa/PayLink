"""Wires the modules together: event subscriptions and retry-command registration."""

from app.modules.events import service as events


def bootstrap() -> None:
    from app.modules.notifications import commands as _notification_commands  # noqa: F401
    from app.modules.notifications import handlers as notifications
    from app.modules.payments import commands as _payment_commands  # noqa: F401
    from app.modules.reconciliation import handlers as reconciliation

    events.subscribe(events.PAYMENT_COMPLETED, notifications.on_payment_completed)
    events.subscribe(events.PAYMENT_FAILED, notifications.on_payment_failed)
    events.subscribe(events.SETTLEMENT_UPLOADED, reconciliation.on_settlement_uploaded)
