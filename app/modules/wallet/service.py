"""Accounts and wallet: customers, agents, ledger, holds, top-ups.

Rules (brief section 2.3):
  * a balance is the SUM of ledger entries, never a stored number
  * a hold moves money AVAILABLE -> HELD; capture spends it, release gives it back
  * every ledger entry writes an audit row in the same transaction (NFR-5)
"""

import hashlib
import hmac
import os
import re
from decimal import Decimal

from sqlalchemy import func, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.config import settings
from app.core.errors import Conflict, InsufficientFunds, NotFound, ValidationFailed
from app.core.money import ZERO, money
from app.modules.audit import service as audit
from app.modules.wallet.models import Agent, Customer, Hold, LedgerEntry, TopUp, Wallet

AVAILABLE = "AVAILABLE"
HELD = "HELD"
PHONE_RE = re.compile(r"^\+?\d{8,15}$")
DECLINED_TEST_CARD = "4000000000000002"


# ------------------------------------------------------------------ ledger primitives
def post_entry(
    session: Session, wallet_id: int, bucket: str, amount: Decimal, entry_type: str,
    reason: str, actor: str, payment_id: int | None = None,
) -> LedgerEntry:
    entry = LedgerEntry(
        wallet_id=wallet_id, bucket=bucket, amount=money(amount), entry_type=entry_type,
        reason=reason, payment_id=payment_id,
    )
    session.add(entry)
    audit.record(
        session, actor=actor, action=f"LEDGER_{entry_type}", reason=reason, wallet_id=wallet_id,
        payment_id=payment_id, amount=money(amount), details={"bucket": bucket},
    )
    return entry


def _sum(session: Session, wallet_id: int, bucket: str) -> Decimal:
    total = session.execute(
        select(func.coalesce(func.sum(LedgerEntry.amount), 0)).where(
            LedgerEntry.wallet_id == wallet_id, LedgerEntry.bucket == bucket
        )
    ).scalar_one()
    return money(total)


def balances(session: Session, wallet_id: int) -> dict[str, Decimal]:
    return {"available": _sum(session, wallet_id, AVAILABLE), "held": _sum(session, wallet_id, HELD)}


def lock_wallet(session: Session, wallet_id: int) -> Wallet:
    """Row lock: two payments from one wallet are processed one after the other."""
    wallet = session.execute(
        select(Wallet).where(Wallet.id == wallet_id).with_for_update()
    ).scalar_one_or_none()
    if wallet is None:
        raise NotFound(f"Wallet {wallet_id} not found")
    return wallet


# ------------------------------------------------------------------ holds
def hold(session: Session, wallet_id: int, amount: Decimal, payment_id: int, actor: str) -> Hold:
    """Reserve funds. Caller must have called lock_wallet() in the same transaction."""
    amount = money(amount)
    if _sum(session, wallet_id, AVAILABLE) < amount:
        raise InsufficientFunds("Insufficient funds in the wallet")
    post_entry(session, wallet_id, AVAILABLE, -amount, "HOLD", "Funds held for payment", actor, payment_id)
    post_entry(session, wallet_id, HELD, amount, "HOLD", "Funds held for payment", actor, payment_id)
    row = Hold(payment_id=payment_id, wallet_id=wallet_id, amount=amount)
    session.add(row)
    session.flush()
    return row


def _active_hold(session: Session, payment_id: int) -> Hold:
    row = session.execute(
        select(Hold).where(Hold.payment_id == payment_id).with_for_update()
    ).scalar_one_or_none()
    if row is None:
        raise NotFound(f"No hold for payment {payment_id}")
    if row.status != "ACTIVE":
        raise Conflict(f"Hold for payment {payment_id} is already {row.status}")
    return row


def capture_hold(session: Session, payment_id: int, actor: str) -> Decimal:
    """Turn the hold into a final charge: the held money leaves the wallet."""
    row = _active_hold(session, payment_id)
    post_entry(session, row.wallet_id, HELD, -row.amount, "CAPTURE", "Payment completed", actor, payment_id)
    row.status = "CAPTURED"
    return row.amount


def release_hold(session: Session, payment_id: int, actor: str, reason: str) -> Decimal:
    """Give held money back to the available balance."""
    row = _active_hold(session, payment_id)
    post_entry(session, row.wallet_id, HELD, -row.amount, "RELEASE", reason, actor, payment_id)
    post_entry(session, row.wallet_id, AVAILABLE, row.amount, "RELEASE", reason, actor, payment_id)
    row.status = "RELEASED"
    return row.amount


def credit(
    session: Session, wallet_id: int, amount: Decimal, entry_type: str, reason: str, actor: str,
    payment_id: int | None = None,
) -> LedgerEntry:
    return post_entry(session, wallet_id, AVAILABLE, money(amount), entry_type, reason, actor, payment_id)


def debit_system(
    session: Session, wallet_id: int, amount: Decimal, entry_type: str, reason: str, actor: str,
    payment_id: int | None = None,
) -> LedgerEntry:
    """Debit for SYSTEM wallets only (they may go negative: they represent PayLink's books)."""
    wallet = session.get(Wallet, wallet_id)
    if wallet is None or wallet.owner_type != "SYSTEM":
        raise ValidationFailed("debit_system is only allowed on system wallets")
    return post_entry(session, wallet_id, AVAILABLE, -money(amount), entry_type, reason, actor, payment_id)


