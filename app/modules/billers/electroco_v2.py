"""ElectroCo API v2 (change request): new field names, amounts in piasters, signed requests.

This file, electroco.py and the mock server are the ONLY places that know about v2.
"""

import hashlib
import hmac
import json
from decimal import Decimal

from app.config import settings
from app.modules.billers.base import (
    BillerAdapter,
    BillerRejected,
    BillerResult,
    BillerStatus,
    BillInfo,
)


def to_piasters(amount: Decimal) -> int:
    return int((Decimal(amount) * 100).to_integral_value())


def sign(body: bytes, secret: str) -> str:
    return hmac.new(secret.encode(), body, hashlib.sha256).hexdigest()


class ElectroCoV2Adapter(BillerAdapter):
    code = "ELECTROCO"

    def _signed(self, method: str, path: str, payload: dict | None = None):
        body = json.dumps(payload, separators=(",", ":")).encode() if payload is not None else b""
        headers = {"Content-Type": "application/json", "X-Signature": sign(body, settings.electroco_secret)}
        return self._send(method, path, content=body, headers=headers)

    def _inquire(self, fields: dict) -> BillInfo:
        r = self._signed("POST", "/v2/bills/lookup", {"meterNo": fields["meter_number"]})
        if r.status_code == 404:
            raise BillerRejected("ElectroCo does not know this meter number")
        r.raise_for_status()
        data = r.json()
        return BillInfo(Decimal(data["dueAmountPiasters"]) / 100, f"Meter {data['meterNo']}")

    def _pay(self, reference, amount, fields, callback_url=None) -> BillerResult:
        r = self._signed("POST", "/v2/payments", {
            "paymentRef": reference, "meterNo": fields["meter_number"],
            "amountPiasters": to_piasters(amount),
        })
        if r.status_code == 401:
            return BillerResult(BillerStatus.REFUSED, "ElectroCo rejected the request signature")
        if r.status_code >= 500:
            return BillerResult(BillerStatus.TIMEOUT, f"ElectroCo error {r.status_code}")
        data = r.json()
        if data["result"] == "PAID":
            return BillerResult(BillerStatus.CONFIRMED, biller_reference=data.get("receiptNo"))
        return BillerResult(BillerStatus.REFUSED, data.get("errorMessage", "ElectroCo refused the payment"))

    def _query_status(self, reference: str) -> BillerResult:
        r = self._signed("GET", f"/v2/payments/{reference}")
        if r.status_code == 404:
            return BillerResult(BillerStatus.NOT_FOUND)
        if r.json()["result"] == "PAID":
            return BillerResult(BillerStatus.CONFIRMED)
        return BillerResult(BillerStatus.REFUSED, "ElectroCo refused the payment")
