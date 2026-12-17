from datetime import date, datetime
from decimal import Decimal

from pydantic import BaseModel, ConfigDict, Field


class ORM(BaseModel):
    model_config = ConfigDict(from_attributes=True)


# ---- accounts and wallet
class RegisterIn(BaseModel):
    name: str
    phone: str
    password: str
    email: str | None = None


class CustomerOut(ORM):
    id: int
    name: str
    phone: str
    email: str | None = None
    verification_level: str
    status: str
    blocked_until: datetime | None = None


class VerificationIn(BaseModel):
    reason: str = "Documents verified"


class AgentIn(BaseModel):
    name: str


class AgentOut(ORM):
    id: int
    name: str
    status: str


class WalletOut(BaseModel):
    wallet_id: int
    currency: str = "EGP"
    available: Decimal
    held: Decimal


class LedgerOut(ORM):
    id: int
    bucket: str
    amount: Decimal
    entry_type: str
    payment_id: int | None
    reason: str
    created_at: datetime


class TopUpIn(BaseModel):
    amount: Decimal
    method: str = Field(description="CARD or AGENT_CASH")
    card_number: str | None = None
    agent_id: int | None = None


class TopUpOut(ORM):
    id: int
    amount: Decimal
    payment_method: str
    status: str


# ---- catalog
class FieldIn(BaseModel):
    field_name: str
    label: str | None = None
    is_required: bool = True


class FieldOut(ORM):
    field_name: str
    label: str
    is_required: bool


class ServiceOut(ORM):
    id: int
    name: str
    category: str
    min_amount: Decimal
    max_amount: Decimal
    status: str
    fields: list[FieldOut]


class BillerOut(ORM):
    id: int
    code: str
    name: str
    protocol: str
    status: str
    services: list[ServiceOut] = []


class BillerIn(BaseModel):
    code: str
    name: str
    protocol: str = "REST/JSON"


class BillerPatch(BaseModel):
    name: str | None = None
    status: str | None = None


class ServiceIn(BaseModel):
    name: str
    category: str
    min_amount: Decimal = Decimal("5.00")
    max_amount: Decimal = Decimal("10000.00")
    fields: list[FieldIn] = []


class ServicePatch(BaseModel):
    name: str | None = None
    min_amount: Decimal | None = None
    max_amount: Decimal | None = None
    status: str | None = None


# ---- payments
class InquiryIn(BaseModel):
    service_id: int
    fields: dict[str, str]
    amount: Decimal | None = None


class InquiryOut(BaseModel):
    service_id: int
    amount: Decimal
    fee: Decimal
    total: Decimal
    description: str = ""


class PaymentIn(BaseModel):
    customer_id: int
    service_id: int
    fields: dict[str, str]
    amount: Decimal


class AgentPaymentIn(PaymentIn):
    pass


class PaymentOut(BaseModel):
    reference: str
    status: str
    outcome: str = Field(description="PROCESSING | COMPLETED | FAILED | REJECTED")
    message: str
    amount: Decimal
    fee: Decimal
    total: Decimal
    failure_reason: str | None = None
    created_at: datetime


class PaymentEventOut(ORM):
    from_status: str | None
    to_status: str
    reason: str
    created_at: datetime


class CallbackIn(BaseModel):
    reference: str
    callback_id: str = ""
    status: str
    reason: str = ""


# ---- fees and config
class FeeRuleOut(ORM):
    id: int
    service_id: int
    fee_type: str
    fee_value: Decimal
    fee_value_high: Decimal | None
    min_fee: Decimal | None
    tier_threshold: Decimal | None
    is_promotion: bool
    start_date: datetime | None
    end_date: datetime | None


class FeeRuleIn(BaseModel):
    service_id: int
    fee_type: str = Field(description="FIXED, PERCENT or TIERED")
    fee_value: Decimal
    fee_value_high: Decimal | None = None
    min_fee: Decimal | None = None
    tier_threshold: Decimal | None = None
    reason: str = "New fee rule"


class FeeRulePatch(BaseModel):
    fee_value: Decimal | None = None
    fee_value_high: Decimal | None = None
    min_fee: Decimal | None = None
    tier_threshold: Decimal | None = None
    reason: str = "Fee change"


class PromotionIn(BaseModel):
    biller_id: int
    start: datetime
    end: datetime
    reason: str = "Promotion"


class ConfigIn(BaseModel):
    value: str
    reason: str = "Configuration change"


# ---- support, refunds, reconciliation, reports
class ReasonIn(BaseModel):
    reason: str = "Support action"


class RefundIn(BaseModel):
    customer_id: int
    payment_reference: str
    reason: str


class RefundOut(ORM):
    id: int
    payment_id: int
    customer_id: int
    reason: str
    status: str
    decision_note: str | None
    requested_at: datetime


class NotificationOut(ORM):
    id: int
    payment_id: int
    channel: str
    template: str
    message: str
    status: str
    retry_count: int
    last_error: str | None


class CallbackLogOut(ORM):
    biller_reference: str
    callback_key: str
    result: str
    is_duplicate: bool
    received_at: datetime


class SupportPaymentOut(BaseModel):
    payment: PaymentOut
    biller_code: str
    customer_id: int
    agent_id: int | None
    history: list[PaymentEventOut]
    notifications: list[NotificationOut]
    callbacks: list[CallbackLogOut]
    refunds: list[RefundOut]


class SettlementIn(BaseModel):
    biller_id: int
    settlement_date: date
    csv: str


class DifferenceOut(ORM):
    reference: str
    kind: str
    details: str
    status: str
    payment_id: int | None


class SettlementFileOut(ORM):
    id: int
    biller_id: int
    settlement_date: date
    status: str
    error: str | None


class ReconciliationReportOut(BaseModel):
    file: SettlementFileOut
    differences: list[DifferenceOut]


class DailyReportOut(BaseModel):
    date: date
    completed_payments: int
    total_amount: Decimal
    fees_earned: Decimal
    commissions_paid: Decimal
    failures_per_biller: dict[str, int]
    payments_by_status: dict[str, int]
