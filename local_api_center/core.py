"""core.run_claude — single SDK entry point.

Per PLAN §6.1. Every other front-end (cli.py ask-claude, server.py proxy,
sdk.py shim) goes through this function so behavior, error mapping, logging,
and concurrency are defined in exactly one place.

Implementation rides on `claude_agent_sdk.query()` (not raw subprocess) since
upstream already wraps the subprocess details. Findings A/B (PRIOR_ART.md)
mean we never use `--bare` and we use `resume=<id>` for session continuation.
"""

from __future__ import annotations

import asyncio
import logging
import os
import time
import warnings
from dataclasses import dataclass, field
from typing import Any, Iterable

from local_api_center.errors import (
    ClaudeAuthError,
    ClaudeError,
    ClaudeRateLimitError,
    ClaudeTimeoutError,
)
from local_api_center.observability import log_call

logger = logging.getLogger(__name__)


# ---- public types ------------------------------------------------------------

@dataclass(frozen=True)
class ClaudeResult:
    """Output of a single run_claude() call.

    Field names map to PLAN §6.1. The Anthropic SDK shim re-exposes a
    Pydantic-shaped subset (sdk.Message + sdk.Usage); this dataclass is the
    internal canonical form.
    """
    text: str
    session_id: str | None
    model: str
    input_tokens: int
    output_tokens: int
    cache_read_tokens: int
    cache_creation_tokens: int
    cost_usd_equivalent: float
    stop_reason: str
    duration_ms: int
    raw: dict = field(default_factory=dict)


# ---- concurrency -------------------------------------------------------------

# Default 2 per PLAN §8 — tuned after Phase 0 benchmarking. Raise via env.
_MAX_CONCURRENCY = int(os.getenv("LOCAL_API_CENTER_MAX_CONCURRENCY", "2"))
_sem: asyncio.Semaphore | None = None


def _semaphore() -> asyncio.Semaphore:
    """Lazy: must be created inside an event loop."""
    global _sem
    if _sem is None:
        _sem = asyncio.Semaphore(_MAX_CONCURRENCY)
    return _sem


# ---- main entry point --------------------------------------------------------

async def run_claude(
    prompt: str,
    *,
    model: str = "sonnet",
    system: str | None = None,
    append_system: str | None = None,    # noqa: ARG001 — reserved (PLAN §6.1)
    session_id: str | None = None,
    resume: str | None = None,
    timeout: float = 300.0,
    max_budget_usd: float | None = None,  # noqa: ARG001 — passthrough only on Max
    fallback_model: str | None = "haiku",  # noqa: ARG001 — TODO wire when SDK supports
    bare: bool = False,                    # MUST stay False — Finding A
    persist_session: bool = False,         # noqa: ARG001 — reserved
    allowed_tools: Iterable[str] | None = None,
    json_schema: dict | None = None,       # noqa: ARG001 — reserved (PLAN §6.4 P14)
    extra_args: list[str] | None = None,   # noqa: ARG001 — reserved
) -> ClaudeResult:
    """Run a single Claude completion via the Agent SDK.

    Returns a ClaudeResult. Raises typed `ClaudeError` subclasses (auth, rate
    limit, timeout) on failure — never returns an error result.
    """
    if bare:
        # Finding A: --bare strips auth. Defending the invariant explicitly so
        # someone enabling it later sees the reason in the traceback.
        raise ValueError(
            "core.run_claude(bare=True) is unsupported: --bare strips "
            "authentication (PRIOR_ART.md Finding A). Use bare=False."
        )

    from claude_agent_sdk import query, ClaudeAgentOptions

    options = ClaudeAgentOptions(max_turns=1)
    options.model = model
    # SDK system_prompt accepts: str | {"type":"preset","preset":...} | None.
    # Anthropic-API-shaped clients want plain-model behavior, not Claude Code
    # agent persona, so pass user's system as a plain string OR leave None.
    # Upstream was wrong here — {"type":"text",...} is silently ignored.
    if system is not None:
        options.system_prompt = system

    if allowed_tools:
        options.allowed_tools = list(allowed_tools)
        options.permission_mode = "bypassPermissions"
    else:
        # Pure text-gen path: no tools available. Safe under bypassPermissions.
        options.allowed_tools = []

    # Finding B: SDK has separate session_id (create-with-id) and resume (continue).
    if resume is not None:
        options.resume = resume
    elif session_id is not None:
        options.session_id = session_id

    started = time.monotonic()
    messages: list[Any] = []
    source = os.getenv("LOCAL_API_CENTER_SOURCE", "core")

    # Defensive: if ANTHROPIC_BASE_URL points at our own proxy, the bundled
    # `claude` subprocess would recurse into us forever. Strip both vars from
    # the SDK call's view of the environment.
    _shadowed: dict[str, str] = {}
    for var in ("ANTHROPIC_BASE_URL", "ANTHROPIC_API_KEY"):
        if var in os.environ:
            _shadowed[var] = os.environ.pop(var)

    async def _drain() -> None:
        async for msg in query(prompt=prompt, options=options):
            messages.append(msg)

    try:
        try:
            async with _semaphore():
                try:
                    await asyncio.wait_for(_drain(), timeout=timeout)
                except asyncio.TimeoutError as e:
                    raise ClaudeTimeoutError(f"timeout after {timeout}s") from e
                except Exception as e:
                    _reraise_typed(e)

            duration_ms = int((time.monotonic() - started) * 1000)
            result = _assemble_result(messages, model=model, duration_ms=duration_ms)
        except ClaudeError as e:
            duration_ms = int((time.monotonic() - started) * 1000)
            log_call(
                source=source, model=model, prompt=prompt,
                duration_ms=duration_ms, error=f"{type(e).__name__}: {e}",
            )
            raise
    finally:
        # Restore env vars so callers see no side effect.
        for var, val in _shadowed.items():
            os.environ[var] = val

    log_call(
        source=source, model=result.model, prompt=prompt,
        input_tokens=result.input_tokens, output_tokens=result.output_tokens,
        cost_usd=result.cost_usd_equivalent, duration_ms=result.duration_ms,
    )
    return result


