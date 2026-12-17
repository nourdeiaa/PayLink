"""Reconciliation: settlement files against PayLink's own records (FR-26)."""

from datetime import timedelta

import pytest
from sqlalchemy import select

from app.core.clock import utcnow
from app.core.errors import ValidationFailed
from app.modules.payments.models import Payment
from app.modules.reconciliation import service as recon
from tests.helpers import (
    ADMIN,
    AQUA,
    ELECTRO,
    SUPPORT,
    biller_id,
    customer_headers,
    make_customer,
    pay,
    service_id,
    wallet,
)

TODAY = lambda: utcnow().date().isoformat()  # noqa: E731


def upload(client, session, code, csv):
    r = client.post("/reconciliation/settlements", headers=ADMIN, json={
        "biller_id": biller_id(session, code), "settlement_date": TODAY(), "csv": csv})
    assert r.status_code == 201, r.text
    return client.get("/reconciliation/reports", headers=SUPPORT, params={"date": TODAY()}).json()[-1]["differences"]


def make_unknown(client, session, mocks):
    client.put("/admin/config/biller_timeout_seconds", headers=ADMIN, json={"value": "1"})
    mocks.electroco.behavior(delay=2)
    cid = make_customer(client, "1000.00")
    ref = pay(client, cid, service_id(session, "ELECTROCO"), ELECTRO, "100.00").json()["reference"]
    mocks.electroco.behavior(delay=0)
    return cid, ref


def test_matching_file_produces_no_differences(client, session, mocks):
    cid = make_customer(client, "1000.00")
    pay(client, cid, service_id(session, "ELECTROCO"), ELECTRO, "100.00")
    pay(client, cid, service_id(session, "ELECTROCO"), ELECTRO, "50.00")
    assert upload(client, session, "ELECTROCO", mocks.electroco.settlement_csv()) == []


def test_completed_payment_missing_from_the_file_is_flagged(client, session):
    cid = make_customer(client, "1000.00")
    ref = pay(client, cid, service_id(session, "ELECTROCO"), ELECTRO, "100.00").json()["reference"]
    diffs = upload(client, session, "ELECTROCO", "reference,amount\n")
    assert [(d["reference"], d["kind"]) for d in diffs] == [(ref, "MISSING_FROM_SETTLEMENT")]


def test_reference_unknown_to_paylink_is_flagged(client, session):
    diffs = upload(client, session, "ELECTROCO", "reference,amount\nPL-GHOST,10.00\n")
    assert diffs[0]["kind"] == "UNKNOWN_REFERENCE" and diffs[0]["status"] == "OPEN"


def test_unknown_payment_listed_by_the_biller_is_completed(client, session, mocks):
    cid, ref = make_unknown(client, session, mocks)
    assert client.get(f"/payments/{ref}", headers=customer_headers(cid)).json()["status"] == "UNKNOWN"
    diffs = upload(client, session, "ELECTROCO", f"reference,amount\n{ref},100.00\n")
    assert [(d["kind"], d["status"]) for d in diffs] == [("RESOLVED_COMPLETED", "RESOLVED")]
    assert client.get(f"/payments/{ref}", headers=customer_headers(cid)).json()["status"] == "COMPLETED"
    assert wallet(client, cid)["held"] == 0


def test_unknown_payment_absent_from_the_file_is_failed_and_refunded(client, session, mocks):
    cid, ref = make_unknown(client, session, mocks)
    diffs = upload(client, session, "ELECTROCO", "reference,amount\n")
    assert [(d["kind"], d["status"]) for d in diffs] == [("RESOLVED_FAILED", "RESOLVED")]
    p = client.get(f"/payments/{ref}", headers=customer_headers(cid)).json()
    assert p["status"] == "REFUNDED" and "found no payment" in p["failure_reason"]
    assert wallet(client, cid)["available"] == 1000 and wallet(client, cid)["held"] == 0


def test_processing_the_same_file_twice_changes_nothing(client, session, mocks):
    cid, ref = make_unknown(client, session, mocks)
    upload(client, session, "ELECTROCO", f"reference,amount\n{ref},100.00\n")
    file = session.execute(select(recon.SettlementFile)).scalars().first()
    recon.process(session, file.id)  # already PROCESSED -> ignored
    session.commit()
    assert len(client.get("/reconciliation/reports", headers=SUPPORT, params={"date": TODAY()}).json()[0]["differences"]) == 1


def test_bad_files_are_rejected(client, session):
    for csv in ("nonsense", "reference,amount\nPL-1,abc\n"):
        r = client.post("/reconciliation/settlements", headers=ADMIN, json={
            "biller_id": biller_id(session, "AQUACO"), "settlement_date": TODAY(), "csv": csv})
        assert r.status_code == 422
    with pytest.raises(ValidationFailed):
        recon.parse_csv("a,b\n1,2")


def test_report_for_a_date_without_a_file_is_404(client):
    r = client.get("/reconciliation/reports", headers=SUPPORT,
                   params={"date": (utcnow() - timedelta(days=30)).date().isoformat()})
    assert r.status_code == 404


def test_amount_mismatch_in_the_file_is_flagged(client, session):
    cid = make_customer(client, "1000.00")
    ref = pay(client, cid, service_id(session, "AQUACO"), AQUA, "100.00").json()["reference"]
    p = session.execute(select(Payment).where(Payment.reference == ref)).scalar_one()
    assert p.status == "COMPLETED"
    diffs = upload(client, session, "AQUACO", f"reference,amount\n{ref},90.00\n")
    assert [(d["reference"], d["kind"]) for d in diffs] == [(ref, "AMOUNT_MISMATCH")]
    assert "PayLink 100.00 EGP, biller 90.00 EGP" == diffs[0]["details"]
