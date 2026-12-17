
"""Database models for fees and agent commissions."""

from datetime import datetime
from decimal import Decimal

from sqlalchemy import Boolean, DateTime, ForeignKey, Numeric, String
from sqlalchemy.orm import Mapped, mapped_column

from app.core.clock import utcnow
from app.db import Base


class FeeRule(Base):
    """Fee configuration for a service.

    Fee types:
        FIXED:   fee_value represents a fixed amount.
        PERCENT: fee_value represents a fraction; min_fee is the minimum.
        TIERED:  fee_value applies up to tier_threshold;
                 fee_value_high applies above it.

    Promotions are separate rules with a date window and zero fees.
    """

    __tablename__ = "fee_rules"

    id: Mapped[int] = mapped_column(primary_key=True)
    service_id: Mapped[int] = mapped_column(
        ForeignKey("services.id"),
        index=True,
    )

    fee_type: Mapped[str] = mapped_column(String(10))
    fee_value: Mapped[Decimal] = mapped_column(Numeric(10, 4))

    fee_value_high: Mapped[Decimal | None] = mapped_column(
        Numeric(10, 4),
        nullable=True,
    )

    min_fee: Mapped[Decimal | None] = mapped_column(
        Numeric(10, 2),
        nullable=True,
    )

    tier_threshold: Mapped[Decimal | None] = mapped_column(
        Numeric(14, 2),
        nullable=True,
    )

    is_promotion: Mapped[bool] = mapped_column(
        Boolean,
        default=False,
    )

    start_date: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True),
        nullable=True,
    )

    end_date: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True),
        nullable=True,
    )


class Commission(Base):
    """Records an agent's commission for a completed payment."""

    __tablename__ = "commissions"

    id: Mapped[int] = mapped_column(primary_key=True)

    payment_id: Mapped[int] = mapped_column(
        ForeignKey("payments.id"),
        unique=True,
    )

    agent_id: Mapped[int] = mapped_column(
        ForeignKey("agents.id")
    )

    amount: Mapped[Decimal] = mapped_column(Numeric(14, 2))

    status: Mapped[str] = mapped_column(
        String(10),
        default="CREDITED",
    )

    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        default=utcnow,
    )
