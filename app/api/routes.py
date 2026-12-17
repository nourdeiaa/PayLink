"""All REST endpoints. Handlers stay thin: they parse input, call one service, shape the output."""

from datetime import date

from fastapi import APIRouter, Depends, Header, Query, Response
from sqlalchemy.orm import Session

from app.api import schemas as s
from app.api.deps import Actor, ensure_customer_access, get_actor, require
from app.core.errors import Forbidden, ValidationFailed
from app.db import get_session
from app.modules.catalog import service as catalog
from app.modules.config import service as config
from app.modules.events import service as events
from app.modules.fees import service as fees
from app.modules.notifications import service as notifications
from app.modules.payments import service as payments
from app.modules.reconciliation import service as reconciliation
from app.modules.reports import service as reports
from app.modules.retry import service as retry
from app.modules.support import service as support
from app.modules.wallet import service as wallet

router = APIRouter()

MESSAGES = {
    "PROCESSING": "Your payment is being processed. You will receive a notification when it is done.",
    "COMPLETED": "Payment completed successfully.",
    "FAILED": "Payment failed and your money was returned to your wallet.",
    "REJECTED": "Payment was rejected.",
}


def payment_out(p) -> s.PaymentOut:
    outcome = payments.outcome_of(p)
    message = MESSAGES[outcome]
    if p.failure_reason and outcome in ("FAILED", "REJECTED"):
        message = f"{message} Reason: {p.failure_reason}"
    return s.PaymentOut(reference=p.reference, status=p.status, outcome=outcome, message=message,
                        amount=p.amount, fee=p.fee, total=p.total, failure_reason=p.failure_reason,
                        created_at=p.created_at)


# =========================================================== accounts and wallet
@router.post("/customers", response_model=s.CustomerOut, status_code=201, tags=["Accounts and Wallet"])
def register_customer(body: s.RegisterIn, session: Session = Depends(get_session)):
    """FR-1: register with a BASIC verification level (daily limit 5,000 EGP)."""
    return wallet.register_customer(session, body.name, body.phone, body.password, email=body.email)


@router.get("/customers/{customer_id}", response_model=s.CustomerOut, tags=["Accounts and Wallet"])
def get_customer(customer_id: int, session: Session = Depends(get_session), actor: Actor = Depends(get_actor)):
    ensure_customer_access(actor, customer_id)
    return wallet.get_customer(session, customer_id)


@router.post("/admin/customers/{customer_id}/verification", response_model=s.CustomerOut,
             tags=["Accounts and Wallet"])
def upgrade_verification(customer_id: int, body: s.VerificationIn, session: Session = Depends(get_session),
                         actor: Actor = Depends(require("admin"))):
    """FR-2: an administrator upgrades a customer to VERIFIED (daily limit 30,000 EGP)."""
    return wallet.upgrade_verification(session, customer_id, actor.label, body.reason)


@router.post("/admin/agents", response_model=s.AgentOut, status_code=201, tags=["Accounts and Wallet"])
def create_agent(body: s.AgentIn, session: Session = Depends(get_session),
                 actor: Actor = Depends(require("admin"))):
    return wallet.create_agent(session, body.name, actor.label)


@router.get("/customers/{customer_id}/wallet", response_model=s.WalletOut, tags=["Accounts and Wallet"])
def customer_wallet(customer_id: int, session: Session = Depends(get_session),
                    actor: Actor = Depends(get_actor)):
    """FR-3: available and held balance, computed from the ledger."""
    ensure_customer_access(actor, customer_id)
    w = wallet.wallet_of_customer(session, customer_id)
    return s.WalletOut(wallet_id=w.id, currency=w.currency, **wallet.balances(session, w.id))


@router.get("/customers/{customer_id}/transactions", response_model=list[s.LedgerOut],
            tags=["Accounts and Wallet"])
def customer_transactions(customer_id: int, limit: int = Query(100, le=500),
                          session: Session = Depends(get_session), actor: Actor = Depends(get_actor)):
    ensure_customer_access(actor, customer_id)
    return wallet.history(session, wallet.wallet_of_customer(session, customer_id).id, limit)


@router.post("/customers/{customer_id}/topups", response_model=s.TopUpOut, status_code=201,
             tags=["Accounts and Wallet"])
