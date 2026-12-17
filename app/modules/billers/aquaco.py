"""AquaCo: SOAP-style XML over HTTP, slower, its own error codes."""

from decimal import Decimal
from xml.sax.saxutils import escape

from defusedxml import ElementTree as ET

from app.modules.billers.base import (
    BillerAdapter,
    BillerRejected,
    BillerResult,
    BillerStatus,
    BillInfo,
)

ERROR_MESSAGES = {
    "101": "AquaCo does not know this account number",
    "102": "The amount is higher than the outstanding water bill",
    "103": "This water bill has already been paid",
    "500": "AquaCo system error",
}
XML = {"Content-Type": "text/xml"}


class AquaCoAdapter(BillerAdapter):
    code = "AQUACO"

    @staticmethod
    def _text(xml: str, tag: str) -> str | None:
        node = ET.fromstring(xml).find(tag)
        return node.text if node is not None else None

    def _inquire(self, fields: dict) -> BillInfo:
        body = f"<InquiryRequest><AccountNo>{escape(fields['account_number'])}</AccountNo></InquiryRequest>"
        r = self._send("POST", "/inquiry", content=body, headers=XML)
        code = self._text(r.text, "ResultCode")
        if code != "0":
            raise BillerRejected(ERROR_MESSAGES.get(code, f"AquaCo error {code}"))
        return BillInfo(Decimal(self._text(r.text, "AmountDue")), f"Account {fields['account_number']}")

    def _pay(self, reference, amount, fields, callback_url=None) -> BillerResult:
        body = (
            f"<PayRequest><Ref>{escape(reference)}</Ref>"
            f"<AccountNo>{escape(fields['account_number'])}</AccountNo>"
            f"<Amount>{amount}</Amount></PayRequest>"
        )
        r = self._send("POST", "/pay", content=body, headers=XML)
        code = self._text(r.text, "ResultCode")
        if code == "0":
            return BillerResult(BillerStatus.CONFIRMED, biller_reference=self._text(r.text, "Receipt"))
        if code == "500":  # AquaCo itself is unsure what happened: do not guess
            return BillerResult(BillerStatus.TIMEOUT, ERROR_MESSAGES["500"])
        return BillerResult(BillerStatus.REFUSED, ERROR_MESSAGES.get(code, f"AquaCo error {code}"))

    def _query_status(self, reference: str) -> BillerResult:
        r = self._send("GET", f"/status/{reference}")
        state = self._text(r.text, "State")
        if state == "PAID":
            return BillerResult(BillerStatus.CONFIRMED)
        if state == "REJECTED":
            return BillerResult(BillerStatus.REFUSED, "AquaCo rejected the payment")
        return BillerResult(BillerStatus.NOT_FOUND)
