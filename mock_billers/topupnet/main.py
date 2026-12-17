"""TopUpNet mock. REST/JSON, asynchronous: replies "accepted", then calls the callback URL later.

Control:  POST /admin/behavior {"callback_delay": 5, "outcome": "success|failed",
                                "callback_count": 2, "reject": false, "send_callbacks": true}
"""

import threading
import uuid

import httpx
from fastapi import FastAPI, Request
from fastapi.responses import JSONResponse, PlainTextResponse

app = FastAPI(title="TopUpNet mock")
LOCK = threading.Lock()
DEFAULTS = {"callback_delay": 5.0, "outcome": "success", "callback_count": 1, "reject": False,
            "send_callbacks": True}
STATE: dict = {**DEFAULTS, "topups": {}}


def _send_callbacks(url: str, reference: str, outcome: str, count: int):
    STATE["topups"][reference]["status"] = outcome
    callback_id = uuid.uuid4().hex
    for _ in range(count):  # count > 1 simulates the duplicate callback of hard case #6
        try:
            httpx.post(url, json={"reference": reference, "callback_id": callback_id, "status": outcome,
                                  "reason": "Operator declined" if outcome == "failed" else ""},
                       timeout=5)
        except httpx.HTTPError:
            pass


@app.post("/admin/behavior")
async def behavior(request: Request):
    STATE.update(await request.json())
    return {k: v for k, v in STATE.items() if k != "topups"}


@app.post("/admin/reset")
def reset():
    with LOCK:
        STATE.clear()
        STATE.update({**DEFAULTS, "topups": {}})
    return {"ok": True}


@app.get("/admin/settlement.csv", response_class=PlainTextResponse)
def settlement():
    rows = ["reference,amount"] + [f"{r},{t['amount']}" for r, t in STATE["topups"].items()
                                   if t["status"] == "success"]
    return "\n".join(rows) + "\n"


@app.post("/topup")
async def topup(request: Request):
    d = await request.json()
    with LOCK:
        if d["reference"] in STATE["topups"]:
            return {"status": "accepted"}
        if STATE["reject"]:
            return {"status": "rejected", "reason": "Invalid phone number"}
        STATE["topups"][d["reference"]] = {"status": "pending", "amount": d["amount"]}
    if STATE["send_callbacks"] and d.get("callback_url"):
        threading.Timer(float(STATE["callback_delay"]), _send_callbacks,
                        args=(d["callback_url"], d["reference"], STATE["outcome"],
                              int(STATE["callback_count"]))).start()
    return {"status": "accepted"}


@app.get("/topup/{reference}")
def status(reference: str):
    t = STATE["topups"].get(reference)
    if t is None:
        return JSONResponse({"error": "not found"}, status_code=404)
    return {"status": t["status"]}
