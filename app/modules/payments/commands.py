"""Command pattern: re-query an Unknown payment after 1, 5 and 15 minutes (brief section 2.6).

If the biller still cannot answer after the last attempt, the payment simply stays Unknown and
waits for reconciliation. It is NEVER refunded just because the biller was silent.
"""

from datetime import datetime, timedelta

from sqlalchemy.orm import Session

from app.modules.billers import factory
from app.modules.config import service as config
from app.modules.payments import service
from app.modules.payments.models import Payment
from app.modules.retry import service as retry


@retry.register
class RequeryPaymentCommand(retry.Command):
    kind = "REQUERY_PAYMENT"

    def __init__(self, payment_id: int, attempt: int, base_time: str):
        self.payment_id, self.attempt, self.base_time = payment_id, attempt, base_time

    def payload(self) -> dict:
        return {"payment_id": self.payment_id, "attempt": self.attempt, "base_time": self.base_time}

    @classmethod
    def from_payload(cls, payload: dict) -> "RequeryPaymentCommand":
        return cls(payload["payment_id"], payload["attempt"], payload["base_time"])

    def execute(self, session: Session) -> None:
        payment = session.get(Payment, self.payment_id)
        if payment is None or payment.status != "UNKNOWN":
            return  # already resolved by a callback, another retry or reconciliation
        timeout = config.get_float(session, "biller_timeout_seconds")
        result = factory.create(payment.biller_code, timeout).query_status(payment.reference)
        service.apply_result_no_commit(session, payment.id, result, "system:retry")
        session.flush()  # refresh() would discard the unflushed status change
        session.refresh(payment)
        delays = config.get_int_list(session, "requery_delays_seconds")
        if payment.status == "UNKNOWN" and self.attempt < len(delays):
            base = datetime.fromisoformat(self.base_time)
            retry.schedule(
                session,
                RequeryPaymentCommand(self.payment_id, self.attempt + 1, self.base_time),
                base + timedelta(seconds=delays[self.attempt]),
            )
