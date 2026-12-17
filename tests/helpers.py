from decimal import Decimal
from itertools import count

from sqlalchemy import select

from app.core.errors import InsufficientFunds
from app.db import new_session
from app.modules.catalog.models import Service
from app.modules.payments.models import Payment
from app.modules.wallet import service as wallet_service

ADMIN = {"X-Role": "admin", "X-Actor-Id": "admin"}


def customer_headers(customer_id):
    return {"X-Role": "customer", "X-Actor-Id": str(customer_id)}


def make_customer(client, initial_balance):
    response = client.post(
        "/customers",
        json={"name": "Test Customer", "phone": f"0101{next(make_customer.counter):08d}", "password": "secret1"},
    )
    assert response.status_code == 201
    customer_id = response.json()["id"]
    if initial_balance is not None:
        topup = client.post(
            f"/customers/{customer_id}/topups",
            headers=customer_headers(customer_id),
            json={"amount": str(initial_balance), "method": "CARD", "card_number": "4111111111111111"},
        )
        assert topup.status_code == 201
    return customer_id


make_customer.counter = count(1)


def make_agent(client):
    response = client.post("/agents", json={"name": "Test Agent"}, headers=ADMIN)
    assert response.status_code == 201
    return response.json()["id"]


def wallet(client, customer_id):
    response = client.get(f"/customers/{customer_id}/wallet", headers=customer_headers(customer_id))
    assert response.status_code == 200
    data = response.json()
    return {
        "available": Decimal(data["available"]),
        "held": Decimal(data["held"]),
    }


ELECTRO = "ELECTRO"


def service_id(session, code):
    service = session.execute(select(Service).where(Service.code == code)).scalar_one_or_none()
    if service is None:
        service = Service(code=code, name=code, callback_url="http://callback.invalid")
        session.add(service)
        session.commit()
    return service.id


def pay(client, customer_id, billed_service_id, biller_code, amount):
    del biller_code
    session = new_session()
    try:
        wallet_row = wallet_service.wallet_of_customer(session, customer_id)
        payment = Payment(
            reference=f"P-{customer_id}-{next(pay.counter)}",
            customer_id=customer_id,
            service_id=billed_service_id,
            idempotency_key=f"k-{customer_id}-{next(pay.counter)}",
            request_hash="h",
            biller_code="X",
            amount=Decimal(amount),
            status="INITIATED",
        )
        session.add(payment)
        session.flush()
        try:
            wallet_service.lock_wallet(session, wallet_row.id)
            wallet_service.hold(session, wallet_row.id, Decimal(amount), payment.id, f"customer:{customer_id}")
            session.commit()
        except InsufficientFunds:
            session.rollback()
    finally:
        session.close()


pay.counter = count(1)
