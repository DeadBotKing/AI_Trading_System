"""Smoke tests for repository package metadata."""

import tomllib
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]


def test_project_metadata_is_defined() -> None:
    metadata = tomllib.loads((ROOT / "pyproject.toml").read_text(encoding="utf-8"))
    project = metadata["project"]

    assert project["name"] == "ai-trading-system"
    assert project["version"] == "0.1.0"
    assert project["requires-python"] == ">=3.11,<3.14"


def test_v1_is_explicitly_demo_only_in_environment_template() -> None:
    env_template = (ROOT / ".env.example").read_text(encoding="utf-8")
    assert "TRADING_MODE=demo" in env_template
    assert "LIVE_TRADING_ENABLED=false" in env_template
    assert "REDIS_URL" not in env_template