def system_wallet(session: Session, name: str) -> Wallet:
    """PayLink's own books (FEES, CLEARING). Created on first use, safe under concurrency."""
    wallet = session.execute(select(Wallet).where(Wallet.name == name)).scalar_one_or_none()
    if wallet is None:
        try:
            with session.begin_nested():
                wallet = Wallet(owner_type="SYSTEM", name=name)
                session.add(wallet)
                session.flush()
        except IntegrityError:
            wallet = session.execute(select(Wallet).where(Wallet.name == name)).scalar_one()
    return wallet


# ------------------------------------------------------------------ customers and agents
def _hash_password(password: str) -> str:
    salt = os.urandom(16)
    digest = hashlib.pbkdf2_hmac("sha256", password.encode(), salt, settings.password_iterations)
    return f"{settings.password_iterations}${salt.hex()}${digest.hex()}"


def verify_password(password: str, stored: str) -> bool:
    iterations, salt, digest = stored.split("$")
    check = hashlib.pbkdf2_hmac("sha256", password.encode(), bytes.fromhex(salt), int(iterations))
    return hmac.compare_digest(check.hex(), digest)


def register_customer(
    session: Session,
    name: str,
    phone: str,
    password: str,
    actor: str = "anonymous",
    email: str | None = None,
) -> Customer:
    if not name.strip():
        raise ValidationFailed("Name is required")
    if not PHONE_RE.match(phone):
        raise ValidationFailed("Phone number must contain 8 to 15 digits")
    if len(password) < 6:
        raise ValidationFailed("Password must be at least 6 characters")
    if email is not None and (
        not email.strip()
        or len(email) > 254
        or not re.fullmatch(r"[^@\s]+@[^@\s]+\.[^@\s]+", email.strip())
    ):
        raise ValidationFailed("Email address must be a valid address of at most 254 characters")
    customer = Customer(name=name.strip(), phone=phone, email=email.strip().lower() if email else None,
                        password_hash=_hash_password(password))
    session.add(customer)
    try:
        session.flush()
    except IntegrityError:
        session.rollback()
        raise Conflict("A customer with this phone number or email address already exists") from None
    session.add(Wallet(owner_type="CUSTOMER", customer_id=customer.id))
    audit.record(session, actor=actor, action="CUSTOMER_REGISTERED", reason="Self registration",
                 details={"customer_id": customer.id})
    session.commit()
    return customer


def create_agent(session: Session, name: str, actor: str) -> Agent:
    agent = Agent(name=name)
    session.add(agent)
    session.flush()
    session.add(Wallet(owner_type="AGENT", agent_id=agent.id))
    audit.record(session, actor=actor, action="AGENT_CREATED", reason="Agent onboarding",
                 details={"agent_id": agent.id})
    session.commit()
    return agent


def get_customer(session: Session, customer_id: int) -> Customer:
    customer = session.get(Customer, customer_id)
    if customer is None:
        raise NotFound(f"Customer {customer_id} not found")
    return customer


def get_agent(session: Session, agent_id: int) -> Agent:
    agent = session.get(Agent, agent_id)
    if agent is None:
        raise NotFound(f"Agent {agent_id} not found")
    return agent


def wallet_of_customer(session: Session, customer_id: int) -> Wallet:
    wallet = session.execute(select(Wallet).where(Wallet.customer_id == customer_id)).scalar_one_or_none()
    if wallet is None:
        raise NotFound(f"Customer {customer_id} has no wallet")
    return wallet


def wallet_of_agent(session: Session, agent_id: int) -> Wallet:
    wallet = session.execute(select(Wallet).where(Wallet.agent_id == agent_id)).scalar_one_or_none()
    if wallet is None:
        raise NotFound(f"Agent {agent_id} has no wallet")
    return wallet


def upgrade_verification(session: Session, customer_id: int, actor: str, reason: str) -> Customer:
    customer = get_customer(session, customer_id)
    if customer.verification_level == "VERIFIED":
        raise Conflict("Customer is already verified")
    customer.verification_level = "VERIFIED"
    audit.record(session, actor=actor, action="VERIFICATION_UPGRADED", reason=reason,
                 details={"customer_id": customer_id})
    session.commit()
    return customer


# ------------------------------------------------------------------ top-up and history
def topup(
    session: Session, customer_id: int, amount: Decimal, method: str, actor: str,
    agent_id: int | None = None, card_number: str | None = None,
) -> TopUp:
    amount = money(amount)
    if amount <= ZERO:
        raise ValidationFailed("Top-up amount must be positive")
    if method not in ("CARD", "AGENT_CASH"):
        raise ValidationFailed("Method must be CARD or AGENT_CASH")
    wallet = wallet_of_customer(session, customer_id)
    if method == "AGENT_CASH":
        if agent_id is None:
            raise ValidationFailed("agent_id is required for an agent cash top-up")
        get_agent(session, agent_id)
    if method == "CARD" and (not card_number or card_number == DECLINED_TEST_CARD):
        session.add(TopUp(wallet_id=wallet.id, amount=amount, payment_method=method, status="DECLINED"))
        session.commit()
        raise ValidationFailed("The card was declined")
    row = TopUp(wallet_id=wallet.id, agent_id=agent_id, amount=amount, payment_method=method, status="SUCCESS")
    session.add(row)
    session.flush()
    credit(session, wallet.id, amount, "TOPUP", f"Top-up by {method}", actor)
    session.commit()
    return row


def history(session: Session, wallet_id: int, limit: int = 100) -> list[LedgerEntry]:
    return list(
        session.execute(
            select(LedgerEntry).where(LedgerEntry.wallet_id == wallet_id)
            .order_by(LedgerEntry.id.desc()).limit(limit)
        ).scalars()
    )
