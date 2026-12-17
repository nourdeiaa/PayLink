import os

if os.environ.get("TEST_DATABASE_URL"):
    os.environ["DATABASE_URL"] = os.environ["TEST_DATABASE_URL"]

import pytest
from fastapi.testclient import TestClient

import app.models
import app.modules.catalog.models
import app.modules.payments.models
from app.db import Base, get_engine, new_session
from app.main import app
from app.modules.catalog.models import Service


@pytest.fixture
def session():
    engine = get_engine()
    Base.metadata.drop_all(engine)
    Base.metadata.create_all(engine)
    db = new_session()
    db.add(Service(code="DEFAULT", name="Default", callback_url="http://callback.invalid"))
    db.commit()
    try:
        yield db
    finally:
        db.rollback()
        db.close()


@pytest.fixture
def client(session):
    with TestClient(app) as test_client:
        yield test_client
