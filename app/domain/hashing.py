"""Canonical hashing helpers for immutable domain payloads."""

from __future__ import annotations

import hashlib
import json
from typing import Any

from pydantic import BaseModel


def canonical_payload_sha256(payload: dict[str, Any]) -> str:
    """Hash a JSON-compatible mapping with stable key ordering and separators."""
    encoded = json.dumps(
        payload,
        sort_keys=True,
        separators=(",", ":"),
        ensure_ascii=False,
    ).encode("utf-8")
    return hashlib.sha256(encoded).hexdigest()


def model_payload_sha256(model: BaseModel) -> str:
    """Hash a Pydantic model's complete JSON-mode representation."""
    return canonical_payload_sha256(model.model_dump(mode="json"))
