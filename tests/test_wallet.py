"""Accounts and wallet: registration, verification, top-up, ledger, holds and concurrency."""

import threading
from decimal import Decimal

import pytest
from sqlalchemy import func, select
from tests.helpers import ADMIN, customer_headers, make_agent, make_customer, wallet

from app.core.errors import InsufficientFunds
from app.modules.wallet import service as wallet_service
from app.modules.wallet.models import LedgerEntry, Wallet


def test_register_creates_basic_customer_with_empty_wallet(client):
    r = client.post("/customers", json={"name": "Sara", "phone": "01011112222", "password": "secret1"})
    assert r.status_code == 201
    assert r.json()["verification_level"] == "BASIC" and r.json()["status"] == "ACTIVE"
    w = wallet(client, r.json()["id"])
    assert w["available"] == Decimal("0.00") and w["held"] == Decimal("0.00")


@pytest.mark.parametrize("body,code", [
    ({"name": "", "phone": "01011112222", "password": "secret1"}, 422),
    ({"name": "A", "phone": "abc", "password": "secret1"}, 422),
    ({"name": "A", "phone": "01011112222", "password": "123"}, 422),
])
def test_registration_validation(client, body, code):
    assert client.post("/customers", json=body).status_code == code


def test_duplicate_phone_is_a_conflict(client):
    body = {"name": "A", "phone": "01011112222", "password": "secret1"}
    assert client.post("/customers", json=body).status_code == 201
    assert client.post("/customers", json=body).status_code == 409


def test_passwords_are_stored_hashed(client, session):
    cid = make_customer(client, None)
    from app.modules.wallet.models import Customer
    stored = session.get(Customer, cid).password_hash
    assert "secret1" not in stored and wallet_service.verify_password("secret1", stored)


def test_verification_upgrade_is_admin_only(client):
    cid = make_customer(client, None)
    assert client.post(f"/admin/customers/{cid}/verification", headers=customer_headers(cid), json={}).status_code == 403
    r = client.post(f"/admin/customers/{cid}/verification", headers=ADMIN, json={"reason": "ID checked"})
    assert r.json()["verification_level"] == "VERIFIED"
    assert client.post(f"/admin/customers/{cid}/verification", headers=ADMIN, json={}).status_code == 409


def test_card_topup_and_declined_card(client):
    cid = make_customer(client, None)
    h = customer_headers(cid)
    ok = client.post(f"/customers/{cid}/topups", headers=h, json={"amount": "250.50", "method": "CARD", "card_number": "4111111111111111"})
    assert ok.status_code == 201 and wallet(client, cid)["available"] == Decimal("250.50")
    bad = client.post(f"/customers/{cid}/topups", headers=h, json={"amount": "10", "method": "CARD", "card_number": "4000000000000002"})
    assert bad.status_code == 422 and wallet(client, cid)["available"] == Decimal("250.50")


def test_agent_cash_topup(client):
    cid, agent = make_customer(client, None), make_agent(client)
    r = client.post(f"/customers/{cid}/topups", headers={"X-Role": "agent", "X-Actor-Id": str(agent)},
                    json={"amount": "300", "method": "AGENT_CASH", "agent_id": agent})
    assert r.status_code == 201 and wallet(client, cid)["available"] == Decimal("300.00")
    # a customer cannot self-declare a cash top-up
    assert client.post(f"/customers/{cid}/topups", headers=customer_headers(cid),
                       json={"amount": "300", "method": "AGENT_CASH", "agent_id": agent}).status_code == 403


def test_negative_or_zero_topup_refused(client):
    cid = make_customer(client, None)
    for amount in ("0", "-5"):
        assert client.post(f"/customers/{cid}/topups", headers=customer_headers(cid),
                           json={"amount": amount, "method": "CARD", "card_number": "4111"}).status_code == 422


def test_transaction_history_lists_ledger_entries(client):
    cid = make_customer(client, "100.00")
    rows = client.get(f"/customers/{cid}/transactions", headers=customer_headers(cid)).json()
    assert len(rows) == 1 and rows[0]["entry_type"] == "TOPUP" and rows[0]["amount"] == "100.00"


def test_customers_cannot_read_each_others_wallet(client):
    a, b = make_customer(client, "10.00"), make_customer(client, "10.00")
    assert client.get(f"/customers/{a}/wallet", headers=customer_headers(b)).status_code == 403


# ------------------------------------------------------------------ ledger
def test_balance_is_the_sum_of_ledger_entries_never_stored(session, client):
    cid = make_customer(client, "100.00")
    w = wallet_service.wallet_of_customer(session, cid)
    wallet_service.credit(session, w.id, Decimal("25.25"), "ADJUST", "test", "system")
    session.commit()
    assert wallet_service.balances(session, w.id)["available"] == Decimal("125.25")
    assert not hasattr(Wallet, "balance")  # there is no balance column to overwrite


