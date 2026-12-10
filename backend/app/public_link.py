"""The address of Job Tracker's public link (Tailscale Funnel) while it's on, for links meant for other devices."""

from __future__ import annotations

import json
import subprocess
import threading
import time

from .check_public_link import tailscale_exe

TTL = 600  # seconds; the public link rarely changes
_lock = threading.Lock()
_cache: tuple[float, str | None] = (float("-inf"), None)


def public_origin() -> str | None:
    """https://<this computer>.<tailnet>.ts.net when Funnel is on, else None. Asks Tailscale at most every 10 min."""
    global _cache
    with _lock:
        at, origin = _cache
        if time.monotonic() - at < TTL:
            return origin
        origin = _ask_tailscale()
        _cache = (time.monotonic(), origin)
        return origin


def _ask_tailscale() -> str | None:
    ts = tailscale_exe()
    if not ts:
        return None
    try:
        r = subprocess.run([ts, "funnel", "status", "--json"], capture_output=True, text=True, encoding="utf-8",
                           errors="replace", timeout=5, creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
        allowed = json.loads(r.stdout or "{}").get("AllowFunnel") or {}
    except (OSError, subprocess.TimeoutExpired, ValueError, AttributeError):
        return None
    for host_port, on in allowed.items():
        if not on:
            continue
        host, _, port = host_port.rpartition(":")
        if not host:
            host, port = port, ""
        return f"https://{host}" + ("" if port in ("", "443") else f":{port}")
    return None
