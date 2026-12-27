"""Convenience API for the PostgreSQL-backed durable job queue."""

from app.data.repositories import DurableJobRepository

__all__ = ["DurableJobRepository"]