def test_hold_release_and_capture_move_money_between_buckets(session, client):
    cid = make_customer(client, "100.00")
    w = wallet_service.wallet_of_customer(session, cid)
    from app.modules.payments.models import Payment
    p = Payment(reference="T1", customer_id=cid, service_id=1, idempotency_key="k", request_hash="h",
                biller_code="X", amount=Decimal("40"), status="INITIATED")
    session.add(p)
    session.flush()
    wallet_service.lock_wallet(session, w.id)
    wallet_service.hold(session, w.id, Decimal("40.00"), p.id, "system")
    session.commit()
    assert wallet_service.balances(session, w.id) == {"available": Decimal("60.00"), "held": Decimal("40.00")}
    wallet_service.release_hold(session, p.id, "system", "test release")
    session.commit()
    assert wallet_service.balances(session, w.id) == {"available": Decimal("100.00"), "held": Decimal("0.00")}


def test_hold_refuses_more_than_available(session, client):
    cid = make_customer(client, "10.00")
    w = wallet_service.wallet_of_customer(session, cid)
    with pytest.raises(InsufficientFunds):
        wallet_service.lock_wallet(session, w.id)
        wallet_service.hold(session, w.id, Decimal("10.01"), 999, "system")


def test_a_hold_can_only_be_closed_once(session, client):
    from app.modules.payments.models import Payment

    from app.core.errors import Conflict
    cid = make_customer(client, "100.00")
    w = wallet_service.wallet_of_customer(session, cid)
    p = Payment(reference="T2", customer_id=cid, service_id=1, idempotency_key="k2", request_hash="h",
                biller_code="X", amount=Decimal("40"), status="INITIATED")
    session.add(p)
    session.flush()
    wallet_service.hold(session, w.id, Decimal("40"), p.id, "system")
    wallet_service.capture_hold(session, p.id, "system")
    with pytest.raises(Conflict):
        wallet_service.release_hold(session, p.id, "system", "again")


def test_concurrent_holds_never_make_the_balance_negative(client):
    """NFR-1: 12 threads each try to hold 30 EGP from a 100 EGP wallet: exactly 3 may succeed."""
    from app.modules.payments.models import Payment

    from app.db import new_session
    cid = make_customer(client, "100.00")
    setup = new_session()
    w = wallet_service.wallet_of_customer(setup, cid)
    payment_ids = []
    for i in range(12):
        p = Payment(reference=f"C{i}", customer_id=cid, service_id=1, idempotency_key=f"c{i}",
                    request_hash="h", biller_code="X", amount=Decimal("30"), status="INITIATED")
        setup.add(p)
        setup.flush()
        payment_ids.append(p.id)
    setup.commit()
    results, barrier = [], threading.Barrier(12)

    def attempt(pid):
        s = new_session()
        try:
            barrier.wait()
            wallet_service.lock_wallet(s, w.id)
            wallet_service.hold(s, w.id, Decimal("30"), pid, "system")
            s.commit()
            results.append("held")
        except InsufficientFunds:
            s.rollback()
            results.append("refused")
        finally:
            s.close()

    threads = [threading.Thread(target=attempt, args=(pid,)) for pid in payment_ids]
    [t.start() for t in threads]
    [t.join() for t in threads]
    assert results.count("held") == 3 and results.count("refused") == 9
    final = wallet_service.balances(setup, w.id)
    assert final == {"available": Decimal("10.00"), "held": Decimal("90.00")}
    setup.close()


def test_money_is_conserved_and_no_customer_or_agent_wallet_is_ever_negative(client, session):
    """Whatever happens, every ledger entry sums to the money that came in through top-ups."""
    from tests.helpers import ELECTRO, pay, service_id
    cid = make_customer(client, "500.00")
    pay(client, cid, service_id(session, "ELECTROCO"), ELECTRO, "100.00")
    pay(client, cid, service_id(session, "ELECTROCO"), ELECTRO, "100.00")
    pay(client, cid, service_id(session, "ELECTROCO"), ELECTRO, "900.00")  # rejected: insufficient
    total = session.execute(select(func.sum(LedgerEntry.amount))).scalar_one()
    assert total == Decimal("500.00")
    per_wallet = session.execute(
        select(Wallet.owner_type, LedgerEntry.bucket, func.sum(LedgerEntry.amount))
        .join(LedgerEntry, LedgerEntry.wallet_id == Wallet.id).group_by(Wallet.id, Wallet.owner_type, LedgerEntry.bucket)
    ).all()
    assert all(total >= 0 for owner, _, total in per_wallet if owner != "SYSTEM")
