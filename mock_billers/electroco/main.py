"""ElectroCo mock. REST/JSON, fast. Serves API v1 (pounds, unsigned) and v2 (piasters, signed).

Control it at run time:  POST /admin/behavior {"delay": 12, "fail": true, "bill_amount": "350.00"}
"""

import asyncio
import hashlib
import hmac
import json
import os
import threading
import uuid
from decimal import Decimal

from fastapi import FastAPI, Request
from fastapi.responses import JSONResponse, PlainTextResponse

app = FastAPI(title="ElectroCo mock")
SECRET = os.environ.get("ELECTROCO_SECRET", "electroco-dev-secret")
LOCK = threading.Lock()
DEFAULTS = {"delay": 0.0, "fail": False, "fail_message": "Meter is suspended", "bill_amount": "350.00"}
STATE: dict = {**DEFAULTS, "payments": {}}


def _reset():
    with LOCK:
        STATE.clear()
        STATE.update({**DEFAULTS, "payments": {}})


@app.post("/admin/behavior")
async def behavior(request: Request):
    STATE.update(await request.json())
    return {k: v for k, v in STATE.items() if k != "payments"}


@app.post("/admin/reset")
def reset():
    _reset()
    return {"ok": True}


@app.get("/admin/settlement.csv", response_class=PlainTextResponse)
def settlement():
    rows = ["reference,amount"] + [f"{ref},{p['amount']}" for ref, p in STATE["payments"].items()
                                   if p["status"] == "paid"]
    return "\n".join(rows) + "\n"


async def _process(reference: str, meter: str, amount: Decimal) -> dict:
    """Idempotent by reference. The payment is recorded first, then the (slow) answer is sent."""
    with LOCK:
        existing = STATE["payments"].get(reference)
        if existing is None:
            if STATE["fail"]:
                existing = {"status": "refused", "amount": str(amount), "meter": meter,
                            "message": STATE["fail_message"]}
            else:
                existing = {"status": "paid", "amount": str(amount), "meter": meter,
                            "receipt": "EC-" + uuid.uuid4().hex[:8].upper()}
            STATE["payments"][reference] = existing
    await asyncio.sleep(float(STATE["delay"]))
    return existing


# ------------------------------------------------------------------ API v1
@app.post("/v1/inquiry")
async def v1_inquiry(request: Request):
    data = await request.json()
    if not data.get("meter_number") or data["meter_number"] == "000":
        return JSONResponse({"error": "unknown meter"}, status_code=404)
    await asyncio.sleep(float(STATE["delay"]))
    return {"meter_number": data["meter_number"], "amount_due": STATE["bill_amount"]}


@app.post("/v1/pay")
async def v1_pay(request: Request):
    d = await request.json()
    p = await _process(d["reference"], d["meter_number"], Decimal(d["amount"]))
    if p["status"] == "paid":
        return {"status": "paid", "receipt": p["receipt"]}
    return {"status": "refused", "code": "E01", "message": p["message"]}


@app.get("/v1/pay/{reference}")
def v1_status(reference: str):
    p = STATE["payments"].get(reference)
    if p is None:
        return JSONResponse({"error": "not found"}, status_code=404)
    return {"status": p["status"]}


# ------------------------------------------------------------------ API v2 (signed, piasters)
def _valid(body: bytes, signature: str | None) -> bool:
    expected = hmac.new(SECRET.encode(), body, hashlib.sha256).hexdigest()
    return bool(signature) and hmac.compare_digest(expected, signature)


@app.post("/v2/bills/lookup")
async def v2_lookup(request: Request):
    body = await request.body()
    if not _valid(body, request.headers.get("X-Signature")):
        return JSONResponse({"error": "bad signature"}, status_code=401)
    d = json.loads(body)
    if not d.get("meterNo") or d["meterNo"] == "000":
        return JSONResponse({"error": "unknown meter"}, status_code=404)
    await asyncio.sleep(float(STATE["delay"]))
    return {"meterNo": d["meterNo"], "dueAmountPiasters": int(Decimal(STATE["bill_amount"]) * 100),
            "currency": "EGP"}


@app.post("/v2/payments")
async def v2_pay(request: Request):
    body = await request.body()
    if not _valid(body, request.headers.get("X-Signature")):
        return JSONResponse({"error": "bad signature"}, status_code=401)
    d = json.loads(body)
    p = await _process(d["paymentRef"], d["meterNo"], Decimal(d["amountPiasters"]) / 100)
    if p["status"] == "paid":
        return {"result": "PAID", "receiptNo": p["receipt"]}
    return {"result": "REFUSED", "errorCode": "E01", "errorMessage": p["message"]}


@app.get("/v2/payments/{reference}")
async def v2_status(reference: str, request: Request):
    if not _valid(b"", request.headers.get("X-Signature")):
        return JSONResponse({"error": "bad signature"}, status_code=401)
    p = STATE["payments"].get(reference)
    if p is None:
        return JSONResponse({"error": "not found"}, status_code=404)
    return {"result": "PAID" if p["status"] == "paid" else "REFUSED"}
