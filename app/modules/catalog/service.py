"""Biller catalog: billers, services and the input fields each service needs (FR-6, FR-7)."""

from decimal import Decimal

from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session, selectinload

from app.core.errors import Conflict, NotFound, ValidationFailed
from app.core.money import money
from app.modules.audit import service as audit
from app.modules.catalog.models import Biller, Service, ServiceField


def list_billers(session: Session, active_only: bool = True) -> list[Biller]:
    query = select(Biller).options(selectinload(Biller.services).selectinload(Service.fields))
    if active_only:
        query = query.where(Biller.status == "ACTIVE")
    billers = list(session.execute(query.order_by(Biller.id)).scalars())
    if active_only:
        for biller in billers:
            biller.services = [s for s in biller.services if s.status == "ACTIVE"]
    return billers


def get_biller(session: Session, biller_id: int) -> Biller:
    biller = session.get(Biller, biller_id)
    if biller is None:
        raise NotFound(f"Biller {biller_id} not found")
    return biller


def get_service(session: Session, service_id: int) -> Service:
    service = session.execute(
        select(Service).options(selectinload(Service.fields), selectinload(Service.biller))
        .where(Service.id == service_id)
    ).scalar_one_or_none()
    if service is None:
        raise NotFound(f"Service {service_id} not found")
    return service


def create_biller(session: Session, code: str, name: str, protocol: str, actor: str) -> Biller:
    biller = Biller(code=code.upper(), name=name, protocol=protocol)
    session.add(biller)
    try:
        session.flush()
    except IntegrityError:
        session.rollback()
        raise Conflict(f"Biller code '{code}' already exists") from None
    audit.record(session, actor=actor, action="BILLER_CREATED", reason="Catalog change",
                 details={"biller_id": biller.id, "code": biller.code})
    session.commit()
    return biller


def update_biller(session: Session, biller_id: int, actor: str, name: str | None = None,
                  status: str | None = None) -> Biller:
    biller = get_biller(session, biller_id)
    if status is not None:
        if status not in ("ACTIVE", "DISABLED"):
            raise ValidationFailed("status must be ACTIVE or DISABLED")
        biller.status = status
    if name:
        biller.name = name
    audit.record(session, actor=actor, action="BILLER_UPDATED", reason="Catalog change",
                 details={"biller_id": biller_id, "status": biller.status})
    session.commit()
    return biller


def create_service(
    session: Session, biller_id: int, name: str, category: str, min_amount: Decimal,
    max_amount: Decimal, fields: list[dict], actor: str,
) -> Service:
    get_biller(session, biller_id)
    min_amount, max_amount = money(min_amount), money(max_amount)
    if min_amount <= 0 or max_amount < min_amount:
        raise ValidationFailed("Invalid min/max amount")
    service = Service(biller_id=biller_id, name=name, category=category.upper(),
                      min_amount=min_amount, max_amount=max_amount)
    session.add(service)
    session.flush()
    for f in fields:
        session.add(ServiceField(service_id=service.id, field_name=f["field_name"],
                                 label=f.get("label") or f["field_name"],
                                 is_required=f.get("is_required", True)))
    audit.record(session, actor=actor, action="SERVICE_CREATED", reason="Catalog change",
                 details={"service_id": service.id})
    session.commit()
    return get_service(session, service.id)


def update_service(session: Session, service_id: int, actor: str, name: str | None = None,
                   min_amount: Decimal | None = None, max_amount: Decimal | None = None,
                   status: str | None = None) -> Service:
    service = get_service(session, service_id)
    if status is not None:
        if status not in ("ACTIVE", "DISABLED"):
            raise ValidationFailed("status must be ACTIVE or DISABLED")
        service.status = status
    if name:
        service.name = name
    if min_amount is not None:
        service.min_amount = money(min_amount)
    if max_amount is not None:
        service.max_amount = money(max_amount)
    audit.record(session, actor=actor, action="SERVICE_UPDATED", reason="Catalog change",
                 details={"service_id": service_id, "status": service.status})
    session.commit()
    return service


def validate_fields(service: Service, fields: dict) -> dict:
    """Check that every required input field (meter number, phone number, ...) is present."""
    clean = {}
    for f in service.fields:
        value = str(fields.get(f.field_name, "")).strip()
        if f.is_required and not value:
            raise ValidationFailed(f"Field '{f.field_name}' is required")
        if value:
            clean[f.field_name] = value
    return clean
