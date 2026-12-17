"""Support tools, refunds (FR-27), reports (FR-28), audit (FR-25) and configuration (FR-24)."""

from datetime import timedelta
from decimal import Decimal

from sqlalchemy import func, select

from app.core.clock import utcnow
from app.modules.audit.models import AuditLog
from app.modules.wallet.models import LedgerEntry
from tests.helpers import (
    ADMIN,
    AQUA,
    ELECTRO,
    SUPPORT,
    agent_headers,
    customer_headers,
    make_agent,
    make_customer,
    pay,
    service_id,
    wallet,
)


def complete_payment(client, session, balance="500.00", amount="100.00"):
    cid = make_customer(client, balance)
    ref = pay(client, cid, service_id(session, "ELECTROCO"), ELECTRO, amount).json()["reference"]
    return cid, ref


# ------------------------------------------------------------------ support search (FR-20)
def test_support_sees_the_complete_history_of_a_payment(client, session):
    cid, ref = complete_payment(client, session)
    d = client.get(f"/support/payments/{ref}", headers=SUPPORT).json()
    assert d["payment"]["status"] == "COMPLETED" and d["customer_id"] == cid and d["biller_code"] == "ELECTROCO"
    assert len(d["history"]) == 4 and len(d["notifications"]) == 2
    assert client.get(f"/support/payments/{ref}", headers=customer_headers(cid)).status_code == 403
    assert client.get("/support/payments/PL-NOPE", headers=SUPPORT).status_code == 404


# ------------------------------------------------------------------ refunds (FR-27)
def test_refund_request_then_support_approval_returns_amount_and_fee(client, session):
    cid, ref = complete_payment(client, session)
    assert wallet(client, cid)["available"] == Decimal("397.50")
    r = client.post("/refunds", headers=customer_headers(cid),
                    json={"customer_id": cid, "payment_reference": ref, "reason": "Wrong meter"})
    assert r.status_code == 201 and r.json()["status"] == "PENDING"
    assert wallet(client, cid)["available"] == Decimal("397.50")  # nothing moves until support approves
    a = client.post(f"/support/refunds/{r.json()['id']}/approve", headers=SUPPORT, json={"reason": "Verified"})
    assert a.json()["status"] == "APPROVED"
    assert wallet(client, cid)["available"] == Decimal("500.00")
    assert client.get(f"/payments/{ref}", headers=customer_headers(cid)).json()["status"] == "COMPLETED"
    assert client.post(f"/support/refunds/{r.json()['id']}/approve", headers=SUPPORT, json={}).status_code == 409


def test_refund_rules(client, session):
    cid, ref = complete_payment(client, session)
    other = make_customer(client, None)
    body = {"customer_id": cid, "payment_reference": ref, "reason": "x"}
    assert client.post("/refunds", headers=customer_headers(other), json=body).status_code == 403
    assert client.post("/refunds", headers=customer_headers(cid), json=body).status_code == 201
    assert client.post("/refunds", headers=customer_headers(cid), json=body).status_code == 409  # already requested
    assert client.post("/refunds", headers=customer_headers(cid),
                       json={**body, "payment_reference": "PL-NOPE"}).status_code == 404


def test_refund_can_be_rejected_by_support(client, session):
    cid, ref = complete_payment(client, session)
    r = client.post("/refunds", headers=customer_headers(cid),
                    json={"customer_id": cid, "payment_reference": ref, "reason": "Changed my mind"}).json()
    out = client.post(f"/support/refunds/{r['id']}/reject", headers=SUPPORT, json={"reason": "Not eligible"})
    assert out.json()["status"] == "REJECTED"
    assert wallet(client, cid)["available"] == Decimal("397.50")


def test_only_completed_payments_can_be_refunded(client, session, mocks):
    mocks.aquaco.behavior(fail_code="103")
    cid = make_customer(client, "500.00")
    ref = pay(client, cid, service_id(session, "AQUACO"), AQUA, "100.00").json()["reference"]
    r = client.post("/refunds", headers=customer_headers(cid), json={"customer_id": cid, "payment_reference": ref, "reason": "x"})
    assert r.status_code == 422


