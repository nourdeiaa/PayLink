"""One automated test for each of the 8 hard cases in brief section 2.7."""

import threading
import time
from datetime import timedelta
from decimal import Decimal

from sqlalchemy import func, select

from app.core.clock import utcnow
from app.modules.notifications import providers
from app.modules.payments.models import BillerCallback, Payment
from app.modules.retry import service as retry
from app.modules.wallet.models import LedgerEntry
from tests.helpers import (
    ADMIN,
    AQUA,
    ELECTRO,
    PHONE,
    SUPPORT,
    biller_id,
    customer_headers,
    make_customer,
    pay,
    service_id,
    wallet,
)


def wait_for(predicate, seconds=8.0):
    end = time.time() + seconds
    while time.time() < end:
        if predicate():
            return True
        time.sleep(0.1)
    return False


# ---------------------------------------------------------------- hard case 1
def test_case1_same_payment_sent_twice_is_charged_once(client, session, mocks):
    cid = make_customer(client, "1000.00")
    sid = service_id(session, "ELECTROCO")
    first = pay(client, cid, sid, ELECTRO, "350.00", key="mobile-retry-1")
    second = pay(client, cid, sid, ELECTRO, "350.00", key="mobile-retry-1")
    assert first.status_code == 201 and second.status_code == 200
    assert second.headers["Idempotent-Replay"] == "true"
    assert first.json()["reference"] == second.json()["reference"]
    assert wallet(client, cid)["available"] == Decimal("647.50")  # charged once
    assert session.execute(select(func.count(Payment.id))).scalar_one() == 1
    assert mocks.electroco.settlement_csv().count("PL-") == 1  # the biller was paid once


def test_case1_concurrent_duplicates_create_one_payment(client, session):
    cid = make_customer(client, "1000.00")
    sid = service_id(session, "ELECTROCO")
    barrier, responses = threading.Barrier(8), []

    def send():
        barrier.wait()
        responses.append(pay(client, cid, sid, ELECTRO, "100.00", key="same-key"))

    threads = [threading.Thread(target=send) for _ in range(8)]
    [t.start() for t in threads]
    [t.join() for t in threads]
    assert len({r.json()["reference"] for r in responses}) == 1
    assert session.execute(select(func.count(Payment.id))).scalar_one() == 1
    assert wallet(client, cid)["available"] == Decimal("897.50")


def test_case1_same_key_with_a_different_request_is_refused(client, session):
    cid = make_customer(client, "1000.00")
    sid = service_id(session, "ELECTROCO")
    assert pay(client, cid, sid, ELECTRO, "100.00", key="k").status_code == 201
    r = pay(client, cid, sid, ELECTRO, "200.00", key="k")
    assert r.status_code == 409 and r.json()["error"] == "idempotency_key_reused"


# ---------------------------------------------------------------- hard case 2
def test_case2_slow_electroco_makes_the_payment_unknown_and_keeps_the_money_held(client, session, mocks):
    """The brief's 12 s against a 10 s timeout, scaled down: 3 s answer vs a 1 s timeout."""
    assert client.get("/admin/config", headers=ADMIN).json()["biller_timeout_seconds"] == "10"
    client.put("/admin/config/biller_timeout_seconds", headers=ADMIN, json={"value": "1"})
    mocks.electroco.behavior(delay=3)
    cid = make_customer(client, "1000.00")
    r = pay(client, cid, service_id(session, "ELECTROCO"), ELECTRO, "350.00").json()
    assert r["status"] == "UNKNOWN" and r["outcome"] == "PROCESSING"
    assert "being processed" in r["message"]
    w = wallet(client, cid)
    assert w["held"] == Decimal("352.50") and w["available"] == Decimal("647.50")  # still reserved


def test_case2_unknown_is_resolved_by_the_retry_schedule(client, session, mocks):
    client.put("/admin/config/biller_timeout_seconds", headers=ADMIN, json={"value": "1"})
    mocks.electroco.behavior(delay=2)
    cid = make_customer(client, "1000.00")
    ref = pay(client, cid, service_id(session, "ELECTROCO"), ELECTRO, "350.00").json()["reference"]
    jobs = session.execute(select(retry.RetryJob).order_by(retry.RetryJob.run_at)).scalars().all()
    assert len(jobs) == 1 and jobs[0].payload["attempt"] == 1
    mocks.electroco.behavior(delay=0)
    time.sleep(1.2)  # let the slow biller finish recording the payment
    assert retry.run_due(session, now=utcnow() + timedelta(seconds=61)) == 1
    p = client.get(f"/payments/{ref}", headers=customer_headers(cid)).json()
    assert p["status"] == "COMPLETED"
    assert wallet(client, cid) == {"wallet_id": wallet(client, cid)["wallet_id"], "currency": "EGP",
                                   "available": Decimal("647.50"), "held": Decimal("0.00")}


