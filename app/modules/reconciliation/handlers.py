from sqlalchemy.orm import Session

from app.modules.reconciliation import service


def on_settlement_uploaded(session: Session, payload: dict) -> None:
    service.process(session, payload["file_id"])
