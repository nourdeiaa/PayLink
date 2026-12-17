"""State pattern for the payment life cycle (brief section 2.5).

Each state class implements ONLY the events that are legal in that state; every other event
falls through to the base class and raises InvalidTransition. Completed, Rejected and Refunded
are final. Unknown deliberately has no `released` event: an Unknown payment is never refunded
automatically (money returns only once the biller is known not to have received it).

    Initiated      -funds_held-> FundsHeld     -rejected-> Rejected
    FundsHeld      -sent->       SentToBiller
    SentToBiller   -confirmed->  Completed     -refused-> Failed    -timeout-> Unknown
    Unknown        -confirmed->  Completed     -refused-> Failed
    Failed         -released->   Refunded
"""

from app.core.errors import InvalidTransition

EVENTS = ("funds_held", "rejected", "sent", "confirmed", "refused", "timeout", "released")


class PaymentState:
    name = ""
    final = False

    def _illegal(self, event: str):
        raise InvalidTransition(f"A payment in state {self.name} cannot handle '{event}'")

    def funds_held(self):
        return self._illegal("funds_held")

    def rejected(self):
        return self._illegal("rejected")

    def sent(self):
        return self._illegal("sent")

    def confirmed(self):
        return self._illegal("confirmed")

    def refused(self):
        return self._illegal("refused")

    def timeout(self):
        return self._illegal("timeout")

    def released(self):
        return self._illegal("released")


class Initiated(PaymentState):
    name = "INITIATED"

    def funds_held(self):
        return FundsHeld()

    def rejected(self):
        return Rejected()


class FundsHeld(PaymentState):
    name = "FUNDS_HELD"

    def sent(self):
        return SentToBiller()


class SentToBiller(PaymentState):
    name = "SENT_TO_BILLER"

    def confirmed(self):
        return Completed()

    def refused(self):
        return Failed()

    def timeout(self):
        return Unknown()


class Unknown(PaymentState):
    name = "UNKNOWN"

    def confirmed(self):
        return Completed()

    def refused(self):
        return Failed()


class Failed(PaymentState):
    name = "FAILED"

    def released(self):
        return Refunded()


class Completed(PaymentState):
    name = "COMPLETED"
    final = True


class Rejected(PaymentState):
    name = "REJECTED"
    final = True


class Refunded(PaymentState):
    name = "REFUNDED"
    final = True


STATES: dict[str, type[PaymentState]] = {
    cls.name: cls
    for cls in (Initiated, FundsHeld, SentToBiller, Unknown, Failed, Completed, Rejected, Refunded)
}


def state_of(status: str) -> PaymentState:
    return STATES[status]()


def next_status(status: str, event: str) -> str:
    """Return the new status or raise InvalidTransition."""
    if event not in EVENTS:
        raise InvalidTransition(f"Unknown payment event: '{event}'")

    return getattr(state_of(status), event)().name
