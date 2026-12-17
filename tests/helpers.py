import itertools
import uuid
from decimal import Decimal

from sqlalchemy import select

from app.modules.catalog.models import Biller, Service

ADMIN = {"X-Role": "admin", "X-Actor-Id": "1"}
SUPPORT = {"X-Role": "support", "X-Actor-Id": "7"}
_phones = itertools.count(1_000_000_000)


def customer_headers(customer_id: int) -> dict:
    return {"X-Role": "customer", "X-Actor-Id": str(customer_id)}


def agent_headers(agent_id: int) -> dict:
    return {"X-Role": "agent", "X-Actor-Id": str(agent_id)}


def service_id(session, biller_code: str) -> int:
    return session.execute(
        select(Service.id).join(Biller).where(Biller.code == biller_code)
    ).scalar_one()


def biller_id(session, biller_code: str) -> int:
    return session.execute(select(Biller.id).where(Biller.code == biller_code)).scalar_one()


def make_customer(client, balance: str | None = "1000.00", verified: bool = False) -> int:
    r = client.post("/customers", json={"name": "Test User", "phone": f"0{next(_phones)}",
                                        "password": "secret1"})
    assert r.status_code == 201, r.text
    cid = r.json()["id"]
    if balance:
        t = client.post(f"/customers/{cid}/topups", headers=customer_headers(cid),
                        json={"amount": balance, "method": "CARD", "card_number": "4111111111111111"})
        assert t.status_code == 201, t.text
    if verified:
        client.post(f"/admin/customers/{cid}/verification", headers=ADMIN, json={})
    return cid


def make_agent(client) -> int:
    r = client.post("/admin/agents", headers=ADMIN, json={"name": "Agent Test"})
    assert r.status_code == 201, r.text
    return r.json()["id"]


def wallet(client, cid: int) -> dict:
    r = client.get(f"/customers/{cid}/wallet", headers=customer_headers(cid))
    assert r.status_code == 200, r.text
    return {k: Decimal(v) if k in ("available", "held") else v for k, v in r.json().items()}


def pay(client, cid: int, service: int, fields: dict, amount: str, key: str | None = None):
    return client.post("/payments", headers={**customer_headers(cid), "Idempotency-Key": key or uuid.uuid4().hex},
                       json={"customer_id": cid, "service_id": service, "fields": fields, "amount": amount})


ELECTRO = {"meter_number": "123456"}
AQUA = {"account_number": "778899"}
PHONE = {"phone_number": "01012345678"}
