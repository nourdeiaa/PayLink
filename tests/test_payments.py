"""Payment processing: inquiry, the three billers, limits, fraud rules, agents, catalog effects."""

from datetime import timedelta
from decimal import Decimal

from sqlalchemy import func, select

from app.core.clock import utcnow
from app.modules.fees.models import Commission
from app.modules.wallet import service as wallet_service
from tests.helpers import (
    ADMIN,
    AQUA,
    ELECTRO,
    PHONE,
    SUPPORT,
    agent_headers,
    customer_headers,
    make_agent,
    make_customer,
    pay,
    service_id,
    wallet,
)


def inquire(client, cid, sid, fields, amount=None):
    body = {"service_id": sid, "fields": fields}
    if amount:
        body["amount"] = amount
    return client.post("/payments/inquiry", headers=customer_headers(cid), json=body)


# ------------------------------------------------------------------ inquiry (FR-8)
def test_electricity_inquiry_shows_amount_fee_and_total(client, session):
    cid = make_customer(client, None)
    r = inquire(client, cid, service_id(session, "ELECTROCO"), ELECTRO)
    assert r.status_code == 200
    assert (r.json()["amount"], r.json()["fee"], r.json()["total"]) == ("350.00", "2.50", "352.50")


def test_water_inquiry_uses_the_xml_biller(client, session):
    cid = make_customer(client, None)
    r = inquire(client, cid, service_id(session, "AQUACO"), AQUA)
    assert (r.json()["amount"], r.json()["total"]) == ("120.00", "122.50")


def test_mobile_topup_inquiry_needs_an_amount_and_charges_percentage(client, session):
    cid = make_customer(client, None)
    sid = service_id(session, "TOPUPNET")
    assert inquire(client, cid, sid, PHONE).status_code == 422
    assert inquire(client, cid, sid, PHONE, "100.00").json()["fee"] == "1.50"
    assert inquire(client, cid, sid, PHONE, "20.00").json()["fee"] == "1.00"


def test_unknown_meter_is_a_clear_422(client, session):
    cid = make_customer(client, None)
    r = inquire(client, cid, service_id(session, "ELECTROCO"), {"meter_number": "000"})
    assert r.status_code == 422 and "meter" in r.json()["message"]


def test_missing_required_field_is_rejected_before_any_biller_call(client, session):
    cid = make_customer(client, "100.00")
    r = pay(client, cid, service_id(session, "ELECTROCO"), {}, "50.00")
    assert r.status_code == 422 and "meter_number" in r.json()["message"]


# ------------------------------------------------------------------ paying (FR-9)
def test_pay_electricity_end_to_end_with_ledger_and_notifications(client, session):
    cid = make_customer(client, "1000.00")
    r = pay(client, cid, service_id(session, "ELECTROCO"), ELECTRO, "350.00")
    body = r.json()
    assert r.status_code == 201 and body["status"] == "COMPLETED" and body["total"] == "352.50"
    w = wallet(client, cid)
    assert w["available"] == Decimal("647.50") and w["held"] == Decimal("0.00")
    sup = client.get(f"/support/payments/{body['reference']}", headers=SUPPORT).json()
    assert [h["to_status"] for h in sup["history"]] == ["INITIATED", "FUNDS_HELD", "SENT_TO_BILLER", "COMPLETED"]
    assert {n["channel"] for n in sup["notifications"]} == {"SMS", "PUSH"}
    assert all(n["status"] == "SENT" for n in sup["notifications"])


def test_pay_water_through_aquaco_xml(client, session):
    cid = make_customer(client, "500.00")
    r = pay(client, cid, service_id(session, "AQUACO"), AQUA, "120.00")
    assert r.json()["status"] == "COMPLETED"
    assert wallet(client, cid)["available"] == Decimal("377.50")


def test_aquaco_refuses_overpayment_with_its_own_error_code(client, session):
    cid = make_customer(client, "500.00")
    r = pay(client, cid, service_id(session, "AQUACO"), AQUA, "150.00")
    assert r.json()["status"] == "REFUNDED" and "higher than the outstanding" in r.json()["failure_reason"]
    assert wallet(client, cid)["available"] == Decimal("500.00")


def test_insufficient_funds_is_rejected_and_nothing_is_held(client, session):
    cid = make_customer(client, "100.00")
    r = pay(client, cid, service_id(session, "ELECTROCO"), ELECTRO, "100.00")  # needs 102.50
    assert r.json()["status"] == "REJECTED" and "Insufficient funds" in r.json()["failure_reason"]
    assert wallet(client, cid)["available"] == Decimal("100.00")


