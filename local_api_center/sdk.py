"""Drop-in `from local_api_center import Anthropic` shim.

Per PLAN §6.4 (post-patches P3–P8, P14). Returns Pydantic v2 models so callers
can use `.model_dump()` / `.model_dump_json()` exactly as with the real SDK.

Streaming context-manager (`with client.messages.stream(...) as s:`) lands when
T9 finishes — until then `messages.stream()` raises NotImplementedError.

`AsyncAnthropic` is intentionally unimplemented; importing the name raises
NotImplementedError per PLAN §6.4 P8 (deferred to v2).
"""

from __future__ import annotations

import asyncio
import os
import uuid
import warnings
from typing import Any, Dict, Iterator, List, Literal, Optional, Union

from pydantic import BaseModel, Field

import local_api_center as _pkg
from local_api_center.core import run_claude
from local_api_center.errors import ClaudeUnsupportedFeatureError


# ---- response models (Anthropic-shape, Pydantic v2) -------------------------

class ContentBlock(BaseModel):
    type: Literal["text"] = "text"
    text: str


class Usage(BaseModel):
    """PLAN §6.4 P5 — exact Anthropic field names."""
    input_tokens: int = 0
    output_tokens: int = 0
    cache_creation_input_tokens: int = 0
    cache_read_input_tokens: int = 0
    service_tier: Optional[str] = None


class Message(BaseModel):
    """PLAN §6.4 P3 — id is locally minted as `msg_<uuid4hex>`."""
    id: str = Field(default_factory=lambda: f"msg_{uuid.uuid4().hex}")
    type: Literal["message"] = "message"
    role: Literal["assistant"] = "assistant"
    content: List[ContentBlock]
    model: str
    stop_reason: str = "end_turn"
    stop_sequence: Optional[str] = None
    usage: Usage


# ---- warn-once for silently-accepted params ---------------------------------

_WARNED: set[str] = set()


def _warn_once(name: str) -> None:
    if name in _WARNED:
        return
    _WARNED.add(name)
    warnings.warn(
        f"local-api-center: `{name}` is accepted but ignored by the bridge "
        "(PLAN §6.4 P4). Set warnings filter to silence.",
        UserWarning,
        stacklevel=3,
    )


_STOP_REASONS = {"end_turn", "max_tokens", "stop_sequence", "tool_use", "pause_turn", "refusal"}


def _map_stop_reason(raw: Optional[str]) -> str:
    return raw if raw in _STOP_REASONS else "end_turn"


# ---- main shim ---------------------------------------------------------------

