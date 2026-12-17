"""Retry jobs as the Command pattern.

A Command is a small object that knows how to redo one piece of work later
(re-query an Unknown payment, re-send a failed notification). The runner does not know what
any command does: it loads due jobs, rebuilds the command, and calls execute().
"""

import logging
from abc import ABC, abstractmethod
from datetime import datetime, timedelta

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.clock import utcnow
from app.modules.events import service as events
from app.modules.retry.models import RetryJob

log = logging.getLogger("paylink.retry")

MAX_JOB_ATTEMPTS = 5


class Command(ABC):
    kind: str

    @abstractmethod
    def payload(self) -> dict: ...

    @classmethod
    @abstractmethod
    def from_payload(cls, payload: dict) -> "Command": ...

    @abstractmethod
    def execute(self, session: Session) -> None: ...


_registry: dict[str, type[Command]] = {}


def register(command_cls: type[Command]) -> type[Command]:
    _registry[command_cls.kind] = command_cls
    return command_cls


def schedule(session: Session, command: Command, run_at: datetime) -> RetryJob:
    job = RetryJob(kind=command.kind, payload=command.payload(), run_at=run_at)
    session.add(job)
    return job


def schedule_in(session: Session, command: Command, seconds: float) -> RetryJob:
    return schedule(session, command, utcnow() + timedelta(seconds=seconds))


def run_due(session: Session, now: datetime | None = None, limit: int = 50) -> int:
    """Execute every pending job that is due at `now`. Returns how many ran.

    The due jobs are chosen once, up front: a job scheduled while this pass is running
    (the next retry of a failing command) waits for the next pass.
    """
    now = now or utcnow()
    due_ids = session.execute(
        select(RetryJob.id)
        .where(RetryJob.status == "PENDING", RetryJob.run_at <= now)
        .order_by(RetryJob.run_at, RetryJob.id)
        .limit(limit)
    ).scalars().all()
    session.rollback()
    ran = 0
    for job_id in due_ids:
        job = session.execute(
            select(RetryJob)
            .where(RetryJob.id == job_id, RetryJob.status == "PENDING")
            .with_for_update(skip_locked=True)
        ).scalar_one_or_none()
        if job is None:  # another worker took it
            session.rollback()
            continue
        try:
            command = _registry[job.kind].from_payload(job.payload)
            with session.begin_nested():
                command.execute(session)
            job.status = "DONE"
        except Exception as exc:
            log.exception("retry job %s failed", job.id)
            job.attempts += 1
            job.last_error = str(exc)[:500]
            job.status = "FAILED" if job.attempts >= MAX_JOB_ATTEMPTS else "PENDING"
            job.run_at = now + timedelta(seconds=30 * job.attempts)
        session.commit()
        events.flush(session)  # deliver events the command published
        ran += 1
    return ran
