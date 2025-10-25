"""Pytest fixtures for memorization_agent tests.

Provides centralized path management to avoid hardcoded paths.
"""
from __future__ import annotations

from pathlib import Path
import pytest


@pytest.fixture(scope="session")
def project_root() -> Path:
    """Return project root directory.

    Computed from this file's location:
    tests/conftest.py -> tests -> memorization_agent -> modules -> project_root
    """
    return Path(__file__).parent.parent.parent.parent


@pytest.fixture(scope="session")
def memorization_agent_dir(project_root: Path) -> Path:
    """Return memorization_agent module directory."""
    return project_root / "modules" / "memorization_agent"


@pytest.fixture(scope="session")
def config_dir(memorization_agent_dir: Path) -> Path:
    """Return memorization_agent config directory."""
    return memorization_agent_dir / "config"


@pytest.fixture(scope="session")
def test_dir(memorization_agent_dir: Path) -> Path:
    """Return memorization_agent tests directory."""
    return memorization_agent_dir / "tests"