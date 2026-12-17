"""AquaCo mock. SOAP-style XML over HTTP, 2 to 4 seconds per call, its own error codes.

Result codes: 0 ok | 101 unknown account | 102 amount above the bill | 103 already paid | 500 error
Control:  POST /admin/behavior {"delay": 0, "fail_code": "103", "bill_amount": "120.00"}
"""

import asyncio
import random
import threading
import uuid
import xml.etree.ElementTree as ET
from decimal import Decimal

from fastapi import FastAPI, Request, Response
from fastapi.responses import PlainTextResponse

app = FastAPI(title="AquaCo mock")
LOCK = threading.Lock()
DEFAULTS = {"delay": None, "fail_code": None, "bill_amount": "120.00"}
STATE: dict = {**DEFAULTS, "payments": {}}


async def _delay():
    await asyncio.sleep(STATE["delay"] if STATE["delay"] is not None else random.uniform(2, 4))


def _xml(tag: str, **fields) -> Response:
    inner = "".join(f"<{k}>{v}</{k}>" for k, v in fields.items())
    return Response(f"<{tag}>{inner}</{tag}>", media_type="text/xml")


@app.post("/admin/behavior")
async def behavior(request: Request):
    STATE.update(await request.json())
    return {k: v for k, v in STATE.items() if k != "payments"}


@app.post("/admin/reset")
def reset():
    with LOCK:
        STATE.clear()
        STATE.update({**DEFAULTS, "payments": {}})
    return {"ok": True}


@app.get("/admin/settlement.csv", response_class=PlainTextResponse)
def settlement():
    rows = ["reference,amount"] + [f"{r},{p['amount']}" for r, p in STATE["payments"].items()
                                   if p["state"] == "PAID"]
    return "\n".join(rows) + "\n"


@app.post("/inquiry")
async def inquiry(request: Request):
    root = ET.fromstring((await request.body()).decode())
    account = root.findtext("AccountNo", "")
    await _delay()
    if not account or account == "000":
        return _xml("InquiryResponse", ResultCode="101")
    return _xml("InquiryResponse", ResultCode="0", AmountDue=STATE["bill_amount"])


@app.post("/pay")
async def pay(request: Request):
    root = ET.fromstring((await request.body()).decode())
    ref, account, amount = root.findtext("Ref"), root.findtext("AccountNo"), Decimal(root.findtext("Amount"))
    await _delay()
    with LOCK:
        existing = STATE["payments"].get(ref)
        if existing:
            code = "0" if existing["state"] == "PAID" else existing["code"]
            return _xml("PayResponse", ResultCode=code, Receipt=existing.get("receipt", ""))
        code = STATE["fail_code"] or ("101" if account == "000" else
                                      "102" if amount > Decimal(STATE["bill_amount"]) else "0")
        if code == "0":
            STATE["payments"][ref] = {"state": "PAID", "amount": str(amount),
                                      "receipt": "AQ-" + uuid.uuid4().hex[:8].upper()}
            return _xml("PayResponse", ResultCode="0", Receipt=STATE["payments"][ref]["receipt"])
        STATE["payments"][ref] = {"state": "REJECTED", "code": code, "amount": str(amount)}
        return _xml("PayResponse", ResultCode=code)


@app.get("/status/{reference}")
def status(reference: str):
    p = STATE["payments"].get(reference)
    return _xml("StatusResponse", State=p["state"] if p else "UNKNOWN")
