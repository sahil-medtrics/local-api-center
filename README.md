# local-api-center

> An Anthropic-shaped local proxy that lets any tool expecting `ANTHROPIC_API_KEY` use your **Claude Max subscription** via the local Claude Code CLI — no API credits required.

Three front-ends, one core:

- **`ask-claude "..."`** — short-form CLI for shell scripts.
- **`from local_api_center import Anthropic`** — drop-in SDK shim for Python projects that already use `import anthropic`.
- **`local-api-center serve`** — Anthropic-shaped HTTP proxy on `127.0.0.1:8787` for tools you didn't write (Aider, Cline, any Node code).

Forked from [`claude-code-openai-wrapper`](https://github.com/RichardAtCT/claude-code-openai-wrapper) (MIT). See [`PRIOR_ART.md`](../PRIOR_ART.md) for the rationale and [`PLAN.md`](../PLAN.md) for the design spec.

---

## Quickstart

```bash
# 1. install
cd local-api-center
pip install -e .          # or: pipx install -e .

# 2. verify environment
local-api-center doctor

# 3a. one-shot CLI
ask-claude "explain the file core.py in one paragraph"

# 3b. drop-in SDK
python3 -c "
from local_api_center import Anthropic
c = Anthropic()
r = c.messages.create(model='haiku', max_tokens=50,
                      messages=[{'role':'user','content':'2+2?'}])
print(r.content[0].text)
"

# 3c. HTTP proxy for tools that read ANTHROPIC_BASE_URL
local-api-center serve --port 8787 &
ANTHROPIC_BASE_URL=http://localhost:8787 \
ANTHROPIC_API_KEY=dummy \
your-tool-here
```

## What it is

- A bridge that translates Anthropic-shaped API calls into [Claude Agent SDK](https://github.com/anthropics/claude-agent-sdk-python) calls running under your local `~/.claude/` auth context.
- Cost-free on a Max plan (no per-token billing) — only the 5-hour rate window applies.
- Self-contained: no API key, no network egress, no third-party services.

## What it isn't

| Feature | Status | Workaround |
|---|---|---|
| Tool use | Hard-rejected at proxy | Use Claude Code directly |
| Vision / image inputs | Not supported | — |
| File uploads | Not supported | — |
| Batch API | Not supported | — |
| Citations | Not supported | — |
| Embeddings | Not supported | — |
| Async client (`AsyncAnthropic`) | Deferred to v2 | Use sync `Anthropic` |
| Streaming (`stream=True`) | Deferred to T9 | Use non-streaming for now |
| Multi-turn session continuity | Flat-prompt fallback today (T8 wires `--resume`) | Conversation works, just less efficient |

## Cost & rate limits

- **No per-token cost on Max.** The bridge runs the SDK under your subscription auth.
- **5-hour rolling rate window applies.** Heavy throughput = 429s. The bridge defaults to 2 concurrent calls (`LOCAL_API_CENTER_MAX_CONCURRENCY`) to avoid fork-bombing the limiter.
- **`local-api-center logs`** shows recent calls (hash-only — no prompt text on disk).
- **`local-api-center doctor`** surfaces the most recent rate-limit incident if any.

## Security

- The proxy binds **`127.0.0.1` only**. Set `LOCAL_API_CENTER_I_KNOW_WHAT_IM_DOING=1` to override (don't).
- The proxy **hard-rejects** any request containing `tools` or `tool_choice` — under `bypassPermissions`, those would be unprompted local execution. The SDK shim has a separate opt-in (`local_api_center.unsafe_allow_tools = True`) for advanced callers who understand the risk.
- Prompts and responses **never** touch disk. The SQLite call log records only SHA-256 prefixes.

## Configuration

Environment variables (all `LOCAL_API_CENTER_*`):

| Var | Default | Effect |
|---|---|---|
| `LOCAL_API_CENTER_MAX_CONCURRENCY` | `2` | Parallel CLI invocations |
| `LOCAL_API_CENTER_DB` | `~/.local-api-center/calls.sqlite` | Observability log path |
| `LOCAL_API_CENTER_SOURCE` | `core` | Tag for log rows (`core` / `cli` / `sdk` / `proxy`) |
| `LOCAL_API_CENTER_I_KNOW_WHAT_IM_DOING` | unset | Allow non-loopback proxy bind |

## Compatibility

- **Python:** 3.10+
- **Claude Code CLI:** ≥ 2.1.122 (pinned; `doctor` fails fast below it)
- **OS:** macOS, Linux. Windows out of scope until macOS+Linux are solid.

## Contributing & docs

- [`PLAN.md`](../PLAN.md) — design spec
- [`PRIOR_ART.md`](../PRIOR_ART.md) — fork rationale + Phase 0 CLI findings
- [`EXECUTION_PLAN.md`](../EXECUTION_PLAN.md) — task list T1–T16 with line numbers
- [`CHANGELOG.md`](CHANGELOG.md) — releases + tested-against versions

## License

MIT — same as upstream. Inherits from upstream `claude-code-openai-wrapper`; see that repo for original copyright.
