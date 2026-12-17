"""Support tools: payment search, block/unblock accounts, refund requests (FR-20, 21, 27)."""

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.clock import utcnow
from app.core.errors import Conflict, Forbidden, NotFound, ValidationFailed
from app.modules.audit import service as audit
from app.modules.notifications import service as notifications
from app.modules.payments import service as payments
from app.modules.payments.models import BillerCallback, Payment
from app.modules.support.models import RefundRequest
from app.modules.wallet import service as wallet


def payment_detail(session: Session, reference: str) -> dict:
    payment = payments.get_by_reference(session, reference)
    callbacks = session.execute(select(BillerCallback).where(BillerCallback.payment_id == payment.id)
                                .order_by(BillerCallback.id)).scalars().all()
    refunds = session.execute(select(RefundRequest).where(RefundRequest.payment_id == payment.id)
                              .order_by(RefundRequest.id)).scalars().all()
    return {
        "payment": payment, "history": payments.history(session, payment.id),
        "notifications": notifications.list_for_payment(session, payment.id),
        "callbacks": callbacks, "refunds": refunds,
    }


def block_account(session: Session, customer_id: int, actor: str, reason: str) -> None:
    customer = wallet.get_customer(session, customer_id)
    customer.status = "BLOCKED"
    audit.record(session, actor=actor, action="ACCOUNT_BLOCKED", reason=reason,
                 details={"customer_id": customer_id})
    session.commit()


def unblock_account(session: Session, customer_id: int, actor: str, reason: str) -> None:
    customer = wallet.get_customer(session, customer_id)
    customer.status = "ACTIVE"
    customer.blocked_until = None
    audit.record(session, actor=actor, action="ACCOUNT_UNBLOCKED", reason=reason,
                 details={"customer_id": customer_id})
    session.commit()


def request_refund(session: Session, reference: str, customer_id: int, reason: str) -> RefundRequest:
    payment = payments.get_by_reference(session, reference)
    if payment.customer_id != customer_id:
        raise Forbidden("This payment belongs to another customer")
    if payment.status != "COMPLETED":
        raise ValidationFailed("Only completed payments can be refunded")
    open_requests = session.execute(
        select(RefundRequest).where(RefundRequest.payment_id == payment.id,
                                    RefundRequest.status.in_(("PENDING", "APPROVED")))
    ).first()
    if open_requests:
        raise Conflict("A refund was already requested for this payment")
    request = RefundRequest(payment_id=payment.id, customer_id=customer_id, reason=reason)
    session.add(request)
    audit.record(session, actor=f"customer:{customer_id}", action="REFUND_REQUESTED", reason=reason,
                 payment_id=payment.id)
    session.commit()
    return request


def _pending(session: Session, refund_id: int) -> RefundRequest:
    request = session.execute(
        select(RefundRequest).where(RefundRequest.id == refund_id).with_for_update()
    ).scalar_one_or_none()
    if request is None:
        raise NotFound(f"Refund request {refund_id} not found")
    if request.status != "PENDING":
        raise Conflict(f"Refund request is already {request.status}")
    return request


def approve_refund(session: Session, refund_id: int, actor: str, note: str) -> RefundRequest:
    """Return amount + fee to the customer. The payment itself stays Completed (a final state)."""
    request = _pending(session, refund_id)
    payment = session.get(Payment, request.payment_id)
    customer_wallet = wallet.wallet_of_customer(session, request.customer_id)
    wallet.credit(session, customer_wallet.id, payment.total, "REFUND", f"Refund approved: {note}",
                  actor, payment.id)
    clearing = wallet.system_wallet(session, "CLEARING")
    wallet.debit_system(session, clearing.id, payment.total, "REFUND_RECOVERY",
                        "Refund paid out, to be recovered from the biller", actor, payment.id)
    request.status = "APPROVED"
    request.decided_by = audit.parse_actor(actor)[1]
    request.decision_note = note
    request.decided_at = utcnow()
    audit.record(session, actor=actor, action="REFUND_APPROVED", reason=note, payment_id=payment.id,
                 amount=payment.total)
    session.commit()
    return request


def reject_refund(session: Session, refund_id: int, actor: str, note: str) -> RefundRequest:
    request = _pending(session, refund_id)
    request.status = "REJECTED"
    request.decided_by = audit.parse_actor(actor)[1]
    request.decision_note = note
    request.decided_at = utcnow()
    audit.record(session, actor=actor, action="REFUND_REJECTED", reason=note,
                 payment_id=request.payment_id)
    session.commit()
    return request
