"""Payment processing: the orchestration of brief section 2.2 and the life cycle of 2.5.

Order of a payment (every step that changes money commits before the next network call):
  idempotency -> validate -> lock wallet -> fraud chain -> fee -> HOLD -> call biller
  -> CONFIRMED: capture hold, credit fee/commission     -> Completed
  -> REFUSED:   release hold                            -> Failed -> Refunded
  -> TIMEOUT:   keep the hold, schedule re-queries      -> Unknown
  -> PENDING:   keep waiting for the biller's callback  -> SentToBiller
"""

import hashlib
import json
import logging
import uuid
from datetime import datetime, timedelta
from decimal import Decimal

from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.config import settings
from app.core.clock import utcnow
from app.core.errors import Conflict, InsufficientFunds, NotFound, Rejection, ValidationFailed
from app.core.money import ZERO, money
from app.modules.billers import factory
from app.modules.billers.base import BillerResult, BillerStatus
from app.modules.catalog import service as catalog
from app.modules.config import service as config
from app.modules.events import service as events
from app.modules.fees import service as fees
from app.modules.fraud import chain as fraud
from app.modules.payments.models import BillerCallback, Payment, PaymentEvent
from app.modules.payments.states import next_status
from app.modules.retry import service as retry
from app.modules.wallet import service as wallet

log = logging.getLogger("paylink.payments")

OUTCOME = {
    "INITIATED": "PROCESSING", "FUNDS_HELD": "PROCESSING", "SENT_TO_BILLER": "PROCESSING",
    "UNKNOWN": "PROCESSING", "COMPLETED": "COMPLETED", "FAILED": "FAILED",
    "REFUNDED": "FAILED", "REJECTED": "REJECTED",
}


def outcome_of(payment: Payment) -> str:
    return OUTCOME[payment.status]


# ------------------------------------------------------------------ helpers
def transition(session: Session, payment: Payment, event: str, reason: str = "") -> None:
    """The only place a payment's status changes. Illegal events raise InvalidTransition."""
    new_status = next_status(payment.status, event)
    session.add(PaymentEvent(payment_id=payment.id, from_status=payment.status,
                             to_status=new_status, reason=reason[:255]))
    payment.status = new_status


def _event_payload(payment: Payment, reason: str = "") -> dict:
    return {
        "payment_id": payment.id, "reference": payment.reference, "customer_id": payment.customer_id,
        "amount": str(payment.amount), "fee": str(payment.fee), "biller_code": payment.biller_code,
        "reason": reason,
    }


def _request_hash(service_id: int, fields: dict, amount: Decimal, agent_id: int | None) -> str:
    raw = json.dumps([service_id, sorted(fields.items()), str(amount), agent_id])
    return hashlib.sha256(raw.encode()).hexdigest()


def _find_by_key(session: Session, customer_id: int, key: str) -> Payment | None:
    return session.execute(
        select(Payment).where(Payment.customer_id == customer_id, Payment.idempotency_key == key)
    ).scalar_one_or_none()


def _replay(existing: Payment, request_hash: str) -> Payment:
    if existing.request_hash != request_hash:
        raise Conflict("This idempotency key was already used with a different request",
                       code="idempotency_key_reused")
    return existing


def get_by_reference(session: Session, reference: str) -> Payment:
    payment = session.execute(select(Payment).where(Payment.reference == reference)).scalar_one_or_none()
    if payment is None:
        raise NotFound(f"Payment '{reference}' not found")
    return payment


def history(session: Session, payment_id: int) -> list[PaymentEvent]:
    return list(session.execute(
        select(PaymentEvent).where(PaymentEvent.payment_id == payment_id).order_by(PaymentEvent.id)
    ).scalars())


