"""TDD evidence #2 (Strategy pattern) and the exact-decimal rule."""

from datetime import timedelta
from decimal import Decimal

import pytest

from app.core.clock import utcnow
from app.core.errors import ValidationFailed
from app.core.money import money
from app.modules.fees import service as fees
from app.modules.fees.models import FeeRule
from app.modules.fees.strategies import FixedFee, PercentFee, TieredFee, strategy_for
from tests.helpers import ADMIN, ELECTRO, PHONE, biller_id, make_customer, pay, service_id


def test_floats_are_refused():
    with pytest.raises(TypeError):
        money(0.1)


def test_decimal_sums_are_exact():
    assert sum((money("0.10") for _ in range(30)), Decimal("0")) == Decimal("3.00")


def test_fixed_fee():
    assert FixedFee(Decimal("2.50")).fee(Decimal("350")) == Decimal("2.50")


@pytest.mark.parametrize("amount,expected", [
    ("100.00", "1.50"),      # 1.5 %
    ("10.00", "1.00"),       # 0.15 -> minimum 1 EGP
    ("66.66", "1.00"),       # 0.9999 -> minimum
    ("1000.00", "15.00"),
    ("33333.33", "500.00"),  # 499.99995 rounds half up
])
def test_percent_fee_with_minimum(amount, expected):
    assert PercentFee(Decimal("0.015"), Decimal("1.00")).fee(Decimal(amount)) == Decimal(expected)


@pytest.mark.parametrize("amount,expected", [("50", "2.00"), ("200.00", "2.00"), ("200.01", "4.00"), ("900", "4.00")])
def test_tiered_fee_boundaries(amount, expected):
    assert TieredFee(Decimal("200"), Decimal("2"), Decimal("4")).fee(Decimal(amount)) == Decimal(expected)


def test_strategy_factory_rejects_incomplete_tiered_rule():
    rule = FeeRule(service_id=1, fee_type="TIERED", fee_value=Decimal("2"))
    with pytest.raises(ValidationFailed):
        strategy_for(rule)


def test_seeded_rules_match_the_brief(session):
    sid = service_id(session, "ELECTROCO")
    assert fees.calculate(session, sid, Decimal("350")) == Decimal("2.50")
    assert fees.calculate(session, service_id(session, "AQUACO"), Decimal("80")) == Decimal("2.50")
    assert fees.calculate(session, service_id(session, "TOPUPNET"), Decimal("10")) == Decimal("1.00")
    assert fees.calculate(session, service_id(session, "NETCO"), Decimal("200")) == Decimal("2.00")
    assert fees.calculate(session, service_id(session, "NETCO"), Decimal("250")) == Decimal("4.00")


def test_promotion_makes_one_billers_fee_zero_only_inside_its_dates(session):
    now = utcnow()
    fees.create_promotion(session, biller_id(session, "ELECTROCO"), now - timedelta(days=1),
                          now + timedelta(days=1), "admin:1", "Ramadan")
    sid = service_id(session, "ELECTROCO")
    assert fees.calculate(session, sid, Decimal("350")) == Decimal("0.00")
    assert fees.calculate(session, sid, Decimal("350"), on=now + timedelta(days=2)) == Decimal("2.50")
    assert fees.calculate(session, service_id(session, "AQUACO"), Decimal("80")) == Decimal("2.50")


def test_admin_changes_fee_without_redeploy_and_it_applies_immediately(client, session):
    cid = make_customer(client, "1000.00")
    sid = service_id(session, "ELECTROCO")
    rule_id = client.get("/admin/fee-rules", headers=ADMIN).json()[0]["id"]
    assert pay(client, cid, sid, ELECTRO, "100.00").json()["fee"] == "2.50"
    r = client.put(f"/admin/fee-rules/{rule_id}", headers=ADMIN, json={"fee_value": "3.00", "reason": "Price review"})
    assert r.status_code == 200
    assert pay(client, cid, sid, ELECTRO, "100.00").json()["fee"] == "3.00"


def test_promotion_endpoint_gives_free_payments(client, session):
    now = utcnow()
    r = client.post("/admin/promotions", headers=ADMIN, json={
        "biller_id": biller_id(session, "TOPUPNET"), "start": (now - timedelta(hours=1)).isoformat(),
        "end": (now + timedelta(hours=1)).isoformat()})
    assert r.status_code == 201
    cid = make_customer(client, "200.00")
    inq = client.post("/payments/inquiry", headers={"X-Role": "customer", "X-Actor-Id": str(cid)},
                      json={"service_id": service_id(session, "TOPUPNET"), "fields": PHONE, "amount": "50.00"})
    assert inq.json()["fee"] == "0.00" and inq.json()["total"] == "50.00"
