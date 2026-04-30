# Changelog

## 0.1.0 — 2026-04-29 (in progress)

**Tested against Claude Code CLI:** 2.1.122
**Forked from:** [`RichardAtCT/claude-code-openai-wrapper`](https://github.com/RichardAtCT/claude-code-openai-wrapper) @ `f6994d0839f9` (MIT)

### Added
- `local_api_center/core.py` — single SDK entry point (`run_claude` + `health_check`) with concurrency semaphore (`LOCAL_API_CENTER_MAX_CONCURRENCY`, default 2) and typed-error mapping.
- `local_api_center/errors.py` — typed exception hierarchy (`ClaudeError`, `ClaudeAuthError`, `ClaudeRateLimitError`, `ClaudeTimeoutError`, `ClaudeBudgetError`, `ClaudeCLINotFound`, `ClaudeCLIVersionMismatch`, `ClaudeUnsupportedFeatureError`).
- `local_api_center/server.py` — fresh Anthropic-shape FastAPI proxy (`POST /v1/messages`, `GET /v1/health`, `GET /v1/version`, `GET /v1/usage`).
  - All errors emit Anthropic envelope shape `{"type":"error","error":{...}}` (PLAN §6.5 P1).
  - Tool grants hard-rejected at boundary → 400 envelope (PLAN §6.5 P10).
- `local_api_center/sdk.py` — Pydantic v2 `Anthropic` shim with warn-once for ignored params, `_json_schema` extension, `unsafe_allow_tools` gate, `AsyncAnthropic` deferral stub.
- `local_api_center/observability.py` — SQLite call log at `~/.local-api-center/calls.sqlite`. Hash-only — prompts and responses never touch disk.
- `local_api_center/cli.py` — `ask-claude`, `local-api-center doctor`, `local-api-center serve`, `local-api-center logs`. Exit codes 0/1/2/3 (ok/user/auth/rate-limit). `serve` rejects non-loopback bind without `LOCAL_API_CENTER_I_KNOW_WHAT_IM_DOING=1` and pre-flight binds the port for clean error on collision.

### Removed (vs upstream)
- `POST /v1/chat/completions` (OpenAI shape) — locked out per PLAN §15.3.
- `POST /v1/compatibility`, `POST /v1/debug/request`.
- `GET /` landing page (~600 lines of inline HTML).
- `GET /v1/tools/*`, `POST /v1/tools/config` (tool-config endpoints).
- `GET /v1/mcp/*`, `POST /v1/mcp/*` (MCP server endpoints).
- `slowapi` rate limiter (replaced by stream-json `rate_limit_event` detection per PLAN §10).
- `python-multipart`, `openai` dev dep.

### Behavioral fixes vs upstream
- `--bare` removed from defaults — Phase 0 testing showed it strips authentication (PRIOR_ART.md Finding A).
- Session continuation uses `resume=<id>` not `session_id=<id>` (PRIOR_ART.md Finding B).
- `Usage` field names pinned to Anthropic shape (`cache_creation_input_tokens`, `cache_read_input_tokens`, `service_tier`).
- `Message.id` minted as `msg_<uuid4hex>` (upstream truncated to 24 chars).
- `stop_reason` mapped to Anthropic enum; unknown → `end_turn`.

### Deferred / known gaps
- Streaming (`stream=True`) returns 400 envelope; SSE translation lands in T9.
- Multi-turn session cache via `--resume` lands in T8 (today: flat-prompt fallback).
- `AsyncAnthropic` deferred to v2.
- Test-suite pruning (T14) and live smoke gate (T13) pending dependency install.