# ------------------------------------------------------------------ bill inquiry (FR-8)
def inquire(session: Session, service_id: int, fields: dict, amount: Decimal | None = None) -> dict:
    service = catalog.get_service(session, service_id)
    _ensure_available(service)
    clean = catalog.validate_fields(service, fields)
    adapter = factory.create(service.biller.code, config.get_float(session, "biller_timeout_seconds"))
    if adapter.supports_inquiry:
        info = adapter.inquire(clean)
        bill, description = info.amount, info.description
    else:
        if amount is None:
            raise ValidationFailed("An amount is required for this service")
        bill, description = money(amount), ""
    fee = fees.calculate(session, service_id, bill)
    return {"service_id": service_id, "amount": bill, "fee": fee, "total": bill + fee,
            "description": description}


def _ensure_available(service) -> None:
    if service.status != "ACTIVE" or service.biller.status != "ACTIVE":
        raise ValidationFailed("This service is not available")


# ------------------------------------------------------------------ pay a bill (FR-9..FR-13, FR-18)
def pay(
    session: Session, *, customer_id: int, service_id: int, fields: dict, amount: Decimal,
    idempotency_key: str, actor: str, agent_id: int | None = None,
) -> tuple[Payment, bool]:
    """Returns (payment, replayed). `replayed` is True when the idempotency key was seen before."""
    key = (idempotency_key or "").strip()
    if not key:
        raise ValidationFailed("An Idempotency-Key is required")
    amount = money(amount)
    service = catalog.get_service(session, service_id)
    clean = catalog.validate_fields(service, fields)
    request_hash = _request_hash(service_id, clean, amount, agent_id)

    existing = _find_by_key(session, customer_id, key)
    if existing is not None:
        return _replay(existing, request_hash), True

    customer = wallet.get_customer(session, customer_id)
    _ensure_available(service)
    timeout = config.get_float(session, "biller_timeout_seconds")
    factory.create(service.biller.code, timeout)  # fails early when no integration exists
    if agent_id is not None:
        wallet.get_agent(session, agent_id)

    payment = Payment(
        reference="PL-" + uuid.uuid4().hex[:16].upper(), customer_id=customer_id,
        service_id=service_id, agent_id=agent_id, idempotency_key=key, request_hash=request_hash,
        biller_code=service.biller.code, fields=clean, amount=amount, fee=ZERO, status="INITIATED",
    )
    session.add(payment)
    try:
        session.flush()
    except IntegrityError:  # a concurrent request with the same key won the race
        session.rollback()
        existing = _find_by_key(session, customer_id, key)
        if existing is None:
            raise
        return _replay(existing, request_hash), True
    session.add(PaymentEvent(payment_id=payment.id, from_status=None, to_status="INITIATED",
                             reason="Payment created"))

    customer_wallet = wallet.wallet_of_customer(session, customer_id)
    wallet.lock_wallet(session, customer_wallet.id)  # one payment per wallet at a time
    try:
        if not service.min_amount <= amount <= service.max_amount:
            raise Rejection(f"Amount must be between {service.min_amount} and {service.max_amount} EGP "
                            f"for {service.name}")
        fraud.check(session, customer, amount, current_payment_id=payment.id)
        payment.fee = fees.calculate(session, service_id, amount)
        wallet.hold(session, customer_wallet.id, payment.total, payment.id, actor)
    except (Rejection, InsufficientFunds) as exc:
        transition(session, payment, "rejected", exc.message)
        payment.failure_reason = exc.message
        session.commit()
        return payment, False

    transition(session, payment, "funds_held", "Fraud checks passed, funds held")
    transition(session, payment, "sent", "Request sent to biller")
    session.commit()  # hold + state are durable BEFORE the network call

    adapter = factory.create(payment.biller_code, timeout)
    result = adapter.pay(payment.reference, payment.amount, clean,
                         callback_url=f"{settings.callback_base_url}/callbacks/topupnet")
    apply_result(session, payment.id, result, actor="system:biller")
    return payment, False


