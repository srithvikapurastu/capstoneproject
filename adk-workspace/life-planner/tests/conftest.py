# Copyright 2026 Google LLC
#
# Licensed under the Apache License, Version 2.0 (the "License");
# you may not use this file except in compliance with the License.
# You may obtain a copy of the License at
#
#     https://www.apache.org/licenses/LICENSE-2.0
#
# Unless required by applicable law or agreed to in writing, software
# distributed under the License is distributed on an "AS IS" BASIS,
# WITHOUT WARRANTIES OR CONDITIONS OF ANY KIND, either express or implied.
# See the License for the specific language governing permissions and
# limitations under the License.

import os
import pytest
from dotenv import load_dotenv

# Load env variables for tests
load_dotenv()

# ---------------------------------------------------------------------------
# Skip integration tests that require a live Gemini API key.
#
# To run integration tests, ensure a valid GOOGLE_API_KEY is set in .env.
# Set SKIP_LIVE_TESTS=1 to explicitly skip regardless of key presence.
# ---------------------------------------------------------------------------

def _api_key_is_available() -> bool:
    """Return True only if a non-empty GOOGLE_API_KEY is present."""
    key = os.environ.get("GOOGLE_API_KEY", "").strip()
    return bool(key)


def _gcp_credentials_are_available() -> bool:
    """Return True if GCP default credentials can be loaded successfully."""
    try:
        import google.auth
        google.auth.default()
        return True
    except Exception:
        return False


def pytest_configure(config):
    """Register custom markers so they are recognized by pytest."""
    config.addinivalue_line(
        "markers",
        "requires_api_key: skip test when GOOGLE_API_KEY is absent or SKIP_LIVE_TESTS=1",
    )


def pytest_collection_modifyitems(config, items):
    """Auto-skip any test in tests/integration/ when the API key is unavailable."""
    skip_live = os.environ.get("SKIP_LIVE_TESTS", "").lower() in ("1", "true", "yes")
    skip_reason = pytest.mark.skip(
        reason="Live API key not available. Set a valid GOOGLE_API_KEY in .env to run integration tests."
    )
    skip_gcp_reason = pytest.mark.skip(
        reason="GCP credentials not available. Skip AgentEngineApp template tests."
    )

    for item in items:
        # Skip AgentEngineApp template tests if GCP credentials are not available
        if "test_agent_runtime_app.py" in str(item.fspath):
            if not _gcp_credentials_are_available():
                item.add_marker(skip_gcp_reason)
                continue

        # Skip anything inside the integration test directory
        if "integration" in str(item.fspath):
            if skip_live or not _api_key_is_available():
                item.add_marker(skip_reason)
        # Also honour the explicit @pytest.mark.requires_api_key marker
        elif "requires_api_key" in item.keywords:
            if skip_live or not _api_key_is_available():
                item.add_marker(skip_reason)
