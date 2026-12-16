from collections.abc import Iterator

from sqlalchemy import create_engine
from sqlalchemy.orm import DeclarativeBase, Session, sessionmaker

from app.config import settings


class Base(DeclarativeBase):
    pass


_state: dict = {"url": None, "engine": None, "maker": None}


def get_engine():
    import app.models  # noqa: F401  (register every table, also for seed/worker processes)

    url = settings.database_url
    if _state["url"] != url:
        if _state["engine"] is not None:
            _state["engine"].dispose()
        _state["engine"] = create_engine(url, pool_size=20, max_overflow=30, pool_pre_ping=True)
        _state["maker"] = sessionmaker(bind=_state["engine"], expire_on_commit=False)
        _state["url"] = url
    return _state["engine"]


def new_session() -> Session:
    get_engine()
    return _state["maker"]()


def get_session() -> Iterator[Session]:
    session = new_session()
    try:
        yield session
    finally:
        session.close()
