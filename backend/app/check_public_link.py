"""Checks Job Tracker's public link (Tailscale Funnel) step by step and says which step fails.

Run it on the computer that runs Job Tracker: double-click "Check public link.cmd", or from backend:
    .venv\\Scripts\\python -m app.check_public_link
The report is printed and also saved to data/logs/public-link-check.txt.
"""

from __future__ import annotations

import json
import os
import shutil
import socket
import ssl
import subprocess
import time
import urllib.request
from datetime import datetime
from pathlib import Path

from .config import get_settings

TIMEOUT = 20
APP = "http://127.0.0.1:8000/api/health"


def tailscale_exe() -> str | None:
    p = Path(os.environ.get("ProgramFiles", r"C:\Program Files")) / "Tailscale" / "tailscale.exe"
    return str(p) if p.is_file() else shutil.which("tailscale")


def run(*args: str, timeout: int = 60) -> tuple[int, str]:
    try:
        r = subprocess.run(list(args), capture_output=True, text=True, encoding="utf-8", errors="replace", timeout=timeout)
        return r.returncode, (r.stdout + r.stderr).strip()
    except (OSError, subprocess.TimeoutExpired) as e:
        return -1, f"{type(e).__name__}: {e}"


def https_get(host: str, ip: str | None = None, path: str = "/api/health") -> tuple[bool, str]:
    """GET https://host/path, connecting to `ip` when given (otherwise this computer's own lookup of `host`)."""
    start = time.monotonic()
    try:
        with socket.create_connection((ip or host, 443), timeout=TIMEOUT) as raw:
            with ssl.create_default_context().wrap_socket(raw, server_hostname=host) as s:
                s.settimeout(TIMEOUT)
                s.sendall(f"GET {path} HTTP/1.1\r\nHost: {host}\r\nConnection: close\r\n\r\n".encode())
                data = b""
                while len(data) < 65536 and (chunk := s.recv(4096)):
                    data += chunk
        status = data.split(b"\r\n", 1)[0].decode(errors="replace")
        return " 200 " in f"{status} ", f"answered in {time.monotonic() - start:.1f} s: {status}"
    except Exception as e:  # noqa: BLE001 - every failure is reported, not raised
        return False, f"failed after {time.monotonic() - start:.1f} s: {type(e).__name__}: {e}"


def public_ips(host: str) -> tuple[list[str], str]:
    """The address's A records as the internet sees them (Google's and Cloudflare's public DNS)."""
    errors = []
    for url, headers in (
        (f"https://dns.google/resolve?name={host}&type=A", {}),
        (f"https://cloudflare-dns.com/dns-query?name={host}&type=A", {"accept": "application/dns-json"}),
    ):
        try:
            with urllib.request.urlopen(urllib.request.Request(url, headers=headers), timeout=TIMEOUT) as r:
                answer = json.load(r).get("Answer") or []
            return [a["data"] for a in answer if a.get("type") == 1], ""
        except Exception as e:  # noqa: BLE001
            errors.append(f"{url.split('/')[2]}: {type(e).__name__}: {e}")
    return [], "; ".join(errors)


def app_answers() -> tuple[bool, str]:
    try:
        with urllib.request.urlopen(APP, timeout=10) as r:
            return r.status == 200, f"answered: {r.status}"
    except Exception as e:  # noqa: BLE001
        return False, f"failed: {type(e).__name__}: {e}"


def verdict(r: dict) -> str:
    """One plain sentence on the first step that fails, from the checks' results."""
    if not r.get("tailscale"):
        return "Tailscale isn't installed. Install it from https://tailscale.com/download/windows and sign in."
    if r.get("backend_state") != "Running":
        return "Tailscale isn't connected. Open Tailscale, sign in and switch it on."
    if not r.get("funnel_on"):
        return "The public link is off. Double-click Public link (on or off).cmd."
    if not r.get("app_ok"):
        return "Job Tracker isn't running. Double-click Start in background.vbs and give it a minute."
    if not r.get("local_ok"):
        return ("Tailscale isn't passing requests to Job Tracker on this computer (often its HTTPS certificate "
                "isn't ready yet). Wait a minute and check again.")
    if not r.get("public_ips"):
        return ("The address isn't in public DNS yet. Tailscale can take up to 10 minutes after the link is first "
                "turned on; check again later.")
    if not r.get("public_ok"):
        return ("Tailscale's relays can't reach this computer, so the link works only inside your Tailscale network. "
                "Send this report to Claude.")
    return "Everything works: the link answers from the internet."


def main() -> int:
    lines: list[str] = [f"Job Tracker public link check, {datetime.now():%d %b %Y %H:%M}", ""]
    say = lines.append
    r: dict = {}
    ts = tailscale_exe()
    r["tailscale"] = bool(ts)
    host = ""
    if ts:
        say(f"Tailscale: {run(ts, 'version')[1].splitlines()[0]}")
        code, out = run(ts, "status", "--json")
        try:
            st = json.loads(out)
        except ValueError:
            st = {}
            say(f"tailscale status: {out[:300]}")
        r["backend_state"] = st.get("BackendState")
        me = st.get("Self") or {}
        host = (me.get("DNSName") or "").rstrip(".")
        say(f"Connection: {r['backend_state']}, online: {me.get('Online')}")
        say(f"This computer: {host or '(no name)'}")
        for h in st.get("Health") or []:
            say(f"Tailscale warning: {h}")
        code, out = run(ts, "funnel", "status", "--json")
        try:
            fs = json.loads(out or "{}")
        except ValueError:
            fs = {}
        r["funnel_on"] = any((fs.get("AllowFunnel") or {}).values())
        say(f"Public link (Funnel): {'on' if r['funnel_on'] else 'off'}")
        say("  " + run(ts, "funnel", "status")[1].replace("\n", "\n  "))
    r["app_ok"], msg = app_answers()
    say(f"Job Tracker on this computer ({APP}): {msg}")
    if host:
        r["local_ok"], msg = https_get(host)
        say(f"Through Tailscale on this computer (https://{host}): {msg}")
        ips, err = public_ips(host)
        r["public_ips"] = ips
        say(f"Public DNS for {host}: {', '.join(ips) or 'none'}{' (' + err + ')' if err else ''}")
        results = [https_get(host, ip) for ip in ips[:2]]
        r["public_ok"] = any(ok for ok, _ in results)
        for ip, (_, msg) in zip(ips, results):
            say(f"From the internet, through Tailscale's relay {ip}: {msg}")
    if ts:
        say("")
        say("Network check (tailscale netcheck):")
        say("  " + run(ts, "netcheck", timeout=90)[1].replace("\n", "\n  "))
    say("")
    say(f"Result: {verdict(r)}")

    report = "\n".join(lines)
    print(report)
    try:
        out_file = get_settings().data_path / "logs" / "public-link-check.txt"
        out_file.parent.mkdir(parents=True, exist_ok=True)
        out_file.write_text(report + "\n", encoding="utf-8")
        print(f"\nSaved to {out_file}")
    except OSError as e:
        print(f"\nCouldn't save the report: {e}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
