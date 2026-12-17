"""Adapter pattern: every biller speaks its own protocol, PayLink talks to one interface.

The rest of the system only sees BillerAdapter, BillInfo and BillerResult.
Network failures are translated here, once, into the three outcomes that matter for money:
  connection refused   -> the request never arrived        -> REFUSED (safe to release the hold)
  timeout / bad reply  -> the biller MAY have received it  -> TIMEOUT (payment becomes Unknown)
"""

import logging
import threading
from abc import ABC, abstractmethod
from dataclasses import dataclass
from decimal import Decimal
from enum import StrEnum

import httpx

from app.core.errors import DomainError
from app.core.money import money

log = logging.getLogger("paylink.billers")


class BillerStatus(StrEnum):
    CONFIRMED = "CONFIRMED"
    REFUSED = "REFUSED"
    TIMEOUT = "TIMEOUT"      # no usable answer: outcome unknown
    PENDING = "PENDING"      # accepted, final answer comes later (callback)
    NOT_FOUND = "NOT_FOUND"  # biller has no record of this reference


@dataclass
class BillInfo:
    amount: Decimal
    description: str = ""

    def __post_init__(self):
        self.amount = money(self.amount)  # every biller amount becomes an exact 2-place Decimal


@dataclass
class BillerResult:
    status: BillerStatus
    reason: str = ""
    biller_reference: str | None = None


class BillerRejected(DomainError):
    """The biller refused an inquiry (unknown meter, nothing to pay, ...)."""

    status_code = 422
    code = "biller_rejected"


class BillerUnavailable(DomainError):
    status_code = 503
    code = "biller_unavailable"


_clients: dict[tuple[str, float], httpx.Client] = {}
_clients_lock = threading.Lock()


def _client_for(base_url: str, timeout: float) -> httpx.Client:
    """One pooled, thread-safe HTTP client per (biller URL, timeout): connections are reused."""
    key = (base_url, timeout)
    client = _clients.get(key)
    if client is None:
        with _clients_lock:
            client = _clients.get(key)
            if client is None:
                client = httpx.Client(
                    base_url=base_url, timeout=timeout,
                    limits=httpx.Limits(max_connections=200, max_keepalive_connections=50),
                )
                _clients[key] = client
    return client


class _Unreachable(Exception):
    pass


class _TimedOut(Exception):
    pass


class BillerAdapter(ABC):
    code: str = ""
    supports_inquiry: bool = True

    def __init__(self, base_url: str, timeout: float):
        self.base_url = base_url.rstrip("/")
        self.timeout = timeout

    # ---- transport ----
    def _send(self, method: str, path: str, **kwargs) -> httpx.Response:
        try:
            return _client_for(self.base_url, self.timeout).request(method, path, **kwargs)
        except (httpx.ConnectError, httpx.ConnectTimeout) as exc:
            raise _Unreachable(str(exc)) from exc
        except httpx.TransportError as exc:  # read timeout, reset, protocol error ...
            raise _TimedOut(str(exc)) from exc

    # ---- public interface used by the payment module ----
    def inquire(self, fields: dict) -> BillInfo:
        try:
            return self._inquire(fields)
        except (_Unreachable, _TimedOut) as exc:
            raise BillerUnavailable(f"{self.code} is not reachable right now") from exc

    def pay(self, reference: str, amount: Decimal, fields: dict, callback_url: str | None = None) -> BillerResult:
        try:
            return self._pay(reference, amount, fields, callback_url)
        except _Unreachable:
            return BillerResult(BillerStatus.REFUSED, f"{self.code} is unreachable; payment was not sent")
        except _TimedOut:
            return BillerResult(BillerStatus.TIMEOUT, f"{self.code} did not answer in time")
        except Exception as exc:  # unreadable answer: the biller may have processed it
            log.exception("unexpected reply from %s", self.code)
            return BillerResult(BillerStatus.TIMEOUT, f"Unexpected reply from {self.code}: {exc}")

    def query_status(self, reference: str) -> BillerResult:
        try:
            return self._query_status(reference)
        except (_Unreachable, _TimedOut):
            return BillerResult(BillerStatus.TIMEOUT, f"{self.code} did not answer the status query")
        except Exception as exc:
            return BillerResult(BillerStatus.TIMEOUT, f"Unexpected reply from {self.code}: {exc}")

    # ---- protocol specific part ----
    @abstractmethod
    def _inquire(self, fields: dict) -> BillInfo: ...

    @abstractmethod
    def _pay(self, reference: str, amount: Decimal, fields: dict, callback_url: str | None) -> BillerResult: ...

    @abstractmethod
    def _query_status(self, reference: str) -> BillerResult: ...
