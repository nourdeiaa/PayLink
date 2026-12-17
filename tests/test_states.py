"""TDD evidence #1 (State pattern): the full state x event matrix of brief section 2.5."""

import pytest

from app.core.errors import InvalidTransition
from app.modules.payments.states import EVENTS, STATES, next_status

ALLOWED = {
    ("INITIATED", "funds_held"): "FUNDS_HELD",
    ("INITIATED", "rejected"): "REJECTED",
    ("FUNDS_HELD", "sent"): "SENT_TO_BILLER",
    ("SENT_TO_BILLER", "confirmed"): "COMPLETED",
    ("SENT_TO_BILLER", "refused"): "FAILED",
    ("SENT_TO_BILLER", "timeout"): "UNKNOWN",
    ("UNKNOWN", "confirmed"): "COMPLETED",
    ("UNKNOWN", "refused"): "FAILED",
    ("FAILED", "released"): "REFUNDED",
}


@pytest.mark.parametrize("status", sorted(STATES))
@pytest.mark.parametrize("event", EVENTS)
def test_every_state_event_pair(status, event):
    if (status, event) in ALLOWED:
        assert next_status(status, event) == ALLOWED[(status, event)]
    else:
        with pytest.raises(InvalidTransition):
            next_status(status, event)


def test_exactly_nine_transitions_exist():
    legal = [(s, e) for s in STATES for e in EVENTS if _ok(s, e)]
    assert len(legal) == 9


def _ok(status, event):
    try:
        next_status(status, event)
        return True
    except InvalidTransition:
        return False


@pytest.mark.parametrize("final", ["COMPLETED", "REJECTED", "REFUNDED"])
def test_final_states_accept_nothing(final):
    assert STATES[final].final
    assert not any(_ok(final, e) for e in EVENTS)


def test_unknown_is_never_refunded_automatically():
    """A payment in Unknown has no 'released' event: money stays held until the biller answers."""
    assert not _ok("UNKNOWN", "released")

def test_unknown_event_raises_invalid_transition():
    with pytest.raises(InvalidTransition):
        next_status("INITIATED", "cancelled")