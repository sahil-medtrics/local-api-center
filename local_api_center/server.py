"""FastAPI proxy — Anthropic-shaped HTTP surface backed by core.run_claude.

Per PLAN §6.5. Loopback-only by design (no auth). Routes:
- POST /v1/messages — non-streaming today; streaming lands in T9.
- GET  /v1/health
- GET  /v1/version
- GET  /v1/usage  — stub until T11/T12.

Tool grants are hard-rejected at the boundary [PLAN §6.5 P10]. All errors
are emitted in the Anthropic envelope shape [PLAN §6.5 P1]. Replaces the
upstream `main.py` for v0; that file is retired by importing this module
under `local_api_center.main`.
"""

from __future__ import annotations

import logging
import uuid
from typing import Any, Optional, Union, Literal, List, Dict

from fastapi import FastAPI, HTTPException, Request
from fastapi.responses import JSONResponse
from fastapi.exceptions import RequestValidationError
from pydantic import BaseModel, Field

from local_api_center import __version__
from local_api_center.core import run_claude
from local_api_center.errors import (
    ClaudeAuthError,
    ClaudeBudgetError,
    ClaudeCLINotFound,
    ClaudeCLIVersionMismatch,
    ClaudeError,
    ClaudeRateLimitError,
    ClaudeTimeoutError,
    ClaudeUnsupportedFeatureError,
)

logger = logging.getLogger(__name__)


# ---- Pydantic request/response shapes ---------------------------------------

class AnthropicTextBlock(BaseModel):
    type: Literal["text"] = "text"
    text: str


class AnthropicMessage(BaseModel):
    role: Literal["user", "assistant"]
    content: Union[str, List[AnthropicTextBlock]]


class AnthropicUsage(BaseModel):
    """PLAN §6.4 P5 — Anthropic-shape usage field names, pinned."""
    input_tokens: int = 0
    output_tokens: int = 0
    cache_creation_input_tokens: int = 0
    cache_read_input_tokens: int = 0
    service_tier: Optional[str] = None


class AnthropicMessagesRequest(BaseModel):
    """Subset of Anthropic Messages API. Extras are silently accepted."""

    model_config = {"extra": "allow"}  # accept unknown fields (warn-once at handler)

    model: str
    messages: List[AnthropicMessage]
    max_tokens: int = Field(default=4096)
    system: Union[str, List[Dict[str, Any]], None] = None
    stream: bool = False
    # Hard-rejected by handler per PLAN §6.5 P10 if non-empty.
    tools: Optional[List[Dict[str, Any]]] = None
    tool_choice: Optional[Dict[str, Any]] = None


class AnthropicMessagesResponse(BaseModel):
    id: str = Field(default_factory=lambda: f"msg_{uuid.uuid4().hex}")
    type: Literal["message"] = "message"
    role: Literal["assistant"] = "assistant"
    content: List[AnthropicTextBlock]
    model: str
    stop_reason: Optional[str] = "end_turn"
    stop_sequence: Optional[str] = None
    usage: AnthropicUsage


# ---- error envelope mapping (PLAN §6.5 P1) ----------------------------------

_ERROR_MAP: dict[type, tuple[int, str]] = {
    ClaudeAuthError:             (401, "authentication_error"),
    ClaudeRateLimitError:        (429, "rate_limit_error"),
    ClaudeBudgetError:           (402, "billing_error"),
    ClaudeTimeoutError:          (504, "api_error"),
    ClaudeCLINotFound:           (503, "overloaded_error"),
    ClaudeCLIVersionMismatch:    (503, "overloaded_error"),
    ClaudeUnsupportedFeatureError: (400, "invalid_request_error"),
}


def _envelope(error_type: str, message: str) -> dict:
    return {"type": "error", "error": {"type": error_type, "message": message}}


def _envelope_response(status: int, error_type: str, message: str) -> JSONResponse:
    return JSONResponse(status_code=status, content=_envelope(error_type, message))


# ---- app ---------------------------------------------------------------------

app = FastAPI(
    title="local-api-center",
    version=__version__,
    description="Anthropic-shaped local proxy → Claude Code Max subscription",
    docs_url=None,  # keep the surface minimal; explicit GET /v1/* only
    redoc_url=None,
)


@app.exception_handler(ClaudeError)
async def _claude_error_handler(request: Request, exc: ClaudeError) -> JSONResponse:
    status, etype = _ERROR_MAP.get(type(exc), (500, "api_error"))
    return _envelope_response(status, etype, str(exc))


