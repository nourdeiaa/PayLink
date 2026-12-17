
"""Tests for fee calculations, money precision, and fee strategies.

TDD evidence #2: Strategy pattern and exact-decimal calculations.
"""

from datetime import timedelta
from decimal import Decimal

import pytest

from app.core.clock import utcnow
from app.core.errors import ValidationFailed
from app.core.money import money
from app.modules.fees import service as fees
from app.modules.fees.models import FeeRule
from app.modules.fees.strategies import (
    FixedFee,
    PercentFee,
    TieredFee,
    strategy_for,
)
from tests.helpers import ADMIN, ELECTRO, PHONE, biller_id, make_customer, pay, service_id


# ---------------------------------------------------------
# Money precision
# ---------------------------------------------------------

def test_money_rejects_float_values():
    """Float values must not be accepted for monetary calculations."""
    with pytest.raises(TypeError):
        money(0.1)


def test_decimal_addition_is_exact():
    """Decimal arithmetic must preserve exact monetary values."""
    total = sum(
        (money("0.10") for _ in range(30)),
        Decimal("0"),
    )

    assert total == Decimal("3.00")


# ---------------------------------------------------------
# Fixed fee strategy
# ---------------------------------------------------------

def test_fixed_fee_returns_configured_amount():
    strategy = FixedFee(Decimal("2.50"))

    assert strategy.fee(Decimal("350")) == Decimal("2.50")


def test_fixed_fee_is_independent_of_payment_amount():
    strategy = FixedFee(Decimal("2.50"))

    assert strategy.fee(Decimal("10")) == Decimal("2.50")
    assert strategy.fee(Decimal("1000")) == Decimal("2.50")


# ---------------------------------------------------------
# Percentage fee strategy
# ---------------------------------------------------------

@pytest.mark.parametrize(
    "amount, expected",
    [
        ("100.00", "1.50"),       # 1.5% = 1.50
        ("10.00", "1.00"),        # Minimum fee applies
        ("66.66", "1.00"),        # 0.9999 rounds to 1.00
        ("1000.00", "15.00"),     # Normal percentage calculation
        ("33333.33", "500.00"),   # Half-up rounding boundary
    ],
)
def test_percentage_fee_with_minimum(amount, expected):
    strategy = PercentFee(
        Decimal("0.015"),
        Decimal("1.00"),
    )

    assert strategy.fee(Decimal(amount)) == Decimal(expected)


def test_percentage_fee_above_minimum():
    strategy = PercentFee(
        Decimal("0.015"),
        Decimal("1.00"),
    )

    assert strategy.fee(Decimal("200")) == Decimal("3.00")


# ---------------------------------------------------------
# Tiered fee strategy
# ---------------------------------------------------------

@pytest.mark.parametrize(
    "amount, expected",
    [
        ("50", "2.00"),
        ("199.99", "2.00"),
        ("200.00", "2.00"),     # Exact threshold
        ("200.01", "4.00"),     # Immediately above threshold
        ("900", "4.00"),
    ],
)
def test_tiered_fee_boundary_values(amount, expected):
    strategy = TieredFee(
        Decimal("200"),
        Decimal("2"),
        Decimal("4"),
    )

    assert strategy.fee(Decimal(amount)) == Decimal(expected)


# ---------------------------------------------------------
# Fee strategy factory
# ---------------------------------------------------------

def test_strategy_factory_rejects_incomplete_tiered_rule():
    rule = FeeRule(
        service_id=1,
        fee_type="TIERED",
        fee_value=Decimal("2"),
    )

    with pytest.raises(ValidationFailed):
        strategy_for(rule)


def test_strategy_factory_rejects_unknown_fee_type():
    rule = FeeRule(
        service_id=1,
        fee_type="UNKNOWN",
        fee_value=Decimal("2"),
    )

    with pytest.raises(ValidationFailed):
        strategy_for(rule)


# ---------------------------------------------------------
# Seeded fee configuration
# ---------------------------------------------------------

