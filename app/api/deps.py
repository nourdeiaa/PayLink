"""Lightweight role handling. The brief grades the backend, so authentication is simulated with
two headers:  X-Role: customer | agent | admin | support   and   X-Actor-Id: <number>.
The actor (role:id) is what ends up in the audit log as 'who'.
"""

from fastapi import Depends, Header

from app.core.errors import DomainError, Forbidden


class Actor:
    def __init__(self, role: str, actor_id: int | None):
        self.role, self.id = role, actor_id

    @property
    def label(self) -> str:
        return f"{self.role}:{self.id}" if self.id is not None else self.role


class Unauthorized(DomainError):
    status_code = 401
    code = "unauthorized"


def get_actor(x_role: str = Header("customer"), x_actor_id: int | None = Header(None)) -> Actor:
    if x_role not in ("customer", "agent", "admin", "support"):
        raise Unauthorized("X-Role must be customer, agent, admin or support")
    return Actor(x_role, x_actor_id)


def require(*roles: str):
    def dependency(actor: Actor = Depends(get_actor)) -> Actor:
        if actor.role not in roles:
            raise Forbidden(f"This action requires the role: {', '.join(roles)}")
        return actor

    return dependency


def ensure_customer_access(actor: Actor, customer_id: int) -> None:
    if actor.role in ("admin", "support"):
        return
    if actor.role == "customer" and actor.id == customer_id:
        return
    raise Forbidden("You can only access your own account")