def topup(customer_id: int, body: s.TopUpIn, session: Session = Depends(get_session),
          actor: Actor = Depends(get_actor)):
    """FR-4: simulated card top-up, or cash handed to an agent."""
    if actor.role == "customer":
        ensure_customer_access(actor, customer_id)
        if body.method == "AGENT_CASH":
            raise Forbidden("Cash top-ups are recorded by the agent")
    elif actor.role == "agent":
        if body.method != "AGENT_CASH" or body.agent_id != actor.id:
            raise Forbidden("An agent records cash top-ups under their own agent id")
    return wallet.topup(session, customer_id, body.amount, body.method, actor.label,
                        agent_id=body.agent_id, card_number=body.card_number)


@router.get("/agents/{agent_id}/wallet", response_model=s.WalletOut, tags=["Accounts and Wallet"])
def agent_wallet(agent_id: int, session: Session = Depends(get_session),
                 actor: Actor = Depends(require("agent", "admin"))):
    if actor.role == "agent" and actor.id != agent_id:
        raise Forbidden("You can only see your own wallet")
    w = wallet.wallet_of_agent(session, agent_id)
    return s.WalletOut(wallet_id=w.id, currency=w.currency, **wallet.balances(session, w.id))


# =========================================================== biller catalog
@router.get("/billers", response_model=list[s.BillerOut], tags=["Biller Catalog"])
def list_billers(session: Session = Depends(get_session)):
    """FR-7: active billers with the input fields each service needs."""
    return catalog.list_billers(session)


@router.get("/billers/{biller_id}/services", response_model=list[s.ServiceOut], tags=["Biller Catalog"])
def biller_services(biller_id: int, session: Session = Depends(get_session)):
    biller = catalog.get_biller(session, biller_id)
    return [x for x in biller.services if x.status == "ACTIVE"] if biller.status == "ACTIVE" else []


@router.post("/admin/billers", response_model=s.BillerOut, status_code=201, tags=["Biller Catalog"])
def create_biller(body: s.BillerIn, session: Session = Depends(get_session),
                  actor: Actor = Depends(require("admin"))):
    """FR-6: add a biller."""
    return catalog.create_biller(session, body.code, body.name, body.protocol, actor.label)


@router.patch("/admin/billers/{biller_id}", response_model=s.BillerOut, tags=["Biller Catalog"])
def update_biller(biller_id: int, body: s.BillerPatch, session: Session = Depends(get_session),
                  actor: Actor = Depends(require("admin"))):
    """FR-6: edit or disable a biller."""
    return catalog.update_biller(session, biller_id, actor.label, body.name, body.status)


@router.post("/admin/billers/{biller_id}/services", response_model=s.ServiceOut, status_code=201,
             tags=["Biller Catalog"])
def create_service(biller_id: int, body: s.ServiceIn, session: Session = Depends(get_session),
                   actor: Actor = Depends(require("admin"))):
    return catalog.create_service(session, biller_id, body.name, body.category, body.min_amount,
                                  body.max_amount, [f.model_dump() for f in body.fields], actor.label)


@router.patch("/admin/services/{service_id}", response_model=s.ServiceOut, tags=["Biller Catalog"])
def update_service(service_id: int, body: s.ServicePatch, session: Session = Depends(get_session),
                   actor: Actor = Depends(require("admin"))):
    return catalog.update_service(session, service_id, actor.label, body.name, body.min_amount,
                                  body.max_amount, body.status)


# =========================================================== payments
@router.post("/payments/inquiry", response_model=s.InquiryOut, tags=["Payment Processing"])
def bill_inquiry(body: s.InquiryIn, session: Session = Depends(get_session),
                 actor: Actor = Depends(require("customer", "agent"))):
    """FR-8: ask the biller what is owed; returns amount, fee and total before paying."""
    return payments.inquire(session, body.service_id, body.fields, body.amount)


def _pay(session, actor, body, idempotency_key, response, agent_id=None):
    payment, replayed = payments.pay(
        session, customer_id=body.customer_id, service_id=body.service_id, fields=body.fields,
        amount=body.amount, idempotency_key=idempotency_key or "", actor=actor.label, agent_id=agent_id)
    response.status_code = 200 if replayed else 201
    response.headers["Idempotent-Replay"] = "true" if replayed else "false"
    return payment_out(payment)


