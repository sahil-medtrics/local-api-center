"""Compatibility shim — `local_api_center.main:app` now lives in `server.py`.

Kept so `uvicorn local_api_center.main:app` (and existing scripts/docs) continue
to work after the v0 rewrite. The previous 1993-line upstream main.py is
preserved as `main_upstream.py.bak` for reference.
"""

from local_api_center.server import app  # noqa: F401
