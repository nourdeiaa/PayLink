from fastapi.testclient import TestClient

from app.main import app


def test_home_and_health_need_no_database():
    client = TestClient(app)
    assert client.get("/").json()["message"] == "PayLink application is running"
    assert client.get("/health").json() == {"status": "healthy"}