def test_case2_retries_run_after_1_5_and_15_minutes_then_wait_for_reconciliation(client, session, mocks, monkeypatch):
    client.put("/admin/config/biller_timeout_seconds", headers=ADMIN, json={"value": "1"})
    mocks.electroco.behavior(delay=2)
    cid = make_customer(client, "1000.00")
    ref = pay(client, cid, service_id(session, "ELECTROCO"), ELECTRO, "350.00").json()["reference"]
    monkeypatch.setenv("ELECTROCO_URL", "http://127.0.0.1:9")  # the biller stays unreachable
    base = utcnow()
    for minutes in (1, 5, 15):
        assert retry.run_due(session, now=base + timedelta(minutes=minutes, seconds=1)) == 1
    assert retry.run_due(session, now=base + timedelta(hours=1)) == 0  # no 4th attempt
    p = session.execute(select(Payment).where(Payment.reference == ref)).scalar_one()
    session.refresh(p)
    assert p.status == "UNKNOWN"  # silence from the biller never triggers a refund
    assert wallet(client, cid)["held"] == Decimal("352.50")


# ---------------------------------------------------------------- hard case 3
class RecordingProvider:
    def __init__(self):
        self.sent = []

    def send(self, to, message):
        self.sent.append((to, message))


def test_case3_aquaco_refusal_fails_the_payment_releases_the_hold_and_sends_a_clear_sms(client, session, mocks):
    sms = RecordingProvider()
    providers.set_provider("SMS", sms)
    mocks.aquaco.behavior(fail_code="103")
    cid = make_customer(client, "500.00")
    r = pay(client, cid, service_id(session, "AQUACO"), AQUA, "100.00").json()
    assert r["outcome"] == "FAILED" and "already been paid" in r["failure_reason"]
    history = client.get(f"/support/payments/{r['reference']}", headers=SUPPORT).json()["history"]
    assert [h["to_status"] for h in history][-3:] == ["SENT_TO_BILLER", "FAILED", "REFUNDED"]
    assert wallet(client, cid)["available"] == Decimal("500.00") and wallet(client, cid)["held"] == Decimal("0.00")
    assert len(sms.sent) == 1 and "already been paid" in sms.sent[0][1] and "returned to your wallet" in sms.sent[0][1]


# ---------------------------------------------------------------- hard case 4
def test_case4_two_simultaneous_payments_when_the_balance_covers_one(client, session):
    cid = make_customer(client, "400.00")
    sid = service_id(session, "ELECTROCO")
    barrier, results = threading.Barrier(2), []

    def send():
        barrier.wait()
        results.append(pay(client, cid, sid, ELECTRO, "350.00").json())

    threads = [threading.Thread(target=send) for _ in range(2)]
    [t.start() for t in threads]
    [t.join() for t in threads]
    assert sorted(r["status"] for r in results) == ["COMPLETED", "REJECTED"]
    w = wallet(client, cid)
    assert w["available"] == Decimal("47.50") and w["held"] == Decimal("0.00")


def test_case4_stress_ten_payments_one_winner_balance_never_negative(client, session):
    cid = make_customer(client, "400.00")
    sid = service_id(session, "ELECTROCO")
    barrier, results = threading.Barrier(10), []

    def send():
        barrier.wait()
        results.append(pay(client, cid, sid, ELECTRO, "350.00").json()["status"])

    threads = [threading.Thread(target=send) for _ in range(10)]
    [t.start() for t in threads]
    [t.join() for t in threads]
    assert results.count("COMPLETED") == 1 and results.count("REJECTED") == 9
    lowest = session.execute(select(func.min(LedgerEntry.amount))).scalar_one()
    assert wallet(client, cid)["available"] >= 0 and lowest is not None


# ---------------------------------------------------------------- hard case 5
class DownProvider:
    def send(self, to, message):
        raise ConnectionError("SMS gateway is down")


