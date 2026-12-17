"""Load test for NFR-2: sustain 100 payments per second for one minute against the mock billers.

    python tools/loadtest.py --base http://localhost:8000 --rate 100 --seconds 60

Setup: creates synthetic customers (funded), temporarily raises the velocity rule so the synthetic
users are not blocked (restored at the end), then fires `rate` payments per second for `seconds`.
Writes loadtest-result.json. Use the ElectroCo mock (fast, REST) as the target biller.
"""

import argparse
import json
import statistics
import threading
import time
import uuid
from concurrent.futures import ThreadPoolExecutor

import httpx

ADMIN = {"X-Role": "admin", "X-Actor-Id": "1"}


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--base", default="http://localhost:8000")
    ap.add_argument("--rate", type=int, default=100)
    ap.add_argument("--seconds", type=int, default=60)
    ap.add_argument("--customers", type=int, default=300)
    ap.add_argument("--amount", default="10.00")
    ap.add_argument("--workers", type=int, default=150)
    args = ap.parse_args()

    client = httpx.Client(base_url=args.base, timeout=60, limits=httpx.Limits(max_connections=400))
    service = next(b["services"][0]["id"] for b in client.get("/billers").json() if b["code"] == "ELECTROCO")
    old = client.get("/admin/config", headers=ADMIN).json()
    for key, value in (("velocity_max_payments", "1000000"), ("daily_limit_basic", "1000000"),
                       ("max_payment", "10000")):
        client.put(f"/admin/config/{key}", headers=ADMIN, json={"value": value, "reason": "load test"})

    print(f"creating {args.customers} funded customers ...")

    def make(i: int) -> int:
        phone = "019" + uuid.uuid4().hex[:9].translate(str.maketrans("abcdef", "123456"))
        cid = client.post("/customers", json={"name": f"Load {i}", "phone": phone, "password": "secret1"}).json()["id"]
        client.post(f"/customers/{cid}/topups", headers={"X-Role": "customer", "X-Actor-Id": str(cid)},
                    json={"amount": "50000", "method": "CARD", "card_number": "4111111111111111"})
        return cid

    with ThreadPoolExecutor(32) as pool:
        customers = list(pool.map(make, range(args.customers)))

    total = args.rate * args.seconds
    latencies, statuses, errors = [], {}, []
    lock = threading.Lock()

    def one(i: int) -> None:
        cid = customers[i % len(customers)]
        t0 = time.perf_counter()
        try:
            r = client.post("/payments", headers={"X-Role": "customer", "X-Actor-Id": str(cid),
                                                  "Idempotency-Key": uuid.uuid4().hex},
                            json={"customer_id": cid, "service_id": service, "amount": args.amount,
                                  "fields": {"meter_number": "123456"}})
            outcome = r.json().get("status", f"HTTP{r.status_code}")
        except Exception as exc:
            outcome = "ERROR"
            with lock:
                errors.append(repr(exc)[:100])
        dt = time.perf_counter() - t0
        with lock:
            latencies.append(dt)
            statuses[outcome] = statuses.get(outcome, 0) + 1

    print(f"firing {total} payments at {args.rate}/s for {args.seconds}s ...")
    start = time.perf_counter()
    with ThreadPoolExecutor(args.workers) as pool:
        for i in range(total):
            delay = start + i / args.rate - time.perf_counter()
            if delay > 0:
                time.sleep(delay)
            pool.submit(one, i)
    elapsed = time.perf_counter() - start

    for key, value in old.items():
        if key in ("velocity_max_payments", "daily_limit_basic", "max_payment"):
            client.put(f"/admin/config/{key}", headers=ADMIN, json={"value": value, "reason": "load test restore"})

    latencies.sort()
    completed = statuses.get("COMPLETED", 0)
    result = {
        "target_rate_per_second": args.rate, "duration_seconds": args.seconds, "payments_sent": total,
        "elapsed_seconds": round(elapsed, 1), "completed": completed, "statuses": statuses,
        "achieved_completed_per_second": round(completed / elapsed, 1),
        "latency_p50_ms": round(statistics.median(latencies) * 1000, 1),
        "latency_p95_ms": round(latencies[int(len(latencies) * 0.95) - 1] * 1000, 1),
        "latency_max_ms": round(latencies[-1] * 1000, 1), "errors": len(errors), "sample_errors": errors[:3],
        "target_met": completed >= 0.99 * total and elapsed <= args.seconds * 1.05,
    }
    print(json.dumps(result, indent=2))
    with open("loadtest-result.json", "w") as f:
        json.dump(result, f, indent=2)


if __name__ == "__main__":
    main()
