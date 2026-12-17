"""ElectroCo API v1: REST + JSON, amounts in pounds, no signature."""

from decimal import Decimal

from app.modules.billers.base import (
    BillerAdapter,
    BillerRejected,
    BillerResult,
    BillerStatus,
    BillInfo,
)


class ElectroCoV1Adapter(BillerAdapter):
    code = "ELECTROCO"

    def _inquire(self, fields: dict) -> BillInfo:
        r = self._send("POST", "/v1/inquiry", json={"meter_number": fields["meter_number"]})
        if r.status_code == 404:
            raise BillerRejected("ElectroCo does not know this meter number")
        r.raise_for_status()
        data = r.json()
        return BillInfo(Decimal(data["amount_due"]), f"Meter {data['meter_number']}")

    def _pay(self, reference, amount, fields, callback_url=None) -> BillerResult:
        r = self._send("POST", "/v1/pay", json={
            "reference": reference, "meter_number": fields["meter_number"], "amount": str(amount),
        })
        if r.status_code >= 500:
            return BillerResult(BillerStatus.TIMEOUT, f"ElectroCo error {r.status_code}")
        data = r.json()
        if data["status"] == "paid":
            return BillerResult(BillerStatus.CONFIRMED, biller_reference=data.get("receipt"))
        return BillerResult(BillerStatus.REFUSED, data.get("message", "ElectroCo refused the payment"))

    def _query_status(self, reference: str) -> BillerResult:
        r = self._send("GET", f"/v1/pay/{reference}")
        if r.status_code == 404:
            return BillerResult(BillerStatus.NOT_FOUND)
        status = r.json()["status"]
        if status == "paid":
            return BillerResult(BillerStatus.CONFIRMED)
        return BillerResult(BillerStatus.REFUSED, "ElectroCo refused the payment")
