"""Daily management report (FR-28): payments, fees earned, commissions paid, failures per biller."""

from datetime import UTC, date, datetime, time, timedelta
from decimal import Decimal

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.core.clock import utcnow
from app.core.money import money
from app.modules.fees.models import Commission
from app.modules.payments.models import Payment


def daily(session: Session, day: date | None = None) -> dict:
    day = day or utcnow().date()
    start = datetime.combine(day, time.min, tzinfo=UTC)
    end = start + timedelta(days=1)
    in_day = (Payment.created_at >= start) & (Payment.created_at < end)

    completed = session.execute(
        select(func.count(Payment.id), func.coalesce(func.sum(Payment.amount), 0),
               func.coalesce(func.sum(Payment.fee), 0))
        .where(in_day, Payment.status == "COMPLETED")
    ).one()
    commissions = session.execute(
        select(func.coalesce(func.sum(Commission.amount), 0))
        .where(Commission.created_at >= start, Commission.created_at < end)
    ).scalar_one()
    failures = session.execute(
        select(Payment.biller_code, func.count(Payment.id))
        .where(in_day, Payment.status.in_(("FAILED", "REFUNDED")))
        .group_by(Payment.biller_code).order_by(Payment.biller_code)
    ).all()
    by_status = session.execute(
        select(Payment.status, func.count(Payment.id)).where(in_day).group_by(Payment.status)
    ).all()
    return {
        "date": day,
        "completed_payments": completed[0],
        "total_amount": money(completed[1]),
        "fees_earned": money(completed[2]),
        "commissions_paid": money(Decimal(commissions)),
        "failures_per_biller": {code: n for code, n in failures},
        "payments_by_status": {status: n for status, n in by_status},
    }
