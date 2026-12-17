"""Test fixtures.

* PostgreSQL is REQUIRED (row locks and concurrency are part of what is tested).
  Default: postgresql://paylink:paylink@localhost:5432/paylink_test  (override with TEST_DATABASE_URL)
  Quick start:  docker compose up -d db   then create the database:  see README.
* The three mock billers and the PayLink app itself are started as real HTTP servers on random
  ports, so timeouts, XML, HMAC signatures and callbacks are exercised for real.
"""

import os
import socket
import threading
import time

import httpx
import pytest
import uvicorn
from fastapi.testclient import TestClient
from sqlalchemy import text

os.environ["DATABASE_URL"] = os.environ.get(
    "TEST_DATABASE_URL", "postgresql://paylink:paylink@localhost:5432/paylink_test"
)
os.environ.setdefault("PASSWORD_HASH_ITERATIONS", "1000")
os.environ.setdefault("EVENT_DISPATCH", "inline")



def _ensure_test_database():
    """Create the test database when it does not exist yet (works with `docker compose up -d db`)."""
    from sqlalchemy import create_engine
    url = os.environ["DATABASE_URL"].replace("postgresql://", "postgresql+psycopg://", 1)
    try:
        create_engine(url).connect().close()
    except Exception:
        base, name = url.rsplit("/", 1)
        admin = create_engine(base + "/postgres", isolation_level="AUTOCOMMIT")
        with admin.connect() as conn:
            conn.execute(text(f"CREATE DATABASE {name}"))
        admin.dispose()


_ensure_test_database()

from app import seed  # noqa: E402
from app.bootstrap import bootstrap  # noqa: E402
from app.db import Base, get_engine, new_session  # noqa: E402
from app.main import app  # noqa: E402
from app.models import *  # noqa: E402,F401,F403
from app.modules.events import service as events  # noqa: E402
from app.modules.notifications import providers  # noqa: E402
from mock_billers.aquaco.main import app as aquaco_app  # noqa: E402
from mock_billers.electroco.main import app as electroco_app  # noqa: E402
from mock_billers.topupnet.main import app as topupnet_app  # noqa: E402


def _free_port() -> int:
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        return s.getsockname()[1]


class _Server:
    def __init__(self, asgi_app):
        self.port = _free_port()
        self.url = f"http://127.0.0.1:{self.port}"
        config = uvicorn.Config(asgi_app, host="127.0.0.1", port=self.port, log_level="error")
        self.server = uvicorn.Server(config)
        self.thread = threading.Thread(target=self.server.run, daemon=True)

    def start(self):
        self.thread.start()
        for _ in range(100):
            if self.server.started:
                return self
            time.sleep(0.05)
        raise RuntimeError("test server did not start")

    def stop(self):
        self.server.should_exit = True
        self.thread.join(timeout=5)

    def behavior(self, **values):
        httpx.post(f"{self.url}/admin/behavior", json=values, timeout=5).raise_for_status()

    def reset(self):
        httpx.post(f"{self.url}/admin/reset", timeout=5).raise_for_status()

    def settlement_csv(self) -> str:
        return httpx.get(f"{self.url}/admin/settlement.csv", timeout=5).text


class Mocks:
    def __init__(self, electroco, aquaco, topupnet):
        self.electroco, self.aquaco, self.topupnet = electroco, aquaco, topupnet

    def reset(self):
        for m in (self.electroco, self.aquaco, self.topupnet):
            m.reset()
        # fast defaults for tests: AquaCo is normally 2-4 s, TopUpNet calls back after minutes
        self.aquaco.behavior(delay=0)
        self.topupnet.behavior(send_callbacks=False)


@pytest.fixture(scope="session")
def servers():
    mocks = Mocks(_Server(electroco_app).start(), _Server(aquaco_app).start(), _Server(topupnet_app).start())
    paylink = _Server(app).start()
    os.environ["ELECTROCO_URL"] = mocks.electroco.url
    os.environ["AQUACO_URL"] = mocks.aquaco.url
    os.environ["TOPUPNET_URL"] = mocks.topupnet.url
    os.environ["CALLBACK_BASE_URL"] = paylink.url
    yield mocks, paylink
    for s in (mocks.electroco, mocks.aquaco, mocks.topupnet, paylink):
        s.stop()


@pytest.fixture(scope="session")
def schema():
    engine = get_engine()
    Base.metadata.drop_all(engine)
    Base.metadata.create_all(engine)
    yield
    engine.dispose()


@pytest.fixture
def mocks(servers):
    m, _ = servers
    m.reset()
    return m


@pytest.fixture
def paylink_server(servers):
    return servers[1]


@pytest.fixture
def session(schema, mocks):
    engine = get_engine()
    tables = ", ".join(t.name for t in Base.metadata.sorted_tables)
    with engine.begin() as conn:
        conn.execute(text(f"TRUNCATE TABLE {tables} RESTART IDENTITY CASCADE"))
    events.clear_subscribers()
    bootstrap()
    providers.reset_providers()
    os.environ["ELECTROCO_API_VERSION"] = os.environ.get("TEST_ELECTROCO_VERSION", "v2")
    s = new_session()
    seed.seed_catalog(s)
    yield s
    s.close()


@pytest.fixture
def client(session):
    return TestClient(app)
