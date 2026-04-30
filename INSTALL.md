# Install — for teammates

> **Three commands. ~2 minutes.** Each teammate runs this on their own machine.

```bash
# 1) Pre-req — log into Claude Max once on this machine.
#    (Skip if you already use `claude` in your terminal.)
claude /login

# 2) Install the bridge globally via pipx.
pipx install "git+https://github.com/medtrics/local-api-center.git#subdirectory=local-api-center"

# 3) Verify everything works.
local-api-center doctor
```

You should see four green ✓ lines ending in `auth probe ok`. If you do, you're done — `ask-claude`, `local-api-center`, and `from local_api_center import Anthropic` are all on your PATH.

---

## Pre-reqs

| Requirement | How to check | How to install if missing |
|---|---|---|
| **macOS or Linux** | `uname` | (Windows is unsupported) |
| **Python 3.10+** | `python3 --version` | `brew install python@3.12` |
| **`pipx`** | `pipx --version` | `brew install pipx && pipx ensurepath` |
| **Claude Code CLI ≥ 2.1.122** | `claude --version` | `npm install -g @anthropic-ai/claude-code` |
| **An active Claude Max subscription, logged in** | `claude /status` | `claude /login` |

---

## What you can do now

| You want to… | Use |
|---|---|
| One-shot prompt in a shell script | `ask-claude "summarize this:" < some_file.txt` |
| Drop-in replace `from anthropic import Anthropic` in any Python project | `from local_api_center import Anthropic` |
| Point a tool that reads `ANTHROPIC_BASE_URL` (Aider, Cline, Continue, custom Node, etc.) at the bridge | `local-api-center serve` then set `ANTHROPIC_BASE_URL=http://127.0.0.1:8787` |
| Check what calls have been made (rate-limit budget) | `local-api-center logs` |
| Re-verify health later | `local-api-center doctor` |

---

## What this bridge IS NOT for

The bridge is for projects that use plain Anthropic-API calls (`messages.create`). It does **not** support:

- Anthropic's **Managed Agents** (`client.beta.agents.*`) — that's a separate hosted product.
- **Vision / image inputs**, **file uploads**, **batch API**, **citations**, **embeddings**.
- Tools / tool-use under bypassPermissions (rejected at the proxy boundary as a safety measure).
- Async client (`AsyncAnthropic`) — deferred to a future release.
- Streaming (`stream=True`) — deferred to a future release.
- Libraries that vendor the Anthropic SDK internally (`livekit-agents[anthropic]`, `langchain-anthropic`, etc.) — those bypass any local bridge.

If your project needs any of the above, keep using your real `ANTHROPIC_API_KEY`.

---

## Updating

```bash
pipx upgrade local-api-center
```

## Uninstall

```bash
pipx uninstall local-api-center
rm -rf ~/.local-api-center   # removes the local SQLite call log
```

---

## Trouble?

| Symptom | Fix |
|---|---|
| `doctor` says "Not logged in" | `claude /login` |
| `doctor` says "version X < 2.1.122" | `npm install -g @anthropic-ai/claude-code@latest` |
| `serve` says "Address in use" | Pick a different port: `local-api-center serve --port 8788` |
| Anthropic SDK calls fail with 401 | Some clients require *any* value for the key var: `export ANTHROPIC_API_KEY=dummy` |
| Calls suddenly slow / 429 | You hit your 5-hour Max-plan window. `local-api-center logs` shows recent rate-limits |

For anything else, ping `#tooling` (or open an issue against the repo).
