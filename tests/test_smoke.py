"""Minimal smoke tests for the v0.1.0 surface.

Live-API tests are gated behind LOCAL_API_CENTER_E2E=1 because they need a
working Claude Code login. The default suite is offline-safe.
"""
from __future__ import annotations

import os
import pytest


# ---- offline tests (always run) ---------------------------------------------

def test_package_imports():
    import local_api_center
    assert local_api_center.__version__
    assert local_api_center.MIN_CLI_VERSION == "2.1.122"
    assert local_api_center.unsafe_allow_tools is False


def test_errors_hierarchy():
    from local_api_center.errors import (
        ClaudeError, ClaudeAuthError, ClaudeRateLimitError,
        ClaudeTimeoutError, ClaudeUnsupportedFeatureError,
    )
    for exc in (ClaudeAuthError, ClaudeRateLimitError, ClaudeTimeoutError, ClaudeUnsupportedFeatureError):
        assert issubclass(exc, ClaudeError)


def test_observability_roundtrip(tmp_path, monkeypatch):
    db = tmp_path / "calls.sqlite"
    monkeypatch.setenv("LOCAL_API_CENTER_DB", str(db))
    # Force re-init by reloading the module so it picks up the env var.
    import importlib, local_api_center.observability as obs
    importlib.reload(obs)
    obs.log_call(source="test", model="haiku", prompt="hello", input_tokens=3, output_tokens=5)
    rows = obs.recent(limit=10)
    assert len(rows) == 1
    assert rows[0]["source"] == "test"
    assert rows[0]["input_tokens"] == 3
    # Hash-only — never the prompt
    assert "hello" not in str(rows[0])


def test_sdk_shim_rejects_async_anthropic():
    from local_api_center import AsyncAnthropic
    with pytest.raises(NotImplementedError, match="AsyncAnthropic"):
        AsyncAnthropic()


def test_sdk_shim_rejects_tools_without_optin():
    from local_api_center import Anthropic
    c = Anthropic()
    with pytest.raises(NotImplementedError, match="tool"):
        c.messages.create(
            model="haiku", max_tokens=10,
            messages=[{"role": "user", "content": "hi"}],
            tools=[{"name": "Bash"}],
        )


def test_proxy_stop_reason_mapping_unknown_to_end_turn():
    from local_api_center.server import _map_stop_reason
    assert _map_stop_reason("end_turn") == "end_turn"
    assert _map_stop_reason("max_tokens") == "max_tokens"
    assert _map_stop_reason("something_unknown") == "end_turn"
    assert _map_stop_reason(None) == "end_turn"


def test_proxy_app_routes_minimal():
    """Only the four target routes are exposed — no leaked upstream surface."""
    from local_api_center.server import app
    paths = {r.path for r in app.routes if hasattr(r, "path")}
    assert "/v1/messages" in paths
    assert "/v1/health" in paths
    assert "/v1/version" in paths
    assert "/v1/usage" in paths
    # Stripped upstream routes — must NOT appear.
    for stripped in ("/v1/chat/completions", "/v1/mcp/servers", "/v1/tools/config", "/v1/debug/request"):
        assert stripped not in paths, f"upstream route leaked: {stripped}"


# ---- live tests (gated) ------------------------------------------------------

E2E = os.getenv("LOCAL_API_CENTER_E2E") == "1"
e2e_only = pytest.mark.skipif(not E2E, reason="set LOCAL_API_CENTER_E2E=1 to run live-API tests")


@e2e_only
def test_live_health_check():
    """Real round-trip through core.run_claude. Needs `claude /login`."""
    import asyncio
    from local_api_center.core import health_check
    result = asyncio.run(health_check(timeout=30.0))
    assert "pong" in result.text.lower()
    assert result.duration_ms > 0