# ------------------------------------------------------------------ outcome handling
def apply_result_no_commit(session: Session, payment_id: int, result: BillerResult, actor: str) -> bool:
    """Apply a biller answer to a SentToBiller/Unknown payment. Returns True if it changed anything.

    The payment row is locked, so a callback, a retry and a reconciliation run can never apply
    two different outcomes to the same payment.
    """
    payment = session.execute(
        select(Payment).where(Payment.id == payment_id).with_for_update()
    ).scalar_one()
    if payment.status not in ("SENT_TO_BILLER", "UNKNOWN"):
        return False
    if result.status == BillerStatus.CONFIRMED:
        _complete(session, payment, actor, result.biller_reference)
        return True
    if result.status == BillerStatus.REFUSED:
        _fail(session, payment, result.reason or "The biller refused the payment", actor)
        return True
    if result.status == BillerStatus.TIMEOUT and payment.status == "SENT_TO_BILLER":
        transition(session, payment, "timeout", result.reason or "No answer from the biller")
        _schedule_requery(session, payment.id, attempt=1, base=utcnow())
        return True
    # PENDING (waiting for callback), NOT_FOUND or a repeated timeout: stay where we are.
    return False


def apply_result(session: Session, payment_id: int, result: BillerResult, actor: str) -> Payment:
    apply_result_no_commit(session, payment_id, result, actor)
    session.commit()
    events.flush(session)
    return session.get(Payment, payment_id)


def _complete(session: Session, payment: Payment, actor: str, biller_reference: str | None) -> None:
    wallet.capture_hold(session, payment.id, actor)
    commission = ZERO
    if payment.agent_id is not None:
        commission = fees.credit_commission(session, payment.id, payment.fee, payment.agent_id, actor)
    clearing = wallet.system_wallet(session, "CLEARING")
    fee_wallet = wallet.system_wallet(session, "FEES")
    wallet.credit(session, clearing.id, payment.amount, "BILLER_PAYOUT",
                  f"Owed to {payment.biller_code}", actor, payment.id)
    wallet.credit(session, fee_wallet.id, payment.fee - commission, "FEE_INCOME",
                  "Service fee income", actor, payment.id)
    payment.biller_reference = biller_reference
    transition(session, payment, "confirmed", "Biller confirmed the payment")
    events.publish(session, events.PAYMENT_COMPLETED, _event_payload(payment))


def _fail(session: Session, payment: Payment, reason: str, actor: str) -> None:
    transition(session, payment, "refused", reason)
    payment.failure_reason = reason
    wallet.release_hold(session, payment.id, actor, f"Payment failed: {reason}"[:255])
    transition(session, payment, "released", "Hold released to the wallet")
    events.publish(session, events.PAYMENT_FAILED, _event_payload(payment, reason))


def _schedule_requery(session: Session, payment_id: int, attempt: int, base: datetime) -> None:
    from app.modules.payments.commands import RequeryPaymentCommand

    delays = config.get_int_list(session, "requery_delays_seconds")
    if attempt <= len(delays):
        retry.schedule(session, RequeryPaymentCommand(payment_id, attempt, base.isoformat()),
                       base + timedelta(seconds=delays[attempt - 1]))


# ------------------------------------------------------------------ TopUpNet callback (FR-14)
def handle_callback(session: Session, *, reference: str, callback_id: str, status: str, reason: str = "") -> dict:
    payment = get_by_reference(session, reference)
    key = callback_id or status
    seen = session.execute(
        select(BillerCallback).where(BillerCallback.biller_reference == reference,
                                     BillerCallback.callback_key == key)
    ).first()
    row = BillerCallback(payment_id=payment.id, callback_key=key, biller_reference=reference,
                         result=status, is_duplicate=seen is not None)
    session.add(row)
    if seen is not None:
        session.commit()
        log.info("duplicate callback ignored for %s", reference)
        return {"result": "duplicate_ignored", "status": payment.status}
    if status == "success":
        result = BillerResult(BillerStatus.CONFIRMED)
    elif status == "failed":
        result = BillerResult(BillerStatus.REFUSED, reason or "TopUpNet reported the top-up failed")
    else:
        raise ValidationFailed("callback status must be 'success' or 'failed'")
    applied = apply_result_no_commit(session, payment.id, result, "system:callback")
    row.is_duplicate = not applied
    session.commit()
    events.flush(session)
    session.refresh(payment)
    return {"result": "processed" if applied else "duplicate_ignored", "status": payment.status}