@router.post("/payments", response_model=s.PaymentOut, status_code=201, tags=["Payment Processing"])
def pay_bill(body: s.PaymentIn, response: Response, session: Session = Depends(get_session),
             actor: Actor = Depends(require("customer")),
             idempotency_key: str | None = Header(None, alias="Idempotency-Key")):
    """FR-9/FR-10: pay from the wallet. The same Idempotency-Key always returns the first result."""
    ensure_customer_access(actor, body.customer_id)
    return _pay(session, actor, body, idempotency_key, response)


@router.post("/agents/{agent_id}/payments", response_model=s.PaymentOut, status_code=201,
             tags=["Payment Processing"])
def agent_pay(agent_id: int, body: s.AgentPaymentIn, response: Response,
              session: Session = Depends(get_session), actor: Actor = Depends(require("agent")),
              idempotency_key: str | None = Header(None, alias="Idempotency-Key")):
    """FR-17: an agent pays on behalf of a customer and earns a commission on completion."""
    if actor.id != agent_id:
        raise Forbidden("An agent can only pay under their own agent id")
    return _pay(session, actor, body, idempotency_key, response, agent_id=agent_id)


@router.get("/payments/{reference}", response_model=s.PaymentOut, tags=["Payment Processing"])
def get_payment(reference: str, session: Session = Depends(get_session), actor: Actor = Depends(get_actor)):
    p = payments.get_by_reference(session, reference)
    if actor.role == "customer" and actor.id != p.customer_id:
        raise Forbidden("This payment belongs to another customer")
    return payment_out(p)


@router.post("/callbacks/topupnet", tags=["Biller Integration"])
def topupnet_callback(body: s.CallbackIn, session: Session = Depends(get_session)):
    """FR-14: asynchronous result from TopUpNet. A repeated callback is ignored and logged."""
    return payments.handle_callback(session, reference=body.reference, callback_id=body.callback_id,
                                    status=body.status, reason=body.reason)


@router.post("/admin/jobs/run", tags=["Operations"])
def run_jobs(session: Session = Depends(get_session), actor: Actor = Depends(require("admin"))):
    """Deliver pending events and run due retry jobs now (the worker does this every second)."""
    delivered = events.dispatch_pending(session)
    ran = retry.run_due(session)
    return {"events_delivered": delivered, "retry_jobs_run": ran}


# =========================================================== fees and configuration
@router.get("/admin/fee-rules", response_model=list[s.FeeRuleOut], tags=["Fees and Commissions"])
def list_fee_rules(session: Session = Depends(get_session), actor: Actor = Depends(require("admin"))):
    return fees.list_rules(session)


@router.post("/admin/fee-rules", response_model=s.FeeRuleOut, status_code=201, tags=["Fees and Commissions"])
def create_fee_rule(body: s.FeeRuleIn, session: Session = Depends(get_session),
                    actor: Actor = Depends(require("admin"))):
    """Configure the fee of a new service (needed when a biller is added)."""
    return fees.create_rule(session, body.service_id, body.fee_type, body.fee_value, actor.label,
                            body.reason, fee_value_high=body.fee_value_high, min_fee=body.min_fee,
                            tier_threshold=body.tier_threshold)


@router.put("/admin/fee-rules/{rule_id}", response_model=s.FeeRuleOut, tags=["Fees and Commissions"])
def update_fee_rule(rule_id: int, body: s.FeeRulePatch, session: Session = Depends(get_session),
                    actor: Actor = Depends(require("admin"))):
    """FR-24: change a fee without redeploying."""
    values = body.model_dump(exclude={"reason"}, exclude_none=True)
    return fees.update_rule(session, rule_id, actor.label, body.reason, **values)


@router.post("/admin/promotions", response_model=list[s.FeeRuleOut], status_code=201,
             tags=["Fees and Commissions"])
def create_promotion(body: s.PromotionIn, session: Session = Depends(get_session),
                     actor: Actor = Depends(require("admin"))):
    """Fee 0 for one biller between two dates."""
    return fees.create_promotion(session, body.biller_id, body.start, body.end, actor.label, body.reason)


@router.get("/admin/config", tags=["Operations"])
def get_config(session: Session = Depends(get_session), actor: Actor = Depends(require("admin"))):
    return config.all_values(session)


@router.put("/admin/config/{key}", tags=["Operations"])
def set_config(key: str, body: s.ConfigIn, session: Session = Depends(get_session),
               actor: Actor = Depends(require("admin"))):
    """FR-24: change limits, timeouts, retry delays ... effective on the next request."""
    return {key: config.set_value(session, key, body.value, actor=actor.label, reason=body.reason)}


