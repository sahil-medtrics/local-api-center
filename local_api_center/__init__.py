"""local-api-center — Claude Max → local-AI bridge.

Exposes Anthropic-shaped API surface that routes to the Claude Code CLI via
the official Claude Agent SDK, so projects expecting `ANTHROPIC_API_KEY` can
use a Max subscription instead.

See PLAN.md and PRIOR_ART.md in the repo root for design context.
"""

__version__ = "0.1.0"

# Security gate per PLAN §6.5 P10 / locked decision.
# Set True to allow tool grants through the SDK shim. Off by default — tools
# under bypassPermissions = unprompted local execution. The HTTP proxy
# hard-rejects tool requests regardless of this flag.
unsafe_allow_tools: bool = False

# Pinned in §15 (locked decision 2026-04-29). doctor fails fast below this.
MIN_CLI_VERSION = "2.1.122"


def __getattr__(name: str):
    """Lazy re-exports — keep `pydantic` and FastAPI off the import path of
    consumers who only use core.run_claude / errors / observability.
    """
    if name in ("Anthropic", "AsyncAnthropic", "Message", "Usage", "ContentBlock"):
        from local_api_center import sdk
        return getattr(sdk, name)
    raise AttributeError(f"module 'local_api_center' has no attribute {name!r}")
