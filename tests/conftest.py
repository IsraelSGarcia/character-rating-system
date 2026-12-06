"""Pytest configuration and environment safety enforcement.

Strictly protects the production database (data/characters.db) against accidental
reads, writes, or modifications during automated tests and scripts.
"""

import os
from pathlib import Path
import pytest


@pytest.fixture(autouse=True, scope="session")
def enforce_test_environment_safety():
    """Ensure pytest sets explicit test environment flags and blocks live DB mutations."""
    os.environ["CHARACTER_RATING_TESTING"] = "1"
    os.environ["CHARACTER_RATING_BLOCK_LIVE_DB"] = "1"
    yield