def test_service_min_and_max_amounts(client, session):
    cid = make_customer(client, "20000.00", verified=True)
    sid = service_id(session, "ELECTROCO")
    low = pay(client, cid, sid, ELECTRO, "4.99").json()
    high = pay(client, cid, sid, ELECTRO, "10000.01").json()
    assert low["status"] == "REJECTED" and "between 5.00 and 10000.00" in low["failure_reason"]
    assert high["status"] == "REJECTED"
    assert pay(client, cid, sid, ELECTRO, "5.00").json()["status"] == "COMPLETED"  # exactly the minimum


def test_basic_account_daily_limit_is_5000_and_verified_is_30000(client, session):
    sid = service_id(session, "ELECTROCO")
    basic = make_customer(client, "9000.00")
    assert pay(client, basic, sid, ELECTRO, "3000.00").json()["status"] == "COMPLETED"
    over = pay(client, basic, sid, ELECTRO, "2100.00").json()
    assert over["status"] == "REJECTED" and "Daily limit of 5000" in over["failure_reason"]
    assert pay(client, basic, sid, ELECTRO, "2000.00").json()["status"] == "COMPLETED"  # exactly at the limit

    verified = make_customer(client, "9000.00", verified=True)
    for _ in range(2):
        assert pay(client, verified, sid, ELECTRO, "3000.00").json()["status"] == "COMPLETED"


def test_admin_can_change_a_limit_without_redeploying(client, session):
    cid = make_customer(client, "1000.00")
    sid = service_id(session, "ELECTROCO")
    assert pay(client, cid, sid, ELECTRO, "450.00").json()["status"] == "COMPLETED"
    r = client.put("/admin/config/daily_limit_basic", headers=ADMIN, json={"value": "500", "reason": "Risk review"})
    assert r.status_code == 200
    assert pay(client, cid, sid, ELECTRO, "100.00").json()["status"] == "REJECTED"


# ------------------------------------------------------------------ fraud: velocity and blocking (FR-19/21)
def test_sixth_payment_in_a_minute_blocks_the_account_for_ten_minutes(client, session):
    cid = make_customer(client, "500.00")
    sid = service_id(session, "ELECTROCO")
    for _ in range(5):
        assert pay(client, cid, sid, ELECTRO, "5.00").json()["status"] == "COMPLETED"
    sixth = pay(client, cid, sid, ELECTRO, "5.00").json()
    assert sixth["status"] == "REJECTED" and "blocked for 10 minutes" in sixth["failure_reason"]
    assert pay(client, cid, sid, ELECTRO, "5.00").json()["failure_reason"] == "Account is blocked"
    until = client.get(f"/customers/{cid}", headers=customer_headers(cid)).json()["blocked_until"]
    assert until is not None


def test_block_expires_after_ten_minutes(client, session):
    import pytest

    from app.core.errors import Rejection
    from app.modules.fraud import chain
    from app.modules.wallet.models import Customer
    cid = make_customer(client, "500.00")
    session.get(Customer, cid).blocked_until = utcnow() + timedelta(minutes=10)
    session.commit()
    customer = session.get(Customer, cid)
    with pytest.raises(Rejection):
        chain.check(session, customer, Decimal("10"), now=utcnow() + timedelta(minutes=9))
    chain.check(session, customer, Decimal("10"), now=utcnow() + timedelta(minutes=11))


def test_support_blocks_and_unblocks_an_account(client, session):
    cid = make_customer(client, "100.00")
    sid = service_id(session, "ELECTROCO")
    client.post(f"/support/accounts/{cid}/block", headers=SUPPORT, json={"reason": "Suspicious"})
    assert pay(client, cid, sid, ELECTRO, "10.00").json()["failure_reason"] == "Account is blocked"
    client.post(f"/support/accounts/{cid}/unblock", headers=SUPPORT, json={"reason": "Cleared"})
    assert pay(client, cid, sid, ELECTRO, "10.00").json()["status"] == "COMPLETED"
    assert client.post(f"/support/accounts/{cid}/block", headers=customer_headers(cid), json={}).status_code == 403


# ------------------------------------------------------------------ agents and commission (FR-17)
def test_agent_payment_credits_forty_percent_of_the_fee(client, session):
    cid, agent = make_customer(client, "500.00"), make_agent(client)
    r = client.post(f"/agents/{agent}/payments", headers={**agent_headers(agent), "Idempotency-Key": "a1"},
                    json={"customer_id": cid, "service_id": service_id(session, "ELECTROCO"),
                          "fields": ELECTRO, "amount": "100.00"})
    assert r.json()["status"] == "COMPLETED"
    agent_wallet = client.get(f"/agents/{agent}/wallet", headers=agent_headers(agent)).json()
    assert agent_wallet["available"] == "1.00"  # 40 % of 2.50
    assert session.execute(select(func.sum(Commission.amount))).scalar_one() == Decimal("1.00")
    fee_wallet = wallet_service.system_wallet(session, "FEES")
    assert wallet_service.balances(session, fee_wallet.id)["available"] == Decimal("1.50")


