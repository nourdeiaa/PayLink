"""TopUpNet: REST + JSON, asynchronous. It answers 'accepted' now and calls us back later."""

from app.modules.billers.base import BillerAdapter, BillerResult, BillerStatus, BillInfo


class TopUpNetAdapter(BillerAdapter):
    code = "TOPUPNET"
    supports_inquiry = False  # the customer chooses the top-up amount

    def _inquire(self, fields: dict) -> BillInfo:
        raise NotImplementedError("TopUpNet has no bill inquiry")

    def _pay(self, reference, amount, fields, callback_url=None) -> BillerResult:
        r = self._send("POST", "/topup", json={
            "reference": reference, "phone_number": fields["phone_number"],
            "amount": str(amount), "callback_url": callback_url,
        })
        if r.status_code >= 500:
            return BillerResult(BillerStatus.TIMEOUT, f"TopUpNet error {r.status_code}")
        data = r.json()
        if data["status"] == "accepted":
            return BillerResult(BillerStatus.PENDING, "Accepted, waiting for the callback")
        return BillerResult(BillerStatus.REFUSED, data.get("reason", "TopUpNet rejected the top-up"))

    def _query_status(self, reference: str) -> BillerResult:
        r = self._send("GET", f"/topup/{reference}")
        if r.status_code == 404:
            return BillerResult(BillerStatus.NOT_FOUND)
        status = r.json()["status"]
        if status == "success":
            return BillerResult(BillerStatus.CONFIRMED)
        if status == "failed":
            return BillerResult(BillerStatus.REFUSED, "TopUpNet reported the top-up failed")
        return BillerResult(BillerStatus.PENDING)
