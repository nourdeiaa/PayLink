"""Observers: the notification module reacts to payment events, it is never called directly."""

from sqlalchemy.orm import Session

from app.modules.notifications import service


def on_payment_completed(session: Session, payload: dict) -> None:
    service.notify_payment(session, payload, "COMPLETED")


def on_payment_failed(session: Session, payload: dict) -> None:
    service.notify_payment(session, payload, "FAILED")
