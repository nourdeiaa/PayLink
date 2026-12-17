"""OpenAPI documentation: at least 20 REST endpoints, all documented and tagged."""


def test_at_least_20_documented_endpoints(client):
    spec = client.get("/openapi.json").json()
    operations = [(m, p, op) for p, item in spec["paths"].items() for m, op in item.items()]
    assert len(operations) >= 20
    untagged = [(m, p) for m, p, op in operations if not op.get("tags")]
    assert untagged == []


def test_swagger_ui_and_openapi_are_served(client):
    assert client.get("/docs").status_code == 200
    assert client.get("/openapi.json").json()["info"]["title"] == "PayLink API"


def test_errors_are_json_with_a_code_and_message(client):
    r = client.get("/customers/9999", headers={"X-Role": "admin"})
    assert r.status_code == 404 and set(r.json()) == {"error", "message"}
    assert client.get("/customers/1", headers={"X-Role": "hacker"}).status_code == 401