def test_case5_sms_provider_down_payment_still_completes_sms_retried_then_undelivered(client, session):
    providers.set_provider("SMS", DownProvider())
    cid = make_customer(client, "500.00")
    r = pay(client, cid, service_id(session, "ELECTROCO"), ELECTRO, "100.00").json()
    assert r["status"] == "COMPLETED"  # the payment does not depend on the SMS
    notes = client.get("/notifications", params={"payment_reference": r["reference"]}, headers=SUPPORT).json()
    sms = next(n for n in notes if n["channel"] == "SMS")
    push = next(n for n in notes if n["channel"] == "PUSH")
    assert sms["status"] == "PENDING" and push["status"] == "SENT"

    base = utcnow()
    for attempt in (1, 2, 3):  # three retries, then give up
        assert retry.run_due(session, now=base + timedelta(minutes=attempt * 2)) == 1
    assert retry.run_due(session, now=base + timedelta(hours=1)) == 0
    notes = client.get("/notifications", params={"payment_reference": r["reference"]}, headers=SUPPORT).json()
    sms = next(n for n in notes if n["channel"] == "SMS")
    assert sms["status"] == "UNDELIVERED" and sms["retry_count"] == 3
    assert "SMS gateway is down" in sms["last_error"]


def test_case5_sms_recovers_during_the_retries(client, session):
    class Flaky:
        calls = 0

        def send(self, to, message):
            Flaky.calls += 1
            if Flaky.calls < 3:
                raise ConnectionError("temporary")

    providers.set_provider("SMS", Flaky())
    cid = make_customer(client, "500.00")
    ref = pay(client, cid, service_id(session, "ELECTROCO"), ELECTRO, "100.00").json()["reference"]
    retry.run_due(session, now=utcnow() + timedelta(minutes=2))
    retry.run_due(session, now=utcnow() + timedelta(minutes=4))
    sms = next(n for n in client.get("/notifications", params={"payment_reference": ref}, headers=SUPPORT).json()
               if n["channel"] == "SMS")
    assert sms["status"] == "SENT" and sms["retry_count"] == 2


# ---------------------------------------------------------------- hard case 6
def test_case6_topupnet_callback_twice_completes_once_second_is_ignored_and_logged(client, session, mocks):
    """Real flow: PayLink -> TopUpNet mock -> (after 0.3 s) the mock calls PayLink back TWICE."""
    mocks.topupnet.behavior(send_callbacks=True, callback_delay=0.3, callback_count=2, outcome="success")
    cid = make_customer(client, "500.00")
    r = pay(client, cid, service_id(session, "TOPUPNET"), PHONE, "100.00").json()
    assert r["status"] == "SENT_TO_BILLER" and r["outcome"] == "PROCESSING"
    ref = r["reference"]

    def two_callbacks_logged():
        return session.execute(select(func.count(BillerCallback.id))).scalar_one() == 2

    assert wait_for(lambda: client.get(f"/payments/{ref}", headers=customer_headers(cid)).json()["status"] == "COMPLETED")
    assert wait_for(two_callbacks_logged)
    session.expire_all()
    callbacks = session.execute(select(BillerCallback).order_by(BillerCallback.id)).scalars().all()
    assert [c.is_duplicate for c in callbacks] == [False, True]
    captures = session.execute(select(func.count(LedgerEntry.id)).where(LedgerEntry.entry_type == "CAPTURE")).scalar_one()
    assert captures == 1  # charged once
    assert wallet(client, cid)["available"] == Decimal("398.50")  # 100 + 1.50 fee
    detail = client.get(f"/support/payments/{ref}", headers=SUPPORT).json()
    assert len(detail["notifications"]) == 2  # one SMS + one push, not four


def test_case6_failed_callback_refunds_and_unknown_reference_is_404(client, session, mocks):
    cid = make_customer(client, "500.00")
    ref = pay(client, cid, service_id(session, "TOPUPNET"), PHONE, "100.00").json()["reference"]
    r = client.post("/callbacks/topupnet", json={"reference": ref, "callback_id": "c1", "status": "failed",
                                                 "reason": "Operator declined"})
    assert r.json()["result"] == "processed"
    assert client.get(f"/payments/{ref}", headers=customer_headers(cid)).json()["outcome"] == "FAILED"
    assert wallet(client, cid)["available"] == Decimal("500.00")
    # a late "success" for a payment that already failed must not change anything
    late = client.post("/callbacks/topupnet", json={"reference": ref, "callback_id": "c2", "status": "success"})
    assert late.json()["result"] == "duplicate_ignored"
    assert client.get(f"/payments/{ref}", headers=customer_headers(cid)).json()["outcome"] == "FAILED"
    assert client.post("/callbacks/topupnet", json={"reference": "PL-NOPE", "status": "success"}).status_code == 404


def test_case6_topupnet_rejects_immediately(client, session, mocks):
    mocks.topupnet.behavior(reject=True)
    cid = make_customer(client, "500.00")
    r = pay(client, cid, service_id(session, "TOPUPNET"), PHONE, "100.00").json()
    assert r["outcome"] == "FAILED" and "Invalid phone number" in r["failure_reason"]