# ---- helpers -----------------------------------------------------------------

def _reraise_typed(exc: BaseException) -> None:
    """Map SDK / runtime exceptions onto our typed hierarchy."""
    msg = str(exc).lower()
    if "not logged in" in msg or "log in" in msg or "auth" in msg and "fail" in msg:
        raise ClaudeAuthError(str(exc)) from exc
    if "rate limit" in msg or "rate-limit" in msg or "429" in msg:
        raise ClaudeRateLimitError(str(exc)) from exc
    raise ClaudeError(str(exc)) from exc


def _get(obj: Any, key: str, default: Any = None) -> Any:
    """Read attr or dict key — SDK returns either."""
    if isinstance(obj, dict):
        return obj.get(key, default)
    return getattr(obj, key, default)


def _assemble_result(messages: list[Any], *, model: str, duration_ms: int) -> ClaudeResult:
    """Pull text + usage out of the SDK message stream into a ClaudeResult."""
    text_parts: list[str] = []
    session_id: str | None = None
    stop_reason = "end_turn"
    usage: dict[str, int] = {
        "input_tokens": 0, "output_tokens": 0,
        "cache_creation_input_tokens": 0, "cache_read_input_tokens": 0,
    }
    cost_usd = 0.0
    raw_result: dict = {}
    is_error = False
    error_message: str | None = None

    for m in messages:
        mtype = _get(m, "type") or _get(m, "subtype")
        if mtype == "assistant":
            for block in _get(m, "content", []) or []:
                t = _get(block, "text")
                if t:
                    text_parts.append(t)
        elif _get(m, "subtype") == "success" or mtype == "result":
            # ResultMessage: authoritative end-of-turn payload.
            session_id = _get(m, "session_id") or session_id
            stop_reason = _get(m, "stop_reason") or stop_reason
            cost_usd = float(_get(m, "total_cost_usd", 0) or 0)
            u = _get(m, "usage", {}) or {}
            for k in usage:
                usage[k] = int(_get(u, k, 0) or 0)
            r = _get(m, "result")
            if r and not text_parts:
                text_parts.append(r)
            raw_result = m if isinstance(m, dict) else {"_repr": repr(m)}
            if _get(m, "is_error"):
                is_error = True
                error_message = _get(m, "error_message") or _get(m, "result") or "unknown"

    if is_error:
        if error_message and ("not logged in" in error_message.lower() or "log in" in error_message.lower()):
            raise ClaudeAuthError(error_message)
        if error_message and "rate" in error_message.lower() and "limit" in error_message.lower():
            raise ClaudeRateLimitError(error_message)
        raise ClaudeError(error_message or "unknown SDK error")

    return ClaudeResult(
        text="".join(text_parts).strip(),
        session_id=session_id,
        model=model,
        input_tokens=usage["input_tokens"],
        output_tokens=usage["output_tokens"],
        cache_read_tokens=usage["cache_read_input_tokens"],
        cache_creation_tokens=usage["cache_creation_input_tokens"],
        cost_usd_equivalent=cost_usd,
        stop_reason=stop_reason,
        duration_ms=duration_ms,
        raw=raw_result,
    )


# ---- doctor helper -----------------------------------------------------------

async def health_check(timeout: float = 20.0) -> ClaudeResult:
    """Used by `local-api-center doctor`. Sends 'pong' through the full path."""
    return await run_claude("say pong in one word", model="haiku", timeout=timeout)


__all__ = ["ClaudeResult", "run_claude", "health_check"]
