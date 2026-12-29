"""SQLAlchemy PostgreSQL engine configuration tests."""

import pytest
from app.data.db import build_engine


def test_build_engine_applies_bounded_pool_settings(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("DATABASE_POOL_SIZE", "3")
    monkeypatch.setenv("DATABASE_MAX_OVERFLOW", "2")
    engine = build_engine("postgresql+psycopg://user:password@127.0.0.1:5432/test_db")
    try:
        assert engine.pool.size() == 3
        assert engine.pool._max_overflow == 2  # type: ignore[attr-defined]
    finally:
        engine.dispose()


def test_build_engine_accepts_explicit_pool_settings() -> None:
    engine = build_engine(
        "postgresql+psycopg://user:password@127.0.0.1:5432/test_db",
        pool_size=2,
        max_overflow=0,
    )
    try:
        assert engine.pool.size() == 2
        assert engine.pool._max_overflow == 0  # type: ignore[attr-defined]
    finally:
        engine.dispose()


def test_build_engine_rejects_invalid_pool_settings() -> None:
    with pytest.raises(ValueError, match="DATABASE_POOL_SIZE"):
        build_engine(
            "postgresql+psycopg://user:password@127.0.0.1:5432/test_db",
            pool_size=0,
            max_overflow=0,
        )
