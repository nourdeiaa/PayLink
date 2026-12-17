"""Smoke test / demo against a RUNNING stack:  python tools/smoke.py --base http://localhost:8000

Registers a customer, tops up, pays all three billers, then shows a failed payment being refunded.
Exit code 0 means the stack works end to end.
"""

import argparse
import sys
import time
import uuid

import httpx

ADMIN = {"X-Role": "admin", "X-Actor-Id": "1"}


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--base", default="http://localhost:8000")
    base = ap.parse_args().base
    c = httpx.Client(base_url=base, timeout=30)
    step = lambda msg: print(f"  - {msg}")  # noqa: E731

    print("PayLink smoke test")
    assert c.get("/health").json() == {"status": "healthy"}
    step("health ok")
    phone = "010" + str(uuid.uuid4().int)[:8]
    cid = c.post("/customers", json={"name": "Smoke Test", "phone": phone, "password": "secret1"}).json()["id"]
    h = {"X-Role": "customer", "X-Actor-Id": str(cid)}
    card = {"amount": "1000", "method": "CARD", "card_number": "4111111111111111"}
    c.post(f"/customers/{cid}/topups", headers=h, json=card)
    step(f"customer {cid} registered and topped up with 1000.00 EGP")

    services = {b["code"]: b["services"][0]["id"] for b in c.get("/billers").json()}

    def pay(code, fields, amount):
        body = {"customer_id": cid, "service_id": services[code], "fields": fields, "amount": amount}
        return c.post("/payments", headers={**h, "Idempotency-Key": uuid.uuid4().hex}, json=body).json()

    p = pay("ELECTROCO", {"meter_number": "123456"}, "350.00")
    assert p["status"] == "COMPLETED", p
    step(f"ElectroCo electricity bill paid: {p['reference']} total {p['total']}")
    p = pay("AQUACO", {"account_number": "778899"}, "120.00")
    assert p["status"] == "COMPLETED", p
    step(f"AquaCo water bill paid: {p['reference']}")
    p = pay("TOPUPNET", {"phone_number": "01012345678"}, "50.00")
    ref = p["reference"]
    for _ in range(40):  # TopUpNet answers asynchronously with a callback
        status = c.get(f"/payments/{ref}", headers=h).json()["status"]
        if status == "COMPLETED":
            break
        time.sleep(1)
    assert status == "COMPLETED", status
    step(f"TopUpNet top-up completed through the asynchronous callback: {ref}")

    # a failed payment is refunded: AquaCo refuses amounts above the bill
    before = c.get(f"/customers/{cid}/wallet", headers=h).json()["available"]
    p = pay("AQUACO", {"account_number": "778899"}, "300.00")
    after = c.get(f"/customers/{cid}/wallet", headers=h).json()
    assert p["outcome"] == "FAILED" and after["available"] == before and after["held"] == "0.00", (p, after)
    step(f"failed payment refunded: {p['failure_reason']}")
    print("OK")
    return 0


if __name__ == "__main__":
    sys.exit(main())
