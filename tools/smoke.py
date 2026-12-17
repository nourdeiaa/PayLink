import argparse
import time
import uuid

import httpx


def request(client: httpx.Client, method: str, path: str, **kwargs) -> httpx.Response:
    response = client.request(method, path, **kwargs)
    response.raise_for_status()
    return response


def wait_for_api(client: httpx.Client, attempts: int = 20, delay: float = 0.5) -> None:
    for attempt in range(attempts):
        try:
            response = request(client, "GET", "/health")
            if response.json() == {"status": "healthy"}:
                return
        except (httpx.HTTPError, ValueError):
            if attempt == attempts - 1:
                raise
        time.sleep(delay)


def run_smoke(base_url: str) -> None:
    phone = str(100000000000 + (uuid.uuid4().int % 900000000000))
    with httpx.Client(base_url=base_url, timeout=10.0) as client:
        wait_for_api(client)

        root = request(client, "GET", "/")
        assert root.json() == {"message": "PayLink application is running"}

        customer = request(
            client,
            "POST",
            "/customers",
            json={
                "name": "Smoke Test Customer",
                "phone": phone,
                "password": "smoke-password",
            },
        )
        assert customer.status_code == 201
        customer_id = customer.json()["id"]
        customer_headers = {"X-Role": "customer", "X-Actor-Id": str(customer_id)}

        topup = request(
            client,
            "POST",
            f"/customers/{customer_id}/topups",
            headers=customer_headers,
            json={"amount": "25.00", "method": "CARD", "card_number": "4111111111111111"},
        )
        assert topup.status_code == 201

        wallet = request(client, "GET", f"/customers/{customer_id}/wallet", headers=customer_headers)
        assert wallet.json() == {"available": "25.00", "held": "0.00"}

        transactions = request(
            client,
            "GET",
            f"/customers/{customer_id}/transactions",
            headers=customer_headers,
        )
        entries = transactions.json()
        assert len(entries) == 1
        assert entries[0]["entry_type"] == "TOPUP"
        assert entries[0]["amount"] == "25.00"

    print("Smoke test passed")


def main() -> None:
    parser = argparse.ArgumentParser(description="Run PayLink deployment smoke tests")
    parser.add_argument("--base", required=True, help="Base URL for the PayLink API")
    args = parser.parse_args()
    run_smoke(args.base.rstrip("/"))


if __name__ == "__main__":
    main()
