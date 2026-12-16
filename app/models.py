"""Imports every ORM model so that Base.metadata knows all tables (used by Alembic and tests)."""

from app.db import Base
from app.modules.audit.models import AuditLog
from app.modules.catalog.models import Biller, Service, ServiceField
from app.modules.config.models import SystemConfig
from app.modules.events.models import EventOutbox
from app.modules.fees.models import Commission, FeeRule
from app.modules.notifications.models import Notification
from app.modules.payments.models import BillerCallback, Payment, PaymentEvent
from app.modules.reconciliation.models import (
    ReconciliationDifference,
    SettlementFile,
    SettlementRecord,
)
from app.modules.retry.models import RetryJob
from app.modules.support.models import RefundRequest
from app.modules.wallet.models import Agent, Customer, Hold, LedgerEntry, TopUp, Wallet

__all__ = [
    "Base", "AuditLog", "Biller", "Service", "ServiceField", "SystemConfig", "EventOutbox",
    "Commission", "FeeRule", "Notification", "BillerCallback", "Payment", "PaymentEvent",
    "ReconciliationDifference", "SettlementFile", "SettlementRecord", "RetryJob",
    "RefundRequest", "Agent", "Customer", "Hold", "LedgerEntry", "TopUp", "Wallet",
]
