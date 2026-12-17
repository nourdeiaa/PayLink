"""Notifications (FR-22, FR-23). A failing provider never fails the payment.

First attempt fails -> retry up to `notification_max_retries` (3) times -> mark UNDELIVERED.
"""

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.clock import utcnow
from app.modules.config import service as config
from app.modules.notifications.models import Notification
from app.modules.notifications.providers import get_provider
from app.modules.retry import service as retry
from app.modules.wallet.models import Customer

CHANNELS = ("SMS", "EMAIL", "PUSH")
TEMPLATES = {
    "COMPLETED": "PayLink: your payment of {amount} EGP to {biller} was successful. Ref {reference}.",
    "FAILED": ("PayLink: your payment of {amount} EGP to {biller} failed: {reason}. "
               "Your money was returned to your wallet. Ref {reference}."),
}


def _deliver(session: Session, notification: Notification) -> bool:
    customer = session.get(Customer, notification.customer_id)
    try:
        if notification.channel == "EMAIL":
            if not customer.email:
                notification.status = "UNDELIVERED"
                notification.last_error = "Customer has no email address on file"
                return True
            recipient = customer.email
        else:
            recipient = customer.phone
        get_provider(notification.channel).send(recipient, notification.message)
    except Exception as exc:
        notification.last_error = str(exc)[:255]
        return False
    notification.status = "SENT"
    notification.last_error = None
    return True


def notify_payment(session: Session, payload: dict, template: str) -> list[Notification]:
    already = session.execute(
        select(Notification).where(Notification.payment_id == payload["payment_id"],
                                   Notification.template == template)
    ).scalars().all()
    if already:  # events are delivered at least once: make the handler idempotent
        return list(already)
    message = TEMPLATES[template].format(
        amount=payload["amount"], biller=payload["biller_code"], reference=payload["reference"],
        reason=payload.get("reason", ""),
    )
    created = []
    delay = config.get_float(session, "notification_retry_delay_seconds")
    customer = session.get(Customer, payload["customer_id"])
    channels = ("SMS", "EMAIL", "PUSH") if customer and customer.email else ("SMS", "PUSH")
    for channel in channels:
        n = Notification(payment_id=payload["payment_id"], customer_id=payload["customer_id"],
                         channel=channel, template=template, message=message)
        session.add(n)
        session.flush()
        if not _deliver(session, n):
            from app.modules.notifications.commands import RetryNotificationCommand

            retry.schedule_in(session, RetryNotificationCommand(n.id), delay)
        created.append(n)
    return created


def retry_notification(session: Session, notification_id: int) -> None:
    n = session.get(Notification, notification_id)
    if n is None or n.status != "PENDING":
        return
    n.retry_count += 1
    n.updated_at = utcnow()
    if _deliver(session, n):
        return
    if n.retry_count >= config.get_int(session, "notification_max_retries"):
        n.status = "UNDELIVERED"
        return
    from app.modules.notifications.commands import RetryNotificationCommand

    retry.schedule_in(session, RetryNotificationCommand(n.id),
                      config.get_float(session, "notification_retry_delay_seconds"))


def list_for_payment(session: Session, payment_id: int) -> list[Notification]:
    return list(session.execute(
        select(Notification).where(Notification.payment_id == payment_id).order_by(Notification.id)
    ).scalars())
