import os
from collections.abc import Iterator
from functools import lru_cache

from sqlalchemy import Engine, create_engine
from sqlalchemy.orm import DeclarativeBase, Session


class Base(DeclarativeBase):
    pass


@lru_cache
def get_engine() -> Engine:
    """Create the engine on first use so importing the app needs no database."""
    url = os.environ.get("DATABASE_URL")
    if not url:
        raise RuntimeError("Set DATABASE_URL to connect to the database")
    return create_engine(url, pool_pre_ping=True)


def get_db() -> Iterator[Session]:
    """FastAPI dependency: one session per request.

    Code using it commits explicitly; the session is closed afterwards.
    """
    with Session(get_engine()) as session:
        yield session