# ------------------------------------------------------------------ daily report (FR-28)
def test_daily_report_totals_fees_commissions_and_failures(client, session, mocks):
    cid, agent = make_customer(client, "2000.00"), make_agent(client)
    eid, aid = service_id(session, "ELECTROCO"), service_id(session, "AQUACO")
    pay(client, cid, eid, ELECTRO, "100.00")
    pay(client, cid, eid, ELECTRO, "200.00")
    client.post(f"/agents/{agent}/payments", headers={**agent_headers(agent), "Idempotency-Key": "r1"},
                json={"customer_id": cid, "service_id": eid, "fields": ELECTRO, "amount": "50.00"})
    mocks.aquaco.behavior(fail_code="103")
    pay(client, cid, aid, AQUA, "100.00")
    r = client.get("/admin/reports/daily", headers=ADMIN).json()
    assert r["completed_payments"] == 3 and r["total_amount"] == "350.00"
    assert r["fees_earned"] == "7.50" and r["commissions_paid"] == "1.00"
    assert r["failures_per_biller"] == {"AQUACO": 1}
    assert client.get("/admin/reports/daily", headers=SUPPORT).status_code == 403
    old = (utcnow() - timedelta(days=3)).date().isoformat()
    assert client.get("/admin/reports/daily", headers=ADMIN, params={"date": old}).json()["completed_payments"] == 0


# ------------------------------------------------------------------ audit log (FR-25, NFR-5)
def test_every_ledger_entry_has_an_audit_record_with_who_when_and_why(client, session, mocks):
    cid, agent = make_customer(client, "1000.00"), make_agent(client)
    eid = service_id(session, "ELECTROCO")
    pay(client, cid, eid, ELECTRO, "100.00")
    mocks.aquaco.behavior(fail_code="103")
    pay(client, cid, service_id(session, "AQUACO"), AQUA, "100.00")
    client.post(f"/agents/{agent}/payments", headers={**agent_headers(agent), "Idempotency-Key": "au1"},
                json={"customer_id": cid, "service_id": eid, "fields": ELECTRO, "amount": "50.00"})
    ref = pay(client, cid, eid, ELECTRO, "20.00").json()["reference"]
    rid = client.post("/refunds", headers=customer_headers(cid),
                      json={"customer_id": cid, "payment_reference": ref, "reason": "x"}).json()["id"]
    client.post(f"/support/refunds/{rid}/approve", headers=SUPPORT, json={"reason": "ok"})

    ledger = session.execute(select(func.count(LedgerEntry.id))).scalar_one()
    audited = session.execute(select(func.count(AuditLog.id)).where(AuditLog.action.like("LEDGER_%"))).scalar_one()
    assert ledger == audited > 10  # 100 % of money movements
    rows = session.execute(select(AuditLog)).scalars().all()
    assert all(r.actor_type and r.reason and r.created_at for r in rows)  # who, why, when
    refund_audit = session.execute(select(AuditLog).where(AuditLog.action == "LEDGER_REFUND")).scalar_one()
    assert (refund_audit.actor_type, refund_audit.actor_id) == ("support", 7)


def test_admin_actions_are_audited(client, session):
    client.post("/admin/billers", headers=ADMIN, json={"code": "NEWCO", "name": "NewCo"})
    client.put("/admin/config/min_payment", headers=ADMIN, json={"value": "10", "reason": "Policy 12"})
    client.post(f"/support/accounts/{make_customer(client, None)}/block", headers=SUPPORT, json={"reason": "Fraud ring"})
    actions = {a.action: a for a in session.execute(select(AuditLog)).scalars()}
    assert {"BILLER_CREATED", "CONFIG_CHANGED", "ACCOUNT_BLOCKED"} <= set(actions)
    assert actions["CONFIG_CHANGED"].reason == "Policy 12"
    assert actions["CONFIG_CHANGED"].details == {"key": "min_payment", "old": "5.00", "new": "10"}
    assert actions["ACCOUNT_BLOCKED"].actor_id == 7


def test_config_validation(client):
    assert client.put("/admin/config/nope", headers=ADMIN, json={"value": "1"}).status_code == 404
    assert client.put("/admin/config/min_payment", headers=ADMIN, json={"value": "abc"}).status_code == 422
    assert client.put("/admin/config/requery_delays_seconds", headers=ADMIN, json={"value": "30,60"}).status_code == 200
    assert client.get("/admin/config", headers=ADMIN).json()["requery_delays_seconds"] == "30,60"
