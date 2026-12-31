"""Job Tracker's address for other devices, from Tailscale, and whether it's public or private.

  public   Funnel: https://<this computer>.<tailnet>.ts.net answers anyone on the internet (Public link (on or off).cmd).
  private  Serve: the same address answers only devices signed in to your Tailscale (Private link (on or off).cmd).

Both are one Tailscale setting underneath ("serve" config); Funnel is that setting with "allow from the internet"
switched on. `python -m app.public_link` prints the mode: public, private or off.
"""

from __future__ import annotations

import json
import subprocess
import sys
import threading
import time

from .check_public_link import tailscale_exe
from .commands import asked

TTL = 600  # seconds; the link rarely changes
_lock = threading.Lock()
_cache: tuple[float, tuple[str | None, str | None]] = (float("-inf"), (None, None))


def link() -> tuple[str | None, str | None]:
    """(origin, mode): ("https://….ts.net", "public" | "private"), or (None, None) when off. Asks Tailscale at most
    every 10 minutes."""
    global _cache
    with _lock:
        at, value = _cache
        if time.monotonic() - at < TTL:
            return value
        value = _ask_tailscale()
        _cache = (time.monotonic(), value)
        return value


def public_origin() -> str | None:
    """The address when the public link is on (Google Calendar's servers can reach it), else None."""
    origin, mode = link()
    return origin if mode == "public" else None


def _origin(host_port: str) -> str:
    host, _, port = host_port.rpartition(":")
    if not host:
        host, port = port, ""
    return f"https://{host}" + ("" if port in ("", "443") else f":{port}")


def mode_from(config: dict) -> tuple[str | None, str | None]:
    """Read Tailscale's serve config (`tailscale serve status --json`)."""
    for host_port, on in (config.get("AllowFunnel") or {}).items():
        if on:
            return _origin(host_port), "public"
    for host_port in config.get("Web") or {}:
        return _origin(host_port), "private"
    return None, None


def _ask_tailscale() -> tuple[str | None, str | None]:
    ts = tailscale_exe()
    if not ts:
        return None, None
    try:
        r = subprocess.run([ts, "serve", "status", "--json"], capture_output=True, text=True, encoding="utf-8",
                           errors="replace", timeout=5, creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
                           check=False)
        return mode_from(json.loads(r.stdout or "{}"))
    except (OSError, subprocess.TimeoutExpired, ValueError, AttributeError):
        return None, None


if __name__ == "__main__":
    asked(__doc__)
    _, found = _ask_tailscale()
    print(found or "off")
    sys.exit(0)
