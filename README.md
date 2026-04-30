<div align="center">

<img src="assets/banner.svg" alt="local-api-center — use your Claude Max subscription where you'd use the API" width="100%" />

<br/>

<a href="https://github.com/sahil-medtrics/local-api-center/releases"><img alt="version" src="https://img.shields.io/badge/version-0.1.0-ec4899?style=flat-square"/></a>
<a href="LICENSE"><img alt="license" src="https://img.shields.io/badge/license-MIT-8b5cf6?style=flat-square"/></a>
<img alt="python" src="https://img.shields.io/badge/python-3.10%2B-3776ab?style=flat-square&logo=python&logoColor=white"/>
<img alt="claude code" src="https://img.shields.io/badge/Claude%20Code-≥%202.1.122-fb923c?style=flat-square"/>
<img alt="status" src="https://img.shields.io/badge/status-release%20ready-22c55e?style=flat-square"/>
<img alt="tests" src="https://img.shields.io/badge/tests-8%2F8%20passing-22c55e?style=flat-square"/>

<br/><br/>

**Use your Claude Max subscription in any local project that expects an Anthropic API key.**

Drop-in SDK shim · HTTP proxy · shell helper. No API credits required.

[Install](#-install-in-2-minutes) · [How it works](#-how-it-works) · [Three integration shapes](#-three-integration-shapes) · [What it isn't for](#-what-it-isnt-for) · [Security](#-security)

</div>

---

## ✨ Why this exists

Your Max plan gives you all the Claude you can eat — through the **Claude Code CLI**. But every other library, tool, and side project in the world expects `ANTHROPIC_API_KEY` and per-token billing. `local-api-center` is the bridge: it makes any Anthropic-shaped client think it's hitting `api.anthropic.com` while actually routing the call to the `claude` running on your laptop.

Your subscription, your hardware, your auth context. One config change in your project. Zero API costs.

---

## 🚀 Install in 2 minutes

```bash
# 1. log into Claude Max once on this machine (skip if you already use `claude`)
claude /login

# 2. install globally via pipx
pipx install "git+https://github.com/sahil-medtrics/local-api-center.git"

# 3. verify
local-api-center doctor
```

You should see four green ✓ lines ending in `auth probe ok`. **Done.** `ask-claude`, `local-api-center`, and `from local_api_center import Anthropic` are now on your PATH.

> Full pre-reqs and troubleshooting in [`INSTALL.md`](INSTALL.md).

---

## 🏗️ How it works

<div align="center">
<img src="assets/architecture.svg" alt="three integration shapes feeding one core that calls the local claude CLI" width="100%"/>
</div>

The bridge sits as a thin translator between *anything that expects the Anthropic API* and *the `claude` binary on your machine*. Three integration shapes share **one core** (`run_claude`) so behavior, error mapping, observability, and concurrency limits live in exactly one place.

---

## 🎯 Three integration shapes

### 1. Drop-in SDK shim — for Python projects that already use `anthropic`

Change one import. Everything else stays the same.

```diff
- from anthropic import Anthropic
+ from local_api_center import Anthropic

  client = Anthropic()
  response = client.messages.create(
      model="haiku", max_tokens=200,
      messages=[{"role": "user", "content": "summarize this:"}],
  )
  print(response.content[0].text)
```

Returns Pydantic v2 models — `.model_dump()`, `.usage.cache_read_input_tokens`, all the field names match the real SDK exactly.

### 2. HTTP proxy — for tools you didn't write

Run the proxy once, point any Anthropic-API-aware tool at it.

```bash
local-api-center serve --port 8787
```

```bash
export ANTHROPIC_BASE_URL=http://127.0.0.1:8787
export ANTHROPIC_API_KEY=dummy   # ignored, but some clients require any value

# now this tool talks to your Max subscription:
aider --model claude-haiku-4-5
```

Works with **Aider, Cline, Continue, Cursor, custom Node code, curl scripts**, anything that respects `ANTHROPIC_BASE_URL`.

### 3. Shell helper — for bash/zsh pipelines

```bash
ask-claude "summarize this PR" < <(gh pr diff 123)
gh issue list --state open | ask-claude --model haiku "group by theme"
cat report.md | ask-claude > summary.md
```

Exit codes are git-style: `0` ok, `2` auth, `3` rate-limited. Branch on them in scripts.

---

## 🧰 Day-to-day commands

| Command | What it does |
|---|---|
| `local-api-center doctor` | Health check — CLI version, auth, last rate-limit incident |
| `local-api-center serve` | Start the Anthropic-shaped HTTP proxy on `127.0.0.1:8787` |
| `local-api-center logs` | Show recent calls (hash-only — no prompt text on disk) |
| `ask-claude "..."` | One-shot completions in any shell pipeline |

---

## ✅ What it IS for

Plain Anthropic-API workloads. The bridge shines when your project:

- Uses `from anthropic import Anthropic` and calls `messages.create(...)`
- Reads `ANTHROPIC_BASE_URL` (most modern Anthropic-aware tools do)
- Pipes text into `claude -p` / `claude --print` from shell scripts

Common fits: chatbots, summarizers, classifiers, content pipelines, internal CLIs, dev assistants, RAG systems, batch text jobs.

## ⛔ What it ISN'T for

The bridge is a `messages.create` translator. It does **not** support:

| Not supported | Why |
|---|---|
| **Anthropic Managed Agents** (`client.beta.agents.*`) | Hosted product — runs on Anthropic's servers, no local equivalent |
| **Vision / image inputs** | Claude Code CLI doesn't expose this surface |
| **File uploads, batch API, citations, embeddings** | Same — separate API surfaces |
| **Tool use under bypassPermissions** | Hard-rejected at proxy boundary as a safety measure |
| **`AsyncAnthropic`** | Deferred to v0.2 (raises `NotImplementedError`) |
| **Streaming (`stream=True`)** | Deferred to v0.2 (returns 400 envelope) |
| Libraries that **vendor the Anthropic SDK** (`livekit-agents[anthropic]`, `langchain-anthropic`) | Their imports go to the real package — bridge can't intercept |

If your project needs any of these, keep using your real `ANTHROPIC_API_KEY`. The bridge plays nicely alongside it.

---

## 🔒 Security

The bridge sits on your localhost and uses *your* Claude Code auth. Defaults err on the safe side:

- **Loopback only.** The proxy binds `127.0.0.1` and refuses to bind anywhere else without an explicit override.
- **Tools rejected at the boundary.** Any incoming `tools` or `tool_choice` field returns 400 — under `bypassPermissions`, those would be unprompted local execution. The SDK shim has a separate opt-in (`local_api_center.unsafe_allow_tools = True`) for advanced callers.
- **Hash-only logs.** The SQLite call log records SHA-256 prefixes of prompts, never the text. Responses never touch disk.
- **No embedded secrets.** Auth lives in `~/.claude/`, owned by you. Nothing in the package can leak it.

---

## ⚙️ Configuration

| Env var | Default | Effect |
|---|---|---|
| `LOCAL_API_CENTER_MAX_CONCURRENCY` | `2` | Parallel CLI invocations (guards your 5-hour rate window) |
| `LOCAL_API_CENTER_DB` | `~/.local-api-center/calls.sqlite` | Observability log path |
| `LOCAL_API_CENTER_SOURCE` | `core` | Tag for log rows: `core` / `cli` / `sdk` / `proxy` |
| `LOCAL_API_CENTER_E2E` | unset | Enable live-API tests in pytest |
| `LOCAL_API_CENTER_I_KNOW_WHAT_IM_DOING` | unset | Allow non-loopback proxy bind (don't) |

---

## 🧪 Compatibility tested

The release-gate suite passes against the real `anthropic` SDK round-tripping through the proxy — including:

- Sync `messages.create` baseline (id/type/role/content/stop_reason/usage)
- String + list-of-blocks system prompts
- Multi-turn history
- Model aliases (`haiku`) AND full names (`claude-haiku-4-5`)
- Pydantic `.model_dump()` parity
- Tool / streaming / validation errors all return Anthropic envelope shape
- 8KB prompts (argv-length safety)
- `from local_api_center import Anthropic` drop-in proof

8/8 smoke tests · 31/31 compatibility checks. See [`CHANGELOG.md`](CHANGELOG.md) for the per-release tested-against pin.

---

## 📚 Docs

- **[INSTALL.md](INSTALL.md)** — install + uninstall + troubleshooting for end users
- **[CHANGELOG.md](CHANGELOG.md)** — releases, tested-against versions, attribution

---

## 🙏 Credit

Forked from [`RichardAtCT/claude-code-openai-wrapper`](https://github.com/RichardAtCT/claude-code-openai-wrapper) (MIT) — they did the hard SDK-bundling work; this fork strips it down to an Anthropic-only surface, fixes a few subtle bugs (`--bare` auth interaction, `--session-id` vs `--resume`, system-prompt routing), and adds a security boundary, observability, and the SDK shim.

## 📄 License

[MIT](LICENSE) — same as upstream.

<div align="center">
<br/>
<sub>Built so your <code>$200/mo</code> Max plan does the work of an enterprise API budget. Ship without paying for what you already have.</sub>
</div>
