"""SQLite call log — the only place per-call metadata lives.

Per PLAN §7. Hash-only by design: prompts and responses never touch disk.
Schema fits one row per `core.run_claude` outcome (success or typed error).

Used by:
- core.run_claude (writes on every call boundary)
- /v1/usage (reads recent rows)
- local-api-center logs (reads recent rows)
- doctor (reads last_rate_limit per PLAN §6.6 P12)
"""

from __future__ import annotations

import hashlib
import os
import sqlite3
import threading
import time
from contextlib import contextmanager
from pathlib import Path
from typing import Iterator, Optional

DB_PATH = Path(os.path.expanduser(
    os.getenv("LOCAL_API_CENTER_DB", "~/.local-api-center/calls.sqlite")
))

_SCHEMA = """
CREATE TABLE IF NOT EXISTS calls (
    id              INTEGER PRIMARY KEY AUTOINCREMENT,
    ts              REAL    NOT NULL,
    source          TEXT    NOT NULL,
    model           TEXT    NOT NULL,
    prompt_hash     TEXT    NOT NULL,
    input_tokens    INTEGER DEFAULT 0,
    output_tokens   INTEGER DEFAULT 0,
    cost_usd        REAL    DEFAULT 0,
    duration_ms     INTEGER DEFAULT 0,
    error           TEXT
);
CREATE INDEX IF NOT EXISTS idx_calls_ts ON calls(ts);
CREATE INDEX IF NOT EXISTS idx_calls_error ON calls(error) WHERE error IS NOT NULL;
"""

_init_lock = threading.Lock()
_initialized = False


def _ensure_init() -> None:
    global _initialized
    if _initialized:
        return
    with _init_lock:
        if _initialized:
            return
        DB_PATH.parent.mkdir(parents=True, exist_ok=True)
        with sqlite3.connect(DB_PATH) as conn:
            conn.executescript(_SCHEMA)
        _initialized = True


@contextmanager
def _conn() -> Iterator[sqlite3.Connection]:
    _ensure_init()
    c = sqlite3.connect(DB_PATH, timeout=5.0)
    c.row_factory = sqlite3.Row
    try:
        yield c
        c.commit()
    finally:
        c.close()


def hash_prompt(prompt: str) -> str:
    """SHA-256 truncated to 16 hex chars — collision-resistant enough for a log."""
    return hashlib.sha256(prompt.encode("utf-8", errors="replace")).hexdigest()[:16]


def log_call(
    *,
    source: str,
    model: str,
    prompt: str,
    input_tokens: int = 0,
    output_tokens: int = 0,
    cost_usd: float = 0.0,
    duration_ms: int = 0,
    error: Optional[str] = None,
) -> None:
    """Append one row. Never raises into the caller — logging must not break calls."""
    try:
        with _conn() as c:
            c.execute(
                "INSERT INTO calls (ts, source, model, prompt_hash, input_tokens, "
                "output_tokens, cost_usd, duration_ms, error) "
                "VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)",
                (time.time(), source, model, hash_prompt(prompt),
                 input_tokens, output_tokens, cost_usd, duration_ms, error),
            )
    except Exception:  # noqa: BLE001 — logging is best-effort
        pass


def recent(limit: int = 20) -> list[dict]:
    try:
        with _conn() as c:
            rows = c.execute(
                "SELECT ts, source, model, prompt_hash, input_tokens, output_tokens, "
                "cost_usd, duration_ms, error FROM calls ORDER BY ts DESC LIMIT ?",
                (limit,),
            ).fetchall()
        return [dict(r) for r in rows]
    except Exception:  # noqa: BLE001
        return []


def last_rate_limit() -> Optional[dict]:
    """For doctor: most recent rate-limit incident, or None.

    PLAN §6.6 P12 — replaces the (non-existent) live quota probe.
    """
    try:
        with _conn() as c:
            row = c.execute(
                "SELECT ts, model, error FROM calls "
                "WHERE error IS NOT NULL AND error LIKE '%rate%limit%' "
                "ORDER BY ts DESC LIMIT 1"
            ).fetchone()
        return dict(row) if row else None
    except Exception:  # noqa: BLE001
        return None


__all__ = ["log_call", "recent", "last_rate_limit", "hash_prompt", "DB_PATH"]
