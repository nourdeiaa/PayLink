"""Adapters (Adapter + Factory patterns) and the ElectroCo v2 change request."""

from decimal import Decimal

import pytest

from app.core.errors import ValidationFailed
from app.modules.billers import factory
from app.modules.billers.base import BillerStatus, BillerUnavailable
from app.modules.billers.electroco_v1 import ElectroCoV1Adapter
from app.modules.billers.electroco_v2 import ElectroCoV2Adapter, sign, to_piasters
from tests.helpers import AQUA, ELECTRO, make_customer, pay, service_id, wallet


def test_piasters_conversion_is_exact():
    assert to_piasters(Decimal("350.00")) == 35000
    assert to_piasters(Decimal("0.05")) == 5
    assert to_piasters(Decimal("1234.56")) == 123456


def test_signature_is_hmac_sha256():
    assert sign(b"{}", "k") == sign(b"{}", "k") != sign(b"{}", "other")
    assert len(sign(b"{}", "k")) == 64


@pytest.mark.parametrize("version", ["v1", "v2"])
def test_electroco_payments_work_with_either_api_version(client, session, monkeypatch, version):
    """The rest of the system cannot tell which ElectroCo API version is in use."""
    monkeypatch.setenv("ELECTROCO_API_VERSION", version)
    cid = make_customer(client, "500.00")
    inq = client.post("/payments/inquiry", headers={"X-Role": "customer", "X-Actor-Id": str(cid)},
                      json={"service_id": service_id(session, "ELECTROCO"), "fields": ELECTRO})
    assert inq.json()["amount"] == "350.00"
    r = pay(client, cid, service_id(session, "ELECTROCO"), ELECTRO, "350.00")
    assert r.json()["status"] == "COMPLETED"
    assert wallet(client, cid)["available"] == Decimal("147.50")


def test_factory_selects_the_adapter_version_from_settings(monkeypatch):
    monkeypatch.setenv("ELECTROCO_API_VERSION", "v1")
    assert isinstance(factory.create("ELECTROCO", 5), ElectroCoV1Adapter)
    monkeypatch.setenv("ELECTROCO_API_VERSION", "v2")
    assert isinstance(factory.create("electroco", 5), ElectroCoV2Adapter)


def test_factory_refuses_a_biller_without_integration():
    with pytest.raises(ValidationFailed):
        factory.create("NOBODY", 5)


def test_v2_request_with_a_wrong_secret_is_refused_by_the_biller(session, monkeypatch, mocks):
    monkeypatch.setenv("ELECTROCO_SECRET", "wrong-secret")
    adapter = factory.create("ELECTROCO", 5)
    result = adapter.pay("PL-X", Decimal("10"), ELECTRO)
    assert result.status == BillerStatus.REFUSED and "signature" in result.reason


def test_unreachable_biller_means_the_payment_was_never_sent(session, monkeypatch):
    monkeypatch.setenv("ELECTROCO_URL", "http://127.0.0.1:9")
    result = factory.create("ELECTROCO", 2).pay("PL-X", Decimal("10"), ELECTRO)
    assert result.status == BillerStatus.REFUSED and "unreachable" in result.reason
    with pytest.raises(BillerUnavailable):
        factory.create("ELECTROCO", 2).inquire(ELECTRO)


def test_slow_biller_means_the_outcome_is_unknown(session, mocks):
    mocks.electroco.behavior(delay=1.5)
    result = factory.create("ELECTROCO", 0.3).pay("PL-SLOW", Decimal("10"), ELECTRO)
    assert result.status == BillerStatus.TIMEOUT


def test_aquaco_xml_parsing_and_error_codes(session, mocks):
    adapter = factory.create("AQUACO", 5)
    assert adapter.inquire(AQUA).amount == Decimal("120.00")
    assert adapter.pay("PL-A1", Decimal("120.00"), AQUA).status == BillerStatus.CONFIRMED
    assert adapter.pay("PL-A2", Decimal("120.01"), AQUA).reason.startswith("The amount is higher")
    assert adapter.query_status("PL-A1").status == BillerStatus.CONFIRMED
    assert adapter.query_status("PL-A2").status == BillerStatus.REFUSED
    assert adapter.query_status("PL-NEVER").status == BillerStatus.NOT_FOUND


def test_aquaco_500_is_treated_as_unknown_not_as_failure(session, mocks):
    mocks.aquaco.behavior(fail_code="500")
    assert factory.create("AQUACO", 5).pay("PL-A9", Decimal("10"), AQUA).status == BillerStatus.TIMEOUT


def test_topupnet_accept_then_status(session, mocks):
    adapter = factory.create("TOPUPNET", 5)
    r = adapter.pay("PL-T1", Decimal("50"), {"phone_number": "0101"}, callback_url=None)
    assert r.status == BillerStatus.PENDING
    assert adapter.query_status("PL-T1").status == BillerStatus.PENDING
    assert adapter.query_status("PL-NONE").status == BillerStatus.NOT_FOUND


# ------------------------------------------------------------------ NFR-3 resilience
def test_one_biller_outage_does_not_stop_payments_to_other_billers(client, session, monkeypatch):
    monkeypatch.setenv("ELECTROCO_URL", "http://127.0.0.1:9")  # ElectroCo is down
    cid = make_customer(client, "1000.00")
    down = pay(client, cid, service_id(session, "ELECTROCO"), ELECTRO, "100.00").json()
    assert down["outcome"] == "FAILED" and "unreachable" in down["failure_reason"]
    up = pay(client, cid, service_id(session, "AQUACO"), AQUA, "100.00").json()
    assert up["status"] == "COMPLETED"
    # the failed attempt cost the customer nothing
    assert wallet(client, cid)["available"] == Decimal("897.50")
