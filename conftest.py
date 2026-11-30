"""Project-wide pytest fixtures."""

import pytest
from django.core.cache import cache
from rest_framework.test import APIClient

DEFAULT_PASSWORD = "test-pass-12345"


@pytest.fixture(autouse=True)
def _clear_cache():
    """Reset the cache around every test.

    DRF throttling and OTP codes both live in the cache; without this they
    bleed across tests and trip rate limits / stale-code checks in unrelated
    cases. Clearing before and after keeps each test isolated.
    """
    cache.clear()
    yield
    cache.clear()


@pytest.fixture(autouse=True)
def _recordings_dir(tmp_path, settings):
    """Recordings are real files; keep every test's in its own temp dir."""
    settings.RECORDINGS_DIR = tmp_path / "recordings"


@pytest.fixture
def api_client():
    return APIClient()
