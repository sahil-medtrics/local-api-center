"""CLI entrypoints for local-api-center.

Exposes:
- `ask-claude "..."` — one-shot prompt → stdout
- `local-api-center doctor` — health check (CLI version, auth, recent rate limits)
- `local-api-center serve` — run Anthropic-shaped HTTP proxy
- `local-api-center logs` — recent calls from SQLite log (stub until T11)

Exit codes (git-style): 0 ok, 1 user error, 2 auth, 3 rate limit.
All Claude calls go through `core.run_claude`.
"""

from __future__ import annotations

import argparse
import asyncio
import os
import shutil
import socket
import subprocess
import sys
from typing import Sequence

from local_api_center import MIN_CLI_VERSION, __version__
from local_api_center.core import health_check, run_claude
from local_api_center.errors import ClaudeAuthError, ClaudeRateLimitError


# ---- ask-claude --------------------------------------------------------------

def ask_claude(argv: Sequence[str] | None = None) -> int:
    """`ask-claude "prompt"` — short-form CLI for shell scripts.

    Reads stdin if no positional arg or arg is `-`.
    """
    parser = argparse.ArgumentParser(
        prog="ask-claude",
        description="One-shot prompt to Claude via local Max subscription.",
    )
    parser.add_argument("prompt", nargs="?", default=None, help='prompt text, or "-" for stdin')
    parser.add_argument("--model", default="sonnet", help="model alias or full name")
    parser.add_argument("--system", default=None, help="system prompt")
    parser.add_argument("--timeout", type=float, default=300.0, help="seconds")
    args = parser.parse_args(argv)

    prompt = args.prompt
    if prompt is None or prompt == "-":
        prompt = sys.stdin.read()
    if not prompt or not prompt.strip():
        print("ask-claude: empty prompt", file=sys.stderr)
        return 1

    try:
        result = asyncio.run(
            run_claude(prompt, model=args.model, system=args.system, timeout=args.timeout)
        )
    except ClaudeAuthError as e:
        print(f"ask-claude: auth — {e}", file=sys.stderr)
        return 2
    except ClaudeRateLimitError as e:
        print(f"ask-claude: rate-limited — {e}", file=sys.stderr)
        return 3
    except Exception as e:  # noqa: BLE001 — top-level CLI boundary
        print(f"ask-claude: {e}", file=sys.stderr)
        return 1

    print(result.text)
    return 0


# ---- doctor ------------------------------------------------------------------

def _doctor() -> int:
    """`local-api-center doctor` — environment health check.

    PLAN §6.6: claude on PATH, version >= MIN_CLI_VERSION, auth probe via
    health_check(), ~/.claude/ exists, surface last rate-limit if any.
    """
    from pathlib import Path

    ok = True

    claude_bin = shutil.which("claude")
    if claude_bin is None:
        print("✗ `claude` not on PATH — install Claude Code first")
        return 1
    print(f"✓ claude found: {claude_bin}")

    try:
        ver_out = subprocess.run(
            ["claude", "--version"], capture_output=True, text=True, timeout=10
        )
        ver_str = ver_out.stdout.strip()
        ver_num = ver_str.split()[0] if ver_str else ""
        if _vtuple(ver_num) < _vtuple(MIN_CLI_VERSION):
            print(f"✗ claude version {ver_num} < required {MIN_CLI_VERSION}")
            ok = False
        else:
            print(f"✓ claude version {ver_num} >= {MIN_CLI_VERSION}")
    except (subprocess.TimeoutExpired, FileNotFoundError) as e:
        print(f"✗ couldn't read claude version: {e}")
        ok = False

    claude_home = Path(os.path.expanduser("~/.claude"))
    if claude_home.is_dir():
        print(f"✓ {claude_home} exists")
    else:
        print(f"✗ {claude_home} not found — run `claude /login` once interactively")
        ok = False

    print("→ probing auth via core.health_check()…")
    try:
        result = asyncio.run(health_check(timeout=20.0))
        if "pong" in result.text.lower():
            print(f"✓ auth probe ok ({result.text!r}, {result.duration_ms}ms)")
        else:
            print(f"⚠ auth probe returned unexpected text: {result.text!r}")
    except ClaudeAuthError as e:
        print(f"✗ auth: {e}")
        ok = False
    except Exception as e:  # noqa: BLE001
        print(f"✗ auth probe failed: {e}")
        ok = False

    from local_api_center.observability import last_rate_limit
    rl = last_rate_limit()
    if rl is not None:
        from datetime import datetime
        ts = datetime.fromtimestamp(rl["ts"]).strftime("%Y-%m-%d %H:%M:%S")
        print(f"⚠ last rate-limit: {ts} ({rl['model']}) — wait before retrying heavy jobs")

    return 0 if ok else 1