def test_seeded_fee_rules_match_business_requirements(session):
    electricity_id = service_id(session, "ELECTROCO")
    water_id = service_id(session, "AQUACO")
    mobile_id = service_id(session, "TOPUPNET")
    internet_id = service_id(session, "NETCO")

    # Fixed electricity and water fees.
    assert fees.calculate(
        session, electricity_id, Decimal("350")
    ) == Decimal("2.50")

    assert fees.calculate(
        session, water_id, Decimal("80")
    ) == Decimal("2.50")

    # Percentage mobile top-up fee with minimum.
    assert fees.calculate(
        session, mobile_id, Decimal("10")
    ) == Decimal("1.00")

    # Tiered internet fees.
    assert fees.calculate(
        session, internet_id, Decimal("200")
    ) == Decimal("2.00")

    assert fees.calculate(
        session, internet_id, Decimal("250")
    ) == Decimal("4.00")


# ---------------------------------------------------------
# Promotion periods
# ---------------------------------------------------------

def test_promotion_applies_only_within_its_date_window(session):
    now = utcnow()

    fees.create_promotion(
        session,
        biller_id(session, "ELECTROCO"),
        now - timedelta(days=1),
        now + timedelta(days=1),
        "admin:1",
        "Ramadan",
    )

    electricity_id = service_id(session, "ELECTROCO")
    water_id = service_id(session, "AQUACO")

    # Active promotion.
    assert fees.calculate(
        session, electricity_id, Decimal("350"), on=now
    ) == Decimal("0.00")

    # After promotion ends.
    assert fees.calculate(
        session,
        electricity_id,
        Decimal("350"),
        on=now + timedelta(days=2),
    ) == Decimal("2.50")

    # Another biller is unaffected.
    assert fees.calculate(
        session, water_id, Decimal("80"), on=now
    ) == Decimal("2.50")


def test_promotion_includes_start_and_end_boundaries(session):
    now = utcnow()
    start = now - timedelta(hours=1)
    end = now + timedelta(hours=1)

    fees.create_promotion(
        session,
        biller_id(session, "ELECTROCO"),
        start,
        end,
        "admin:1",
        "Boundary test",
    )

    electricity_id = service_id(session, "ELECTROCO")

    assert fees.calculate(
        session, electricity_id, Decimal("100"), on=start
    ) == Decimal("0.00")

    assert fees.calculate(
        session, electricity_id, Decimal("100"), on=end
    ) == Decimal("0.00")


def test_promotion_rejects_invalid_date_range(session):
    now = utcnow()

    with pytest.raises(ValidationFailed):
        fees.create_promotion(
            session,
            biller_id(session, "ELECTROCO"),
            now,
            now - timedelta(days=1),
            "admin:1",
            "Invalid promotion",
        )


# ---------------------------------------------------------
# Admin fee management
# ---------------------------------------------------------

def test_admin_fee_update_applies_immediately(client, session):
    customer_id = make_customer(client, "1000.00")
    electricity_id = service_id(session, "ELECTROCO")

    rule_id = client.get(
        "/admin/fee-rules",
        headers=ADMIN,
    ).json()[0]["id"]

    # Original fee.
    first_payment = pay(
        client, customer_id, electricity_id, ELECTRO, "100.00"
    )

    assert first_payment.json()["fee"] == "2.50"

    # Update fee through the admin endpoint.
    response = client.put(
        f"/admin/fee-rules/{rule_id}",
        headers=ADMIN,
        json={
            "fee_value": "3.00",
            "reason": "Price review",
        },
    )

    assert response.status_code == 200

    # New fee applies without redeployment.
    second_payment = pay(
        client, customer_id, electricity_id, ELECTRO, "100.00"
    )

    assert second_payment.json()["fee"] == "3.00"


# ---------------------------------------------------------
# Promotion API
# ---------------------------------------------------------

def test_promotion_endpoint_provides_free_payments(client, session):
    now = utcnow()

    response = client.post(
        "/admin/promotions",
        headers=ADMIN,
        json={
            "biller_id": biller_id(session, "TOPUPNET"),
            "start": (now - timedelta(hours=1)).isoformat(),
            "end": (now + timedelta(hours=1)).isoformat(),
        },
    )

    assert response.status_code == 201

    customer_id = make_customer(client, "200.00")

    inquiry = client.post(
        "/payments/inquiry",
        headers={
            "X-Role": "customer",
            "X-Actor-Id": str(customer_id),
        },
        json={
            "service_id": service_id(session, "TOPUPNET"),
            "fields": PHONE,
            "amount": "50.00",
        },
    )

    assert inquiry.json()["fee"] == "0.00"
    assert inquiry.json()["total"] == "50.00"