# ---------------------------------------------------------------- hard case 7
def test_case7_settlement_lists_a_payment_paylink_has_as_failed(client, session, mocks):
    mocks.aquaco.behavior(fail_code="103")
    cid = make_customer(client, "500.00")
    failed_ref = pay(client, cid, service_id(session, "AQUACO"), AQUA, "100.00").json()["reference"]
    csv = f"reference,amount\n{failed_ref},100.00\n"
    r = client.post("/reconciliation/settlements", headers=ADMIN, json={
        "biller_id": biller_id(session, "AQUACO"), "settlement_date": utcnow().date().isoformat(), "csv": csv})
    assert r.status_code == 201 and r.json()["status"] == "PROCESSED"
    report = client.get("/reconciliation/reports", headers=SUPPORT, params={"date": utcnow().date().isoformat()}).json()
    diffs = report[0]["differences"]
    assert [(d["reference"], d["kind"], d["status"]) for d in diffs] == [(failed_ref, "LISTED_BUT_FAILED", "OPEN")]
    # flagged for support to review: the payment itself is NOT changed automatically
    assert client.get(f"/payments/{failed_ref}", headers=customer_headers(cid)).json()["outcome"] == "FAILED"


# ---------------------------------------------------------------- hard case 8
def test_case8_a_new_biller_needs_only_an_adapter_and_configuration(client, session):
    from app.modules.billers import factory
    from app.modules.billers.base import BillerAdapter, BillerResult, BillerStatus, BillInfo

    class TestCoAdapter(BillerAdapter):
        code = "TESTCO"

        def _inquire(self, fields):
            return BillInfo(Decimal("80.00"))

        def _pay(self, reference, amount, fields, callback_url=None):
            return BillerResult(BillerStatus.CONFIRMED, biller_reference="TC-1")

        def _query_status(self, reference):
            return BillerResult(BillerStatus.CONFIRMED)

    factory.register("TESTCO", lambda timeout: TestCoAdapter("http://unused", timeout))  # the one new integration
    try:
        b = client.post("/admin/billers", headers=ADMIN, json={"code": "TESTCO", "name": "TestCo"}).json()
        s = client.post(f"/admin/billers/{b['id']}/services", headers=ADMIN, json={
            "name": "Gas bill", "category": "GAS", "fields": [{"field_name": "customer_no"}]}).json()
        client.post("/admin/fee-rules", headers=ADMIN, json={"service_id": s["id"], "fee_type": "FIXED",
                                                            "fee_value": "1.00"})
        cid = make_customer(client, "200.00")
        r = pay(client, cid, s["id"], {"customer_no": "55"}, "80.00").json()
        assert r["status"] == "COMPLETED" and r["fee"] == "1.00"
        assert wallet(client, cid)["available"] == Decimal("119.00")
    finally:
        factory.REGISTRY.pop("TESTCO", None)



def test_email_provider_failure_is_retried_without_affecting_payment(client, session):
    class DownEmailProvider:
        def send(self, to, message):
            raise ConnectionError("Email gateway is down")

    providers.set_provider("EMAIL", DownEmailProvider())
    response = client.post("/customers", json={
        "name": "Email Retry Customer", "phone": "01098765432",
        "password": "secret1", "email": "retry@example.com"
    })
    assert response.status_code == 201
    cid = response.json()["id"]
    topup = client.post(
        f"/customers/{cid}/topups",
        headers=customer_headers(cid),
        json={"amount": "500.00", "method": "CARD", "card_number": "4111111111111111"},
    )
    assert topup.status_code == 201

    result = pay(client, cid, service_id(session, "ELECTROCO"), ELECTRO, "100.00").json()
    assert result["status"] == "COMPLETED"
    notes = client.get(
        "/notifications", params={"payment_reference": result["reference"]}, headers=SUPPORT
    ).json()
    email_note = next(item for item in notes if item["channel"] == "EMAIL")
    assert email_note["status"] == "PENDING"

    base = utcnow()
    for attempt in (1, 2, 3):
        assert retry.run_due(session, now=base + timedelta(minutes=attempt * 2)) == 1
    notes = client.get(
        "/notifications", params={"payment_reference": result["reference"]}, headers=SUPPORT
    ).json()
    email_note = next(item for item in notes if item["channel"] == "EMAIL")
    assert email_note["status"] == "UNDELIVERED"
    assert email_note["retry_count"] == 3
    assert "Email gateway is down" in email_note["last_error"]
