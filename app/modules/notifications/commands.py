from sqlalchemy.orm import Session

from app.modules.notifications import service
from app.modules.retry import service as retry


@retry.register
class RetryNotificationCommand(retry.Command):
    kind = "RETRY_NOTIFICATION"

    def __init__(self, notification_id: int):
        self.notification_id = notification_id

    def payload(self) -> dict:
        return {"notification_id": self.notification_id}

    @classmethod
    def from_payload(cls, payload: dict) -> "RetryNotificationCommand":
        return cls(payload["notification_id"])

    def execute(self, session: Session) -> None:
        service.retry_notification(session, self.notification_id)