@app.exception_handler(RequestValidationError)
async def _validation_error_handler(
    request: Request, exc: RequestValidationError
) -> JSONResponse:
    return _envelope_response(400, "invalid_request_error", str(exc.errors()))


@app.exception_handler(HTTPException)
async def _http_error_handler(request: Request, exc: HTTPException) -> JSONResponse:
    detail = exc.detail
    if isinstance(detail, dict) and detail.get("type") == "error":
        return JSONResponse(status_code=exc.status_code, content=detail)
    msg = detail if isinstance(detail, str) else str(detail)
    fallback_type = "invalid_request_error" if 400 <= exc.status_code < 500 else "api_error"
    return _envelope_response(exc.status_code, fallback_type, msg)


# ---- routes ------------------------------------------------------------------

@app.get("/v1/health")
async def health() -> dict:
    return {"status": "ok", "version": __version__}


@app.get("/v1/version")
async def version() -> dict:
    return {"version": __version__, "name": "local-api-center"}


@app.get("/v1/usage")
async def usage(limit: int = 20) -> dict:
    """Recent calls from the SQLite log (PLAN §7). Hash-only — no prompt text."""
    from local_api_center.observability import recent
    return {"calls": recent(limit=min(max(limit, 1), 200))}


@app.post("/v1/messages", response_model=AnthropicMessagesResponse)
async def messages(req: AnthropicMessagesRequest) -> AnthropicMessagesResponse:
    """Non-streaming Anthropic Messages endpoint.

    Streaming (`stream=True`) returns 400 until T9 wires SSE translation.
    """
    # PLAN §6.5 P10: hard-reject tool grants at proxy boundary.
    if req.tools or req.tool_choice:
        raise ClaudeUnsupportedFeatureError(
            "tool use not supported via the local-api-center proxy"
        )

    if req.stream:
        # T9 will replace this with the streaming branch.
        raise ClaudeUnsupportedFeatureError(
            "stream=True not supported in v0 (T9 in EXECUTION_PLAN.md)"
        )

    # Build the prompt from messages. Single-turn for v0; multi-turn lands in T8
    # (session manager) and lets us pass resume=<id> via core.run_claude.
    last_user = next(
        (m for m in reversed(req.messages) if m.role == "user"), None
    )
    if last_user is None:
        raise ClaudeUnsupportedFeatureError("messages must contain at least one user turn")

    prompt = _flatten_content(last_user.content)
    history = [m for m in req.messages if m is not last_user]
    if history:
        # v0: flatten history into the prompt with role markers. T8 replaces this.
        rendered = []
        for m in history:
            rendered.append(f"{m.role.capitalize()}: {_flatten_content(m.content)}")
        rendered.append(f"User: {prompt}")
        prompt = "\n\n".join(rendered)

    system_prompt = _flatten_system(req.system)

    result = await run_claude(
        prompt,
        model=req.model,
        system=system_prompt,
        timeout=300.0,
    )

    return AnthropicMessagesResponse(
        content=[AnthropicTextBlock(text=result.text)],
        model=req.model,
        stop_reason=_map_stop_reason(result.stop_reason),
        usage=AnthropicUsage(
            input_tokens=result.input_tokens,
            output_tokens=result.output_tokens,
            cache_creation_input_tokens=result.cache_creation_tokens,
            cache_read_input_tokens=result.cache_read_tokens,
        ),
    )


# ---- helpers -----------------------------------------------------------------

def _flatten_content(content: Union[str, List[AnthropicTextBlock]]) -> str:
    if isinstance(content, str):
        return content
    return "\n".join(b.text for b in content if isinstance(b, AnthropicTextBlock))


def _flatten_system(system: Union[str, List[Dict[str, Any]], None]) -> Optional[str]:
    if system is None:
        return None
    if isinstance(system, str):
        return system
    parts = []
    for block in system:
        text = block.get("text") if isinstance(block, dict) else getattr(block, "text", None)
        if text:
            parts.append(text)
    return "\n\n".join(parts) if parts else None


_STOP_REASONS = {"end_turn", "max_tokens", "stop_sequence", "tool_use", "pause_turn", "refusal"}


def _map_stop_reason(raw: Optional[str]) -> str:
    """PLAN §6.4 P6 — unknown / missing → end_turn."""
    return raw if raw in _STOP_REASONS else "end_turn"