def _vtuple(v: str) -> tuple[int, ...]:
    """Parse '2.1.122' → (2, 1, 122). Non-numeric pieces sort last."""
    parts: list[int] = []
    for piece in v.split("."):
        try:
            parts.append(int(piece))
        except ValueError:
            parts.append(-1)
    return tuple(parts)


# ---- serve -------------------------------------------------------------------

def _serve(host: str, port: int) -> int:
    """`local-api-center serve` — run Anthropic-shaped proxy on 127.0.0.1.

    PLAN §6.5 [P16]: hard-fail on port collision; never auto-pick.
    """
    if host not in ("127.0.0.1", "localhost", "::1"):
        if os.getenv("LOCAL_API_CENTER_I_KNOW_WHAT_IM_DOING") != "1":
            print(
                f"✗ refusing to bind {host}: local-api-center is unauthenticated; "
                "loopback only. Set LOCAL_API_CENTER_I_KNOW_WHAT_IM_DOING=1 to override.",
                file=sys.stderr,
            )
            return 1

    probe = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
    try:
        probe.bind((host, port))
    except OSError:
        print(
            f"✗ Address in use — another proxy or service holds {host}:{port}",
            file=sys.stderr,
        )
        return 1
    finally:
        probe.close()

    import uvicorn

    # Reuse upstream FastAPI app for v0; route stripping happens in T4–T7.
    uvicorn.run("local_api_center.main:app", host=host, port=port, log_level="info")
    return 0


# ---- main dispatcher ---------------------------------------------------------

def main(argv: Sequence[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        prog="local-api-center",
        description="Anthropic-shaped local bridge to Claude Code Max.",
    )
    parser.add_argument("--version", action="version", version=f"%(prog)s {__version__}")
    sub = parser.add_subparsers(dest="cmd", required=True)

    sub.add_parser("doctor", help="health check: CLI version, auth, recent rate limits")

    p_serve = sub.add_parser("serve", help="run Anthropic-shaped HTTP proxy")
    p_serve.add_argument("--host", default="127.0.0.1")
    p_serve.add_argument("--port", type=int, default=8787)

    p_logs = sub.add_parser("logs", help="recent calls from SQLite log (hash-only)")
    p_logs.add_argument("--limit", type=int, default=20)

    args = parser.parse_args(argv)

    if args.cmd == "doctor":
        return _doctor()
    if args.cmd == "serve":
        return _serve(args.host, args.port)
    if args.cmd == "logs":
        return _logs(args.limit)
    return 1


def _logs(limit: int) -> int:
    from datetime import datetime
    from local_api_center.observability import recent

    rows = recent(limit=limit)
    if not rows:
        print("(no calls logged yet)")
        return 0
    print(f"{'time':<20}  {'src':<8}  {'model':<10}  {'in':>6} {'out':>6}  {'ms':>6}  status")
    for r in rows:
        ts = datetime.fromtimestamp(r["ts"]).strftime("%Y-%m-%d %H:%M:%S")
        status = r["error"] or "ok"
        print(
            f"{ts:<20}  {r['source']:<8}  {r['model'][:10]:<10}  "
            f"{r['input_tokens']:>6} {r['output_tokens']:>6}  {r['duration_ms']:>6}  {status[:60]}"
        )
    return 0


if __name__ == "__main__":
    sys.exit(main())