def test_no_commission_when_the_agent_payment_fails(client, session):
    cid, agent = make_customer(client, "2000.00"), make_agent(client)
    r = client.post(f"/agents/{agent}/payments", headers={**agent_headers(agent), "Idempotency-Key": "a2"},
                    json={"customer_id": cid, "service_id": service_id(session, "AQUACO"),
                          "fields": AQUA, "amount": "999.00"})
    assert r.json()["outcome"] == "FAILED"
    assert client.get(f"/agents/{agent}/wallet", headers=agent_headers(agent)).json()["available"] == "0.00"


def test_an_agent_cannot_pay_under_another_agents_id(client, session):
    cid, a1, a2 = make_customer(client, "50.00"), make_agent(client), make_agent(client)
    r = client.post(f"/agents/{a2}/payments", headers={**agent_headers(a1), "Idempotency-Key": "x"},
                    json={"customer_id": cid, "service_id": 1, "fields": ELECTRO, "amount": "10"})
    assert r.status_code == 403


# ------------------------------------------------------------------ catalog effects (FR-6/7)
def test_customers_see_only_active_billers_and_their_input_fields(client, session):
    billers = client.get("/billers").json()
    assert {b["code"] for b in billers} == {"ELECTROCO", "AQUACO", "TOPUPNET"}  # NETCO is disabled
    electro = next(b for b in billers if b["code"] == "ELECTROCO")
    assert electro["services"][0]["fields"][0]["field_name"] == "meter_number"


def test_admin_disables_a_biller_and_customers_cannot_pay_it(client, session):
    cid = make_customer(client, "100.00")
    biller = next(b for b in client.get("/billers").json() if b["code"] == "AQUACO")
    assert client.patch(f"/admin/billers/{biller['id']}", headers=ADMIN, json={"status": "DISABLED"}).status_code == 200
    assert "AQUACO" not in {b["code"] for b in client.get("/billers").json()}
    r = pay(client, cid, service_id(session, "AQUACO"), AQUA, "50.00")
    assert r.status_code == 422 and "not available" in r.json()["message"]


def test_admin_endpoints_reject_non_admins(client):
    assert client.post("/admin/billers", json={"code": "X", "name": "X"}, headers=SUPPORT).status_code == 403
    assert client.get("/admin/config", headers={"X-Role": "customer", "X-Actor-Id": "1"}).status_code == 403


def test_payment_belongs_to_its_customer(client, session):
    a, b = make_customer(client, "100.00"), make_customer(client, "100.00")
    ref = pay(client, a, service_id(session, "ELECTROCO"), ELECTRO, "10.00").json()["reference"]
    assert client.get(f"/payments/{ref}", headers=customer_headers(a)).status_code == 200
    assert client.get(f"/payments/{ref}", headers=customer_headers(b)).status_code == 403
    assert client.get("/payments/PL-NOPE", headers=customer_headers(a)).status_code == 404


def test_payment_keeps_a_snapshot_of_the_biller_and_fee(client, session):
    from app.modules.catalog import service as catalog
    cid = make_customer(client, "100.00")
    sid = service_id(session, "ELECTROCO")
    ref = pay(client, cid, sid, ELECTRO, "10.00").json()["reference"]
    catalog.update_biller(session, 1, "admin:1", name="Renamed", status="DISABLED")
    from app.modules.payments.models import Payment
    p = session.execute(select(Payment).where(Payment.reference == ref)).scalar_one()
    assert p.biller_code == "ELECTROCO" and p.fee == Decimal("2.50")



def test_customer_with_email_receives_email_notification(client, session):
    response = client.post("/customers", json={
        "name": "Email Customer", "phone": "01012345678",
        "password": "secret1", "email": "customer@example.com"
    })
    assert response.status_code == 201
    cid = response.json()["id"]
    topup = client.post(f"/customers/{cid}/topups", headers=customer_headers(cid),
                        json={"amount": "500.00", "method": "CARD",
                              "card_number": "4111111111111111"})
    assert topup.status_code == 201
    result = pay(client, cid, service_id(session, "ELECTROCO"), ELECTRO, "100.00")
    assert result.json()["status"] == "COMPLETED"
    notifications = client.get(
        f"/support/payments/{result.json()['reference']}", headers=SUPPORT
    ).json()["notifications"]
    assert {item["channel"] for item in notifications} == {"SMS", "EMAIL", "PUSH"}
    assert all(item["status"] == "SENT" for item in notifications)
