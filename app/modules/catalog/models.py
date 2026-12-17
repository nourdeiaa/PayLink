from __future__ import annotations

from decimal import Decimal

from sqlalchemy import Boolean, ForeignKey, Numeric, String
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.db import Base


class Biller(Base):
    __tablename__ = "billers"

    id: Mapped[int] = mapped_column(primary_key=True)
    code: Mapped[str] = mapped_column(String(20), unique=True)  # ELECTROCO, AQUACO, ...
    name: Mapped[str] = mapped_column(String(80))
    protocol: Mapped[str] = mapped_column(String(40))
    status: Mapped[str] = mapped_column(String(10), default="ACTIVE")  # ACTIVE | DISABLED

    services: Mapped[list[Service]] = relationship(back_populates="biller")


class Service(Base):
    __tablename__ = "services"

    id: Mapped[int] = mapped_column(primary_key=True)
    biller_id: Mapped[int] = mapped_column(ForeignKey("billers.id"))
    name: Mapped[str] = mapped_column(String(80))
    category: Mapped[str] = mapped_column(String(20))  # ELECTRICITY, WATER, MOBILE, INTERNET
    min_amount: Mapped[Decimal] = mapped_column(Numeric(14, 2), default=Decimal("5.00"))
    max_amount: Mapped[Decimal] = mapped_column(Numeric(14, 2), default=Decimal("10000.00"))
    status: Mapped[str] = mapped_column(String(10), default="ACTIVE")

    biller: Mapped[Biller] = relationship(back_populates="services")
    fields: Mapped[list[ServiceField]] = relationship(
        back_populates="service", order_by="ServiceField.id"
    )


class ServiceField(Base):
    __tablename__ = "service_fields"

    id: Mapped[int] = mapped_column(primary_key=True)
    service_id: Mapped[int] = mapped_column(ForeignKey("services.id"))
    field_name: Mapped[str] = mapped_column(String(40))
    label: Mapped[str] = mapped_column(String(80))
    is_required: Mapped[bool] = mapped_column(Boolean, default=True)

    service: Mapped[Service] = relationship(back_populates="fields")
