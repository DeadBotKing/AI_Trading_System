"""SQLAlchemy engine and session construction."""

from collections.abc import Iterator
from contextlib import contextmanager

from sqlalchemy import Engine, create_engine
from sqlalchemy.orm import Session, sessionmaker

from app.core.settings import DatabasePoolSettings


def build_engine(
    database_url: str,
    *,
    echo: bool = False,
    pool_size: int | None = None,
    max_overflow: int | None = None,
) -> Engine:
    if not database_url.startswith("postgresql+psycopg://"):
        raise ValueError("M2 requires a PostgreSQL psycopg URL")
    defaults = (
        DatabasePoolSettings.from_env()
        if pool_size is None or max_overflow is None
        else DatabasePoolSettings(pool_size=pool_size, max_overflow=max_overflow)
    )
    settings = DatabasePoolSettings(
        pool_size=defaults.pool_size if pool_size is None else pool_size,
        max_overflow=defaults.max_overflow if max_overflow is None else max_overflow,
    )
    return create_engine(
        database_url,
        echo=echo,
        pool_pre_ping=True,
        pool_recycle=1800,
        pool_size=settings.pool_size,
        max_overflow=settings.max_overflow,
    )


def build_session_factory(engine: Engine) -> sessionmaker[Session]:
    return sessionmaker(bind=engine, autoflush=False, expire_on_commit=False)


@contextmanager
def session_scope(factory: sessionmaker[Session]) -> Iterator[Session]:
    session = factory()
    try:
        yield session
        session.commit()
    except Exception:
        session.rollback()
        raise
    finally:
        session.close()
