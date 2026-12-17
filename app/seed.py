"""Initial catalog (billers, services, input fields, fee rules).

    python -m app.seed           catalog only (idempotent)
    python -m app.seed --demo    plus a demo customer (funded), a demo agent and an admin note
"""

import argparse
from decimal import Decimal

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.db import new_session
from app.modules.catalog.models import Biller, Service, ServiceField
from app.modules.fees.models import FeeRule
from app.modules.wallet import service as wallet

CATALOG = [
    {
        "code": "ELECTROCO", "name": "ElectroCo", "protocol": "REST/JSON", "status": "ACTIVE",
        "services": [{"name": "Electricity bill", "category": "ELECTRICITY",
                      "fields": [("meter_number", "Meter number")],
                      "fee": dict(fee_type="FIXED", fee_value=Decimal("2.50"))}],
    },
    {
        "code": "AQUACO", "name": "AquaCo", "protocol": "XML/HTTP", "status": "ACTIVE",
        "services": [{"name": "Water bill", "category": "WATER",
                      "fields": [("account_number", "Account number")],
                      "fee": dict(fee_type="FIXED", fee_value=Decimal("2.50"))}],
    },
    {
        "code": "TOPUPNET", "name": "TopUpNet", "protocol": "REST/JSON async", "status": "ACTIVE",
        "services": [{"name": "Mobile top-up", "category": "MOBILE",
                      "fields": [("phone_number", "Phone number")],
                      "fee": dict(fee_type="PERCENT", fee_value=Decimal("0.0150"), min_fee=Decimal("1.00"))}],
    },
    {   # NetCo (daily batch file) is optional in the brief: catalogued but disabled.
        "code": "NETCO", "name": "NetCo", "protocol": "CSV batch", "status": "DISABLED",
        "services": [{"name": "Internet bill", "category": "INTERNET",
                      "fields": [("subscriber_id", "Subscriber id")],
                      "fee": dict(fee_type="TIERED", fee_value=Decimal("2.00"),
                                  fee_value_high=Decimal("4.00"), tier_threshold=Decimal("200.00"))}],
    },
]


def seed_catalog(session: Session) -> None:
    for entry in CATALOG:
        if session.execute(select(Biller).where(Biller.code == entry["code"])).scalar_one_or_none():
            continue
        biller = Biller(code=entry["code"], name=entry["name"], protocol=entry["protocol"],
                        status=entry["status"])
        session.add(biller)
        session.flush()
        for svc in entry["services"]:
            service = Service(biller_id=biller.id, name=svc["name"], category=svc["category"])
            session.add(service)
            session.flush()
            for name, label in svc["fields"]:
                session.add(ServiceField(service_id=service.id, field_name=name, label=label))
            session.add(FeeRule(service_id=service.id, **svc["fee"]))
    wallet.system_wallet(session, "FEES")
    wallet.system_wallet(session, "CLEARING")
    session.commit()


def seed_demo(session: Session) -> dict:
    from app.modules.wallet.models import Agent, Customer

    customer = session.execute(select(Customer).where(Customer.phone == "01000000001")).scalar_one_or_none()
    if customer is None:
        customer = wallet.register_customer(session, "Sara Demo", "01000000001", "demo123", "system:seed")
        wallet.topup(session, customer.id, Decimal("5000.00"), "CARD", "system:seed", card_number="4111111111111111")
    agent = session.execute(select(Agent).where(Agent.name == "Demo Agent")).scalar_one_or_none()
    if agent is None:
        agent = wallet.create_agent(session, "Demo Agent", "system:seed")
    return {"customer_id": customer.id, "agent_id": agent.id}


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--demo", action="store_true")
    args = parser.parse_args()
    session = new_session()
    try:
        seed_catalog(session)
        if args.demo:
            print(seed_demo(session))
    finally:
        session.close()


if __name__ == "__main__":
    main()