# =========================================================== support
@router.get("/support/payments/{reference}", response_model=s.SupportPaymentOut, tags=["Support"])
def support_payment(reference: str, session: Session = Depends(get_session),
                    actor: Actor = Depends(require("support", "admin"))):
    """FR-20: a payment with its complete history, notifications, callbacks and refunds."""
    d = support.payment_detail(session, reference)
    p = d["payment"]
    return s.SupportPaymentOut(payment=payment_out(p), biller_code=p.biller_code, customer_id=p.customer_id,
                               agent_id=p.agent_id, history=d["history"], notifications=d["notifications"],
                               callbacks=d["callbacks"], refunds=d["refunds"])


@router.post("/support/accounts/{customer_id}/block", status_code=204, tags=["Support"])
def block_account(customer_id: int, body: s.ReasonIn, session: Session = Depends(get_session),
                  actor: Actor = Depends(require("support", "admin"))):
    """FR-21"""
    support.block_account(session, customer_id, actor.label, body.reason)
    return Response(status_code=204)


@router.post("/support/accounts/{customer_id}/unblock", status_code=204, tags=["Support"])
def unblock_account(customer_id: int, body: s.ReasonIn, session: Session = Depends(get_session),
                    actor: Actor = Depends(require("support", "admin"))):
    support.unblock_account(session, customer_id, actor.label, body.reason)
    return Response(status_code=204)


@router.post("/refunds", response_model=s.RefundOut, status_code=201, tags=["Support"])
def request_refund(body: s.RefundIn, session: Session = Depends(get_session),
                   actor: Actor = Depends(require("customer"))):
    """FR-27: a customer asks for a refund of a completed payment."""
    ensure_customer_access(actor, body.customer_id)
    return support.request_refund(session, body.payment_reference, body.customer_id, body.reason)


@router.post("/support/refunds/{refund_id}/approve", response_model=s.RefundOut, tags=["Support"])
def approve_refund(refund_id: int, body: s.ReasonIn, session: Session = Depends(get_session),
                   actor: Actor = Depends(require("support", "admin"))):
    return support.approve_refund(session, refund_id, actor.label, body.reason)


@router.post("/support/refunds/{refund_id}/reject", response_model=s.RefundOut, tags=["Support"])
def reject_refund(refund_id: int, body: s.ReasonIn, session: Session = Depends(get_session),
                  actor: Actor = Depends(require("support", "admin"))):
    return support.reject_refund(session, refund_id, actor.label, body.reason)


@router.get("/notifications", response_model=list[s.NotificationOut], tags=["Notifications"])
def list_notifications(payment_reference: str, session: Session = Depends(get_session),
                       actor: Actor = Depends(require("support", "admin", "customer"))):
    p = payments.get_by_reference(session, payment_reference)
    if actor.role == "customer" and actor.id != p.customer_id:
        raise Forbidden("This payment belongs to another customer")
    return notifications.list_for_payment(session, p.id)


# =========================================================== reconciliation and reports
@router.post("/reconciliation/settlements", response_model=s.SettlementFileOut, status_code=201,
             tags=["Reconciliation"])
def upload_settlement(body: s.SettlementIn, session: Session = Depends(get_session),
                      actor: Actor = Depends(require("admin"))):
    """FR-26: upload a biller's settlement file (CSV: reference,amount). Processing is event-driven."""
    return reconciliation.upload(session, body.biller_id, body.settlement_date, body.csv, actor.label)


@router.get("/reconciliation/reports", response_model=list[s.ReconciliationReportOut],
            tags=["Reconciliation"])
def reconciliation_report(date_: date = Query(alias="date"), biller_id: int | None = None,
                          session: Session = Depends(get_session),
                          actor: Actor = Depends(require("admin", "support"))):
    if date_ is None:
        raise ValidationFailed("date is required")
    return reconciliation.report(session, date_, biller_id)


@router.get("/admin/reports/daily", response_model=s.DailyReportOut, tags=["Reports"])
def daily_report(day: date | None = Query(None, alias="date"), session: Session = Depends(get_session),
                 actor: Actor = Depends(require("admin"))):
    """FR-28: totals, fees earned, commissions paid and failures per biller."""
    return reports.daily(session, day)
