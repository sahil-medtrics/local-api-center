"""Typed exception hierarchy for local-api-center.

Per PLAN §6.2. Used by core.run_claude, sdk.Anthropic, and the FastAPI proxy
(which maps these to Anthropic-shaped error envelopes per §6.5 P1).
"""

from __future__ import annotations


class ClaudeError(Exception):
    """Base — never raised directly; catch-all in proxy maps to HTTP 500."""


class ClaudeAuthError(ClaudeError):
    """Detected via stderr 'log in' / SDK auth failure. Proxy → 401."""


class ClaudeRateLimitError(ClaudeError):
    """Detected via stream-json rate_limit_event or stderr. Proxy → 429."""


class ClaudeTimeoutError(ClaudeError):
    """asyncio.wait_for / subprocess timeout. Proxy → 504."""


class ClaudeBudgetError(ClaudeError):
    """--max-budget-usd exceeded. Proxy → 402 (informational on Max plan)."""


class ClaudeCLINotFound(ClaudeError):
    """`claude` not on PATH. Proxy → 503."""


class ClaudeCLIVersionMismatch(ClaudeError):
    """Detected version < MIN_CLI_VERSION. Proxy → 503."""


class ClaudeUnsupportedFeatureError(ClaudeError):
    """Tool use, vision, files, batch, embeddings. Proxy → 400."""


__all__ = [
    "ClaudeError",
    "ClaudeAuthError",
    "ClaudeRateLimitError",
    "ClaudeTimeoutError",
    "ClaudeBudgetError",
    "ClaudeCLINotFound",
    "ClaudeCLIVersionMismatch",
    "ClaudeUnsupportedFeatureError",
]
