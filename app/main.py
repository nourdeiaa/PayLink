from decimal import Decimal

from fastapi import FastAPI, Request
from fastapi.responses import JSONResponse

from app.core.errors import DomainError, Forbidden
from app.db import new_session
from app.modules.wallet import service as wallet_service

app = FastAPI(title="PayLink API")


@app.exception_handler(DomainError)
async def domain_error_handler(_request: Request, exc: DomainError):
    return JSONResponse(status_code=exc.status_code, content={"detail": exc.message, "code": exc.code})


@app.get("/")
def home():
    return {"message": "PayLink application is running"}


@app.get("/health")
def health():
    return {"status": "healthy"}


@app.post("/customers", status_code=201)
def register_customer(body: dict):
    session = new_session()
    try:
        customer = wallet_service.register_customer(
            session,
            name=body["name"],
            phone=body["phone"],
            password=body["password"],
            email=body.get("email"),
        )
        return {
            "id": customer.id,
            "verification_level": customer.verification_level,
            "status": customer.status,
        }
    finally:
        session.close()


@app.post("/agents", status_code=201)
def create_agent(body: dict, request: Request):
    if request.headers.get("X-Role") != "admin":
        raise Forbidden("Admin role required")
    session = new_session()
    try:
        agent = wallet_service.create_agent(session, body["name"], "admin")
        return {"id": agent.id, "name": agent.name, "status": agent.status}
    finally:
        session.close()


@app.post("/admin/customers/{customer_id}/verification")
def upgrade_verification(customer_id: int, body: dict, request: Request):
    if request.headers.get("X-Role") != "admin":
        raise Forbidden("Admin role required")
    session = new_session()
    try:
        customer = wallet_service.upgrade_verification(
            session,
            customer_id,
            actor="admin",
            reason=body.get("reason", "Verification checked"),
        )
        return {"id": customer.id, "verification_level": customer.verification_level}
    finally:
        session.close()


@app.get("/customers/{customer_id}/wallet")
def get_wallet(customer_id: int, request: Request):
    if request.headers.get("X-Role") != "customer" or request.headers.get("X-Actor-Id") != str(customer_id):
        raise Forbidden("You can only read your own wallet")
    session = new_session()
    try:
        wallet = wallet_service.wallet_of_customer(session, customer_id)
        balances = wallet_service.balances(session, wallet.id)
        return {"available": str(balances["available"]), "held": str(balances["held"])}
    finally:
        session.close()


@app.post("/customers/{customer_id}/topups", status_code=201)
def topup(customer_id: int, body: dict, request: Request):
    role = request.headers.get("X-Role")
    actor_id = request.headers.get("X-Actor-Id")
    method = body["method"]
    if role == "customer" and actor_id != str(customer_id):
        raise Forbidden("You can only top up your own wallet")
    if method == "AGENT_CASH" and role != "agent":
        raise Forbidden("Only an agent can perform an agent cash top-up")
    session = new_session()
    try:
        row = wallet_service.topup(
            session,
            customer_id,
            Decimal(body["amount"]),
            method,
            actor=f"{role}:{actor_id}",
            agent_id=int(body["agent_id"]) if body.get("agent_id") is not None else None,
            card_number=body.get("card_number"),
        )
        return {"id": row.id, "status": row.status}
    finally:
        session.close()


@app.get("/customers/{customer_id}/transactions")
def transactions(customer_id: int, request: Request):
    if request.headers.get("X-Role") != "customer" or request.headers.get("X-Actor-Id") != str(customer_id):
        raise Forbidden("You can only read your own transactions")
    session = new_session()
    try:
        wallet = wallet_service.wallet_of_customer(session, customer_id)
        entries = wallet_service.history(session, wallet.id)
        return [{"entry_type": entry.entry_type, "amount": str(entry.amount)} for entry in entries]
    finally:
        session.close()