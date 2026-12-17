"""Runtime configuration stored in the database (FR-24, 'put numbers in configuration').

Defaults live here; an administrator overrides a value by writing a system_config row, and
the new value is used by the very next request without redeploying anything.
"""

from decimal import Decimal

from sqlalchemy.orm import Session

from app.core.clock import utcnow
from app.core.errors import NotFound, ValidationFailed
from app.modules.audit import service as audit
from app.modules.config.models import SystemConfig

DEFAULTS: dict[str, str] = {
    "daily_limit_basic": "5000.00",
    "daily_limit_verified": "30000.00",
    "min_payment": "5.00",
    "max_payment": "10000.00",
    "commission_rate": "0.40",
    "velocity_max_payments": "5",
    "velocity_window_seconds": "60",
    "velocity_block_minutes": "10",
    "biller_timeout_seconds": "10",
    "requery_delays_seconds": "60,300,900",
    "notification_max_retries": "3",
    "notification_retry_delay_seconds": "60",
}


def get(session: Session, key: str) -> str:
    row = session.get(SystemConfig, key)
    if row is not None:
        return row.config_value
    if key in DEFAULTS:
        return DEFAULTS[key]
    raise NotFound(f"Unknown configuration key '{key}'")


def get_decimal(session: Session, key: str) -> Decimal:
    return Decimal(get(session, key))


def get_int(session: Session, key: str) -> int:
    return int(Decimal(get(session, key)))


def get_float(session: Session, key: str) -> float:
    return float(Decimal(get(session, key)))


def get_int_list(session: Session, key: str) -> list[int]:
    return [int(x) for x in get(session, key).split(",") if x.strip()]


def all_values(session: Session) -> dict[str, str]:
    values = dict(DEFAULTS)
    for row in session.query(SystemConfig).all():
        values[row.config_key] = row.config_value
    return values


def set_value(session: Session, key: str, value: str, *, actor: str, reason: str) -> str:
    if key not in DEFAULTS:
        raise NotFound(f"Unknown configuration key '{key}'")
    try:
        if key == "requery_delays_seconds":
            [int(x) for x in value.split(",")]
        else:
            Decimal(value)
    except Exception:
        raise ValidationFailed(f"Invalid value for '{key}'") from None
    old = get(session, key)
    row = session.get(SystemConfig, key)
    _, _, raw_id = actor.partition(":")
    updater = int(raw_id) if raw_id.isdigit() else None
    if row is None:
        session.add(SystemConfig(config_key=key, config_value=value, updated_by=updater))
    else:
        row.config_value = value
        row.updated_by = updater
        row.updated_at = utcnow()
    audit.record(
        session, actor=actor, action="CONFIG_CHANGED", reason=reason,
        details={"key": key, "old": old, "new": value},
    )
    session.commit()
    return value
