"""Reconciliation (FR-26, hard case #7): compare a biller's settlement file with our payments.

CSV format (header required):  reference,amount
Differences are written as rows for support to review. Two situations are also resolved:
  * an Unknown/SentToBiller payment that IS in the file   -> Completed
  * an Unknown payment that is NOT in the file            -> Failed (then Refunded)
A payment we hold as Failed but the biller lists as paid is only FLAGGED, never changed.
"""

import csv
import io
from datetime import UTC, date, datetime, time, timedelta
from decimal import Decimal, InvalidOperation

from sqlalchemy import or_, select
from sqlalchemy.orm import Session

from app.core.clock import utcnow
from app.core.errors import NotFound, ValidationFailed
from app.core.money import money
from app.modules.audit import service as audit
from app.modules.billers.base import BillerResult, BillerStatus
from app.modules.catalog import service as catalog
from app.modules.events import service as events
from app.modules.payments import service as payments
from app.modules.payments.models import Payment
from app.modules.reconciliation.models import (
    ReconciliationDifference,
    SettlementFile,
    SettlementRecord,
)


def parse_csv(text: str) -> list[tuple[str, Decimal]]:
    reader = csv.DictReader(io.StringIO(text.strip()))
    if not reader.fieldnames or {"reference", "amount"} - set(reader.fieldnames):
        raise ValidationFailed("Settlement file must have the header: reference,amount")
    rows = []
    for line, row in enumerate(reader, start=2):
        try:
            rows.append((row["reference"].strip(), money(row["amount"].strip())))
        except (InvalidOperation, AttributeError, TypeError):
            raise ValidationFailed(f"Invalid amount on line {line}") from None
    return rows


def upload(session: Session, biller_id: int, settlement_date: date, csv_text: str, actor: str) -> SettlementFile:
    catalog.get_biller(session, biller_id)
    rows = parse_csv(csv_text)
    file = SettlementFile(biller_id=biller_id, settlement_date=settlement_date)
    session.add(file)
    session.flush()
    session.add_all(SettlementRecord(file_id=file.id, reference=r, amount=a) for r, a in rows)
    audit.record(session, actor=actor, action="SETTLEMENT_UPLOADED", reason="Nightly settlement file",
                 details={"file_id": file.id, "records": len(rows)})
    events.publish(session, events.SETTLEMENT_UPLOADED, {"file_id": file.id})
    session.commit()
    events.flush(session)
    session.refresh(file)
    return file


def _diff(session: Session, file_id: int, ref: str, kind: str, details: str,
          payment_id: int | None = None, status: str = "OPEN") -> None:
    session.add(ReconciliationDifference(file_id=file_id, payment_id=payment_id, reference=ref,
                                         kind=kind, details=details, status=status))


def process(session: Session, file_id: int) -> None:
    file = session.get(SettlementFile, file_id)
    if file is None or file.status != "PENDING":
        return
    biller = catalog.get_biller(session, file.biller_id)
    records = {r.reference: r for r in session.execute(
        select(SettlementRecord).where(SettlementRecord.file_id == file_id)).scalars()}
    day_start = datetime.combine(file.settlement_date, time.min, tzinfo=UTC)
    day_end = day_start + timedelta(days=1)
    candidates = {p.id: p for p in session.execute(
        select(Payment).where(
            Payment.biller_code == biller.code,
            or_(
                (Payment.created_at >= day_start) & (Payment.created_at < day_end),
                (Payment.status == "UNKNOWN") & (Payment.created_at < day_end),
                Payment.reference.in_(list(records)),
            ),
        )
    ).scalars()}
    seen: set[str] = set()
    for p in candidates.values():
        rec = records.get(p.reference)
        seen.add(p.reference)
        if rec is not None:
            _in_file(session, file, p, rec)
        else:
            _not_in_file(session, file, p)
    for ref in records:
        if ref not in seen:
            _diff(session, file.id, ref, "UNKNOWN_REFERENCE",
                  "The biller lists a payment that PayLink has no record of")
    file.status = "PROCESSED"
    file.processed_at = utcnow()


def _in_file(session: Session, file: SettlementFile, p: Payment, rec: SettlementRecord) -> None:
    if p.status in ("UNKNOWN", "SENT_TO_BILLER"):
        payments.apply_result_no_commit(session, p.id, BillerResult(BillerStatus.CONFIRMED), "system:reconciliation")
        _diff(session, file.id, p.reference, "RESOLVED_COMPLETED",
              f"{p.status} payment confirmed by the settlement file", p.id, "RESOLVED")
    elif p.status in ("FAILED", "REFUNDED"):
        _diff(session, file.id, p.reference, "LISTED_BUT_FAILED",
              "Biller lists this payment as received but PayLink recorded it as failed", p.id)
    elif p.status in ("REJECTED", "INITIATED", "FUNDS_HELD"):
        _diff(session, file.id, p.reference, "LISTED_BUT_NOT_SENT",
              f"Biller lists this payment but PayLink status is {p.status}", p.id)
    elif money(p.amount) != rec.amount:
        _diff(session, file.id, p.reference, "AMOUNT_MISMATCH",
              f"PayLink {p.amount} EGP, biller {rec.amount} EGP", p.id)


def _not_in_file(session: Session, file: SettlementFile, p: Payment) -> None:
    if p.status == "COMPLETED":
        _diff(session, file.id, p.reference, "MISSING_FROM_SETTLEMENT",
              "PayLink completed this payment but the biller did not list it", p.id)
    elif p.status == "UNKNOWN":
        payments.apply_result_no_commit(
            session, p.id,
            BillerResult(BillerStatus.REFUSED, "Reconciliation found no payment at the biller"),
            "system:reconciliation")
        _diff(session, file.id, p.reference, "RESOLVED_FAILED",
              "Unknown payment not in the settlement file: failed and refunded", p.id, "RESOLVED")


def report(session: Session, settlement_date: date, biller_id: int | None = None) -> list[dict]:
    query = select(SettlementFile).where(SettlementFile.settlement_date == settlement_date)
    if biller_id is not None:
        query = query.where(SettlementFile.biller_id == biller_id)
    out = []
    for f in session.execute(query.order_by(SettlementFile.id)).scalars():
        diffs = session.execute(select(ReconciliationDifference)
                                .where(ReconciliationDifference.file_id == f.id)
                                .order_by(ReconciliationDifference.id)).scalars().all()
        out.append({"file": f, "differences": diffs})
    if not out:
        raise NotFound("No settlement file for that date")
    return out
