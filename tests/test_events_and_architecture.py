"""Event-driven Notifications/Reconciliation, the worker process, migrations and module boundaries."""

import os
import re
from pathlib import Path

import pytest
from sqlalchemy import create_engine, inspect, select, text

from app import worker
from app.db import Base
from app.modules.events import service as events
from app.modules.events.models import EventOutbox
from app.modules.notifications.models import Notification
from app.modules.retry import service as retry
from tests.helpers import ELECTRO, make_customer, pay, service_id

ROOT = Path(__file__).resolve().parent.parent


def test_worker_mode_notifications_are_delivered_by_the_worker_not_the_api(client, session, monkeypatch):
    monkeypatch.setenv("EVENT_DISPATCH", "worker")
    cid = make_customer(client, "500.00")
    r = pay(client, cid, service_id(session, "ELECTROCO"), ELECTRO, "100.00").json()
    assert r["status"] == "COMPLETED"  # the payment does not wait for notifications
    assert session.execute(select(Notification)).first() is None
    pending = session.execute(select(EventOutbox).where(EventOutbox.processed_at.is_(None))).scalars().all()
    assert [e.event_type for e in pending] == ["PaymentCompleted"]
    delivered, _ = worker.run_once()
    assert delivered == 1
    session.expire_all()
    assert len(session.execute(select(Notification)).scalars().all()) == 2


def test_a_failing_subscriber_keeps_event_pending_for_retry_without_blocking_payment(client, session):
    def broken(_session, _payload):
        raise RuntimeError("subscriber bug")

    events.subscribe(events.PAYMENT_COMPLETED, broken)
    cid = make_customer(client, "500.00")
    assert pay(client, cid, service_id(session, "ELECTROCO"), ELECTRO, "100.00").json()["status"] == "COMPLETED"
    session.expire_all()
    assert len(session.execute(select(Notification)).scalars().all()) == 2
    event = session.execute(select(EventOutbox)).scalars().first()
    assert event.processed_at is None
    assert event.attempts == 1
    assert "subscriber bug" in event.last_error

    # Simulate recovery: restore the normal subscribers and let the next worker pass retry.
    events.clear_subscribers()
    from app.bootstrap import bootstrap
    bootstrap()
    assert events.dispatch_pending(session) == 1
    session.expire_all()
    event = session.execute(select(EventOutbox)).scalars().first()
    assert event.processed_at is not None and event.last_error is None
    # Notification subscriber is idempotent, so retrying the event creates no duplicates.
    assert len(session.execute(select(Notification)).scalars().all()) == 2


def test_events_are_stored_in_the_same_transaction_as_the_change(session):
    events.publish(session, "PaymentCompleted", {"x": 1})
    session.rollback()
    assert session.execute(select(EventOutbox)).first() is None  # rolled back together


def test_notification_handler_is_idempotent_when_an_event_is_delivered_twice(client, session):
    from app.modules.notifications import handlers
    cid = make_customer(client, "500.00")
    pay(client, cid, service_id(session, "ELECTROCO"), ELECTRO, "100.00")
    payload = session.execute(select(EventOutbox)).scalars().first().payload
    handlers.on_payment_completed(session, payload)
    session.commit()
    assert len(session.execute(select(Notification)).scalars().all()) == 2


class _Boom(retry.Command):
    kind = "BOOM"

    def payload(self):
        return {}

    @classmethod
    def from_payload(cls, payload):
        return cls()

    def execute(self, session):
        raise RuntimeError("always fails")


def test_retry_runner_records_failures_and_gives_up(session):
    from datetime import timedelta

    from app.core.clock import utcnow
    retry.register(_Boom)
    retry.schedule(session, _Boom(), utcnow())
    session.commit()
    now = utcnow()
    for i in range(retry.MAX_JOB_ATTEMPTS):
        assert retry.run_due(session, now=now + timedelta(hours=i + 1)) == 1
    job = session.execute(select(retry.RetryJob)).scalars().first()
    assert job.status == "FAILED" and job.attempts == retry.MAX_JOB_ATTEMPTS and "always fails" in job.last_error
    assert retry.run_due(session, now=now + timedelta(days=1)) == 0


def test_admin_can_trigger_a_job_run(client):
    r = client.post("/admin/jobs/run", headers={"X-Role": "admin", "X-Actor-Id": "1"})
    assert r.status_code == 200 and set(r.json()) == {"events_delivered", "retry_jobs_run"}


# ------------------------------------------------------------------ migrations stay in sync with the models
def test_alembic_migrations_build_exactly_the_schema_of_the_models(monkeypatch):
    from alembic import command
    from alembic.config import Config
    admin_url = os.environ["DATABASE_URL"].replace("postgresql://", "postgresql+psycopg://", 1)
    name = "paylink_migration_check"
    admin = create_engine(admin_url, isolation_level="AUTOCOMMIT")
    with admin.connect() as c:
        c.execute(text(f"DROP DATABASE IF EXISTS {name}"))
        c.execute(text(f"CREATE DATABASE {name}"))
    target = admin_url.rsplit("/", 1)[0] + f"/{name}"
    monkeypatch.setenv("DATABASE_URL", target)
    try:
        cfg = Config(str(ROOT / "alembic.ini"))
        cfg.set_main_option("script_location", str(ROOT / "migrations"))
        command.upgrade(cfg, "head")
        engine = create_engine(target)
        insp = inspect(engine)
        tables = set(insp.get_table_names()) - {"alembic_version"}
        assert tables == set(Base.metadata.tables)
        assert len(tables) >= 10  # the brief asks for at least 10
        for table in Base.metadata.sorted_tables:
            assert {c["name"] for c in insp.get_columns(table.name)} == {c.name for c in table.columns}, table.name
        engine.dispose()
    finally:
        with admin.connect() as c:
            c.execute(text(f"DROP DATABASE IF EXISTS {name} WITH (FORCE)"))
        admin.dispose()


# ------------------------------------------------------------------ architecture rules (ADR-001/002)
def _imports(package: str) -> set[str]:
    found = set()
    for path in (ROOT / "app" / "modules" / package).rglob("*.py"):
        found |= set(re.findall(r"^(?:from|import) app\.modules\.(\w+)", path.read_text(), re.M))
    return found - {package}


def test_only_the_billers_module_knows_biller_specific_code():
    pattern = re.compile(r"billers\.(electroco|aquaco|topupnet)", re.I)
    for path in (ROOT / "app").rglob("*.py"):
        if "modules/billers" in str(path):
            continue
        assert not pattern.search(path.read_text()), f"{path} imports a biller-specific adapter"


def test_payments_never_calls_notifications_or_reconciliation_directly():
    assert not {"notifications", "reconciliation"} & _imports("payments")


def test_low_level_modules_do_not_depend_on_business_modules():
    forbidden = {"payments", "notifications", "reconciliation", "support", "reports", "billers", "fraud"}
    for low in ("wallet", "catalog", "audit", "config", "events"):
        assert not forbidden & _imports(low), low


@pytest.mark.parametrize("module", ["wallet", "catalog", "payments", "billers", "fees", "notifications",
                                    "fraud", "reconciliation"])
def test_every_module_has_its_own_package(module):
    assert (ROOT / "app" / "modules" / module / "__init__.py").exists()