class Messages:
    """Mirrors `anthropic.Anthropic().messages` minimally."""

    def __init__(self, parent: "Anthropic") -> None:
        self._parent = parent

    def create(
        self,
        *,
        model: str,
        messages: List[Dict[str, Any]],
        max_tokens: int,
        system: Union[str, List[Dict[str, Any]], None] = None,
        stream: bool = False,
        # silently accepted (warn-once):
        temperature: Optional[float] = None,
        top_p: Optional[float] = None,
        top_k: Optional[int] = None,
        stop_sequences: Optional[List[str]] = None,
        metadata: Optional[Dict[str, Any]] = None,
        stream_options: Optional[Dict[str, Any]] = None,
        # NotImplementedError:
        tools: Optional[List[Dict[str, Any]]] = None,
        tool_choice: Optional[Dict[str, Any]] = None,
        # local-api-center extension (PLAN §6.4 P14):
        _json_schema: Optional[Dict[str, Any]] = None,
        **_extra: Any,
    ) -> Message:
        if stream:
            raise NotImplementedError(
                "local-api-center: streaming via create(stream=True) is not yet "
                "implemented (T9 in EXECUTION_PLAN.md). Use messages.stream() "
                "context manager once it lands, or pass stream=False for now."
            )

        if tools or tool_choice:
            if not getattr(_pkg, "unsafe_allow_tools", False):
                raise NotImplementedError(
                    "local-api-center: tool use is gated. Tools under "
                    "bypassPermissions = unprompted local execution. Set "
                    "`local_api_center.unsafe_allow_tools = True` to opt in "
                    "(see PLAN §6.5 P10)."
                )
            warnings.warn(
                "local-api-center: tool grants enabled — this is a remote-exec "
                "surface under bypassPermissions. Loopback callers only.",
                UserWarning,
                stacklevel=2,
            )

        for name, val in (
            ("temperature", temperature), ("top_p", top_p), ("top_k", top_k),
            ("stop_sequences", stop_sequences), ("metadata", metadata),
            ("stream_options", stream_options),
        ):
            if val is not None:
                _warn_once(name)

        # max_tokens is required by the real SDK signature; no CLI equivalent.
        # We accept it silently — no warn-once because it's structurally required.
        _ = max_tokens

        prompt, system_prompt = _flatten(messages, system)
        os.environ.setdefault("LOCAL_API_CENTER_SOURCE", "sdk")

        result = asyncio.run(
            run_claude(
                prompt,
                model=model,
                system=system_prompt,
                allowed_tools=[t.get("name", "") for t in (tools or []) if t.get("name")] or None,
                json_schema=_json_schema,
            )
        )

        return Message(
            content=[ContentBlock(text=result.text)],
            model=model,
            stop_reason=_map_stop_reason(result.stop_reason),
            usage=Usage(
                input_tokens=result.input_tokens,
                output_tokens=result.output_tokens,
                cache_creation_input_tokens=result.cache_creation_tokens,
                cache_read_input_tokens=result.cache_read_tokens,
            ),
        )

    def stream(self, **_kw: Any) -> "MessageStreamManager":
        raise NotImplementedError(
            "local-api-center: messages.stream() lands in T9 (EXECUTION_PLAN.md)."
        )


class MessageStreamManager:
    """Placeholder — implementation arrives with T9."""


class Anthropic:
    """Drop-in for `from anthropic import Anthropic`. Sync only.

    `api_key` and `base_url` kwargs are accepted and ignored — the bridge uses
    the local Claude Code CLI's auth context (~/.claude/).
    """

    def __init__(
        self,
        api_key: Optional[str] = None,
        base_url: Optional[str] = None,
        **_extra: Any,
    ) -> None:
        # No need to store — bridge uses local CLI auth, not API key.
        self.messages = Messages(self)


class _AsyncAnthropicProxy:
    """PLAN §6.4 P8 — accessing or instantiating raises with a clear deferral note."""

    def __call__(self, *_a: Any, **_kw: Any) -> None:
        raise NotImplementedError(
            "local-api-center: AsyncAnthropic is deferred to v2. Use the sync "
            "`Anthropic` class for now (PLAN §6.4 P8)."
        )

    def __getattr__(self, _name: str) -> Any:
        raise NotImplementedError(
            "local-api-center: AsyncAnthropic is deferred to v2 (PLAN §6.4 P8)."
        )


AsyncAnthropic = _AsyncAnthropicProxy()


# ---- helpers -----------------------------------------------------------------

def _flatten(
    messages: List[Dict[str, Any]],
    system: Union[str, List[Dict[str, Any]], None],
) -> tuple[str, Optional[str]]:
    """Render Anthropic-shape messages → single prompt + system string.

    v0: flatten history into the prompt with role markers. T8 replaces this
    with --resume-based session continuity (PLAN §6.3).
    """
    if not messages:
        raise ClaudeUnsupportedFeatureError("messages list is empty")

    rendered: list[str] = []
    for m in messages:
        role = m.get("role", "user")
        content = m.get("content", "")
        if isinstance(content, list):
            text = "\n".join(
                b.get("text", "") for b in content if isinstance(b, dict) and b.get("type") == "text"
            )
        else:
            text = str(content)
        rendered.append(f"{role.capitalize()}: {text}")
    prompt = "\n\n".join(rendered)

    sys_text: Optional[str] = None
    if isinstance(system, str):
        sys_text = system
    elif isinstance(system, list):
        parts = [b.get("text", "") for b in system if isinstance(b, dict)]
        sys_text = "\n\n".join(p for p in parts if p) or None

    return prompt, sys_text


__all__ = ["Anthropic", "AsyncAnthropic", "Message", "Usage", "ContentBlock", "Messages"]
