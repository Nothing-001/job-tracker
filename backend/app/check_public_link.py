"""Checks Job Tracker's public link (Tailscale Funnel) step by step and says which step fails.

Run it on the computer that runs Job Tracker, from the backend folder:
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

from .commands import asked
from .config import get_settings
from .textutil import console_safe

TIMEOUT = 20
APP = "http://127.0.0.1:8000/api/health"


def tailscale_exe() -> str | None:
    p = Path(os.environ.get("ProgramFiles", r"C:\Program Files")) / "Tailscale" / "tailscale.exe"
    return str(p) if p.is_file() else shutil.which("tailscale")


def run(*args: str, timeout: int = 60) -> tuple[int, str]:
    try:
        r = subprocess.run(list(args), capture_output=True, text=True, encoding="utf-8", errors="replace", timeout=timeout, check=False)
        return r.returncode, (r.stdout + r.stderr).strip()
    except (OSError, subprocess.TimeoutExpired) as e:
        return -1, f"{type(e).__name__}: {e}"


def https_get(host: str, ip: str | None = None, path: str = "/api/health") -> tuple[bool, str]:
    """GET https://host/path, connecting to `ip` when given (otherwise this computer's own lookup of `host`)."""
    start = time.monotonic()
    try:
        with socket.create_connection((ip or host, 443), timeout=TIMEOUT) as raw, \
                ssl.create_default_context().wrap_socket(raw, server_hostname=host) as s:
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


def warp_cli() -> str | None:
    exe = Path(os.environ.get("ProgramFiles", r"C:\Program Files")) / "Cloudflare" / "Cloudflare WARP" / "warp-cli.exe"
    return str(exe) if exe.is_file() else shutil.which("warp-cli")


def warp_status() -> str | None:
    """Cloudflare WARP / Cloudflare One's state, if it's installed ("Connected" means its VPN is on)."""
    found = warp_cli()
    if not found:
        return None
    out = run(found, "--accept-tos", "status", timeout=20)[1]
    return " ".join(out.split("\n")[:2]) or "no answer"


def warp_on(status: str | None) -> bool:
    s = (status or "").lower()
    return "connected" in s and "disconnected" not in s


def derp_only() -> bool | None:
    """Whether the WARP fix is on (Tailscale told to always use its relay servers); None if the file can't be read."""
    f = Path(os.environ.get("ProgramData", r"C:\ProgramData")) / "Tailscale" / "tailscaled-env.txt"
    try:
        text = f.read_text(encoding="utf-8", errors="replace") if f.exists() else ""
    except OSError:
        return None
    return any(ln.strip().lower() == "ts_debug_always_use_derp=true" for ln in text.splitlines())


def relay_paths(st: dict) -> list[str]:
    """How this computer reaches each of Tailscale's public relays: directly (an address) or through a DERP server."""
    out = []
    for p in (st.get("Peer") or {}).values():
        if _is_relay(p):
            ip = (p.get("TailscaleIPs") or ["?"])[0]
            out.append(f"{ip}: direct={p.get('CurAddr') or '-'} derp={p.get('Relay') or '-'} active={p.get('Active')} "
                       f"rx={p.get('RxBytes')} tx={p.get('TxBytes')} handshake={p.get('LastHandshake')}")
    return out


def firewall_summary() -> list[str]:
    """Windows Firewall: each profile's state and policy, the Tailscale network's category, and Tailscale's rules."""
    if os.name != "nt":
        return []
    lines, profile = [], ""
    for line in run("netsh", "advfirewall", "show", "allprofiles", timeout=30)[1].splitlines():
        if line.strip().endswith("Profile Settings:"):
            profile = line.split()[0]
        elif line.startswith(("State", "Firewall Policy")) and profile:
            lines.append(f"{profile} profile: {' '.join(line.split())}")
    cmd = "Get-NetConnectionProfile | ForEach-Object { $_.InterfaceAlias + ': ' + $_.NetworkCategory }"
    code, out = run("powershell", "-NoProfile", "-Command", cmd, timeout=30)
    for line in out.splitlines() if code != -1 else []:
        if line.strip():
            lines.append(f"Network {line.strip()}")
    rules = run("netsh", "advfirewall", "firewall", "show", "rule", "name=all", "dir=in", timeout=60)[1]
    for block in rules.replace("\r", "").split("\n\n"):
        if "tailscale" in block.lower():
            fields = dict(ln.split(":", 1) for ln in block.splitlines() if ":" in ln)
            pick = ("Rule Name", "Enabled", "Profiles", "Protocol", "Action")
            lines.append("Rule " + ", ".join(f"{k.strip()}={fields[k].strip()}" for k in fields if k.strip() in pick))
    return lines


def blocking_prefs(ts: str) -> dict:
    """Tailscale settings that stop incoming connections, read from its preferences (nothing secret is kept)."""
    try:
        prefs = json.loads(run(ts, "debug", "prefs", timeout=20)[1])
    except ValueError:
        return {}
    return {"ShieldsUp": prefs.get("ShieldsUp"), "ExitNode": bool(prefs.get("ExitNodeID") or prefs.get("ExitNodeIP"))}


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
    if not r.get("funnel_on") and not r.get("private_on"):
        return ("Both links are off. In the scripts folder, double-click Public link (on or off).cmd, or Private link (on or "
                "off).cmd to reach the app only from your own devices signed in to Tailscale.")
    if not r.get("app_ok"):
        return "Job Tracker isn't running. Double-click Start in background.vbs and give it a minute."
    if not r.get("local_ok"):
        return ("Tailscale isn't passing requests to Job Tracker on this computer (often its HTTPS certificate "
                "isn't ready yet). Wait a minute and check again.")
    if r.get("private_on"):
        return ("The private link works: devices signed in to your Tailscale open it. (It isn't meant to answer "
                "from the internet, so Google Calendar can't subscribe to the calendar feed while it's on.)")
    if not r.get("public_ips"):
        return ("The address isn't in public DNS yet. Tailscale can take up to 10 minutes after the link is first "
                "turned on; check again later.")
    if not r.get("public_ok"):
        if r.get("shields_up"):
            return ("Tailscale is set to refuse incoming connections. In Tailscale's settings, turn Allow incoming "
                    "connections back on, then check again.")
        if any("BlockInboundAlways" in line for line in r.get("firewall", [])):
            return ("Windows Firewall blocks all incoming connections. In Windows Security, Firewall, untick Block "
                    "all incoming connections for your network, then check again.")
        if r.get("derp_only"):
            return ("The link doesn't answer even through Tailscale's relay servers (the WARP fix is on). Send this "
                    "report to Claude.")
        if r.get("public_ok_without_warp") or warp_on(r.get("warp")):
            return ("Cloudflare WARP is in the way: the link works only with WARP off. Apply the WARP fix "
                    "in the README once (one line in a Tailscale file, as administrator) so it works either way.")
        return ("Tailscale's relays can't reach this computer, so the link works only inside your Tailscale network. "
                "Send this report to Claude.")
    return "Everything works: the link answers from the internet."


class _Report:
    """The report's lines as they're found, and the facts the verdict goes by."""

    def __init__(self) -> None:
        self.lines: list[str] = []
        self.facts: dict = {}

    def say(self, line: str) -> None:
        self.lines.append(line)


def _json_of(out: str) -> dict:
    try:
        return json.loads(out or "{}")
    except ValueError:
        return {}


def _tailscale(rep: _Report, ts: str) -> str:
    """Whether Tailscale is connected and lets requests in. Returns this computer's address, or ''."""
    rep.say(f"Tailscale: {run(ts, 'version')[1].splitlines()[0]}")
    out = run(ts, "status", "--json")[1]
    st = _json_of(out)
    if not st:
        rep.say(f"tailscale status: {out[:300]}")
    me = st.get("Self") or {}
    host = (me.get("DNSName") or "").rstrip(".")
    rep.facts["backend_state"] = st.get("BackendState")
    rep.say(f"Connection: {st.get('BackendState')}, online: {me.get('Online')}")
    rep.say(f"This computer: {host or '(no name)'}")
    for h in st.get("Health") or []:
        rep.say(f"Tailscale warning: {h}")
    fix = rep.facts["derp_only"] = derp_only()
    rep.say(f"WARP fix (always use Tailscale's relay servers): {'on' if fix else 'off' if fix is False else 'unknown'}")
    prefs = blocking_prefs(ts)
    rep.facts["shields_up"] = bool(prefs.get("ShieldsUp"))
    rep.say(f"Refuses incoming connections (shields up): {prefs.get('ShieldsUp')}; uses an exit node: {prefs.get('ExitNode')}")
    _relays(rep, ts, st)
    _links(rep, ts)
    return host


def _is_relay(peer: dict) -> bool:
    return "funnel-ingress" in (peer.get("HostName") or "") or "tag:funnel-ingress-node" in (peer.get("Tags") or [])


def _relays(rep: _Report, ts: str, st: dict) -> None:
    relays = [p for p in (st.get("Peer") or {}).values() if _is_relay(p)]
    rep.say(f"Tailscale's public relays linked to this computer: {len(relays)}")
    for line in relay_paths(st)[:4]:
        rep.say(f"  relay {line}")
    if relays and (ips := relays[0].get("TailscaleIPs")):
        out = run(ts, "ping", "--c", "3", "--timeout", "5s", ips[0], timeout=60)[1]
        rep.say(f"Ping to relay {ips[0]}: " + "; ".join(out.splitlines()[:4]))


def _links(rep: _Report, ts: str) -> None:
    fs = _json_of(run(ts, "funnel", "status", "--json")[1])
    public = any((fs.get("AllowFunnel") or {}).values())
    private = bool(fs.get("Web")) and not public
    rep.facts.update(funnel_on=public, private_on=private)
    rep.say(f"Public link (Funnel): {'on' if public else 'off'}")
    rep.say(f"Private link (Serve, your Tailscale devices only): {'on' if private else 'off'}")
    rep.say("  " + run(ts, "funnel", "status")[1].replace("\n", "\n  "))


def _warp(rep: _Report) -> None:
    status = rep.facts["warp"] = warp_status()
    rep.say(f"Cloudflare WARP: {status or 'warp-cli not found'}")
    if status and (cli := warp_cli()):
        settings = run(cli, "--accept-tos", "settings", timeout=20)[1].splitlines()
        for line in [ln for ln in settings if ln.strip()][:40]:
            rep.say(f"  WARP setting: {line.strip()}")


def _from_the_internet(rep: _Report, host: str, ts: str | None) -> None:
    ips, err = public_ips(host)
    rep.facts["public_ips"] = ips
    rep.say(f"Public DNS for {host}: {', '.join(ips) or 'none'}{' (' + err + ')' if err else ''}")
    results = [(ip, *https_get(host, ip)) for ip in ips[:2]]
    works = rep.facts["public_ok"] = any(ok for _, ok, _ in results)
    for ip, _, msg in results:
        rep.say(f"From the internet, through Tailscale's relay {ip}: {msg}")
    if ips and not works and warp_on(rep.facts.get("warp")) and (cli := warp_cli()):
        _without_warp(rep, cli, host, ips[0], ts)


def _without_warp(rep: _Report, cli: str, host: str, ip: str, ts: str | None) -> None:
    """Whether the link works with Cloudflare WARP out of the way. WARP is switched back on whatever happens."""
    rep.say("")
    rep.say("Trying again with Cloudflare WARP switched off for a moment...")
    rep.say("  " + run(cli, "--accept-tos", "disconnect", timeout=30)[1])
    rep.facts["public_ok_without_warp"] = False
    try:
        time.sleep(15)
        for _ in range(3):
            ok, msg = https_get(host, ip)
            rep.say(f"  With WARP off, through relay {ip}: {msg}")
            if ok:
                rep.facts["public_ok_without_warp"] = True
                break
            time.sleep(5)
        if ts:
            for line in relay_paths(_json_of(run(ts, "status", "--json")[1]))[:2]:
                rep.say(f"  relay with WARP off {line}")
    finally:
        rep.say("  " + run(cli, "--accept-tos", "connect", timeout=30)[1])
    time.sleep(3)
    rep.say(f"  WARP switched back on: {warp_status()}")


def _save(report: str) -> None:
    try:
        out_file = get_settings().data_path / "logs" / "public-link-check.txt"
        out_file.parent.mkdir(parents=True, exist_ok=True)
        out_file.write_text(report + "\n", encoding="utf-8")
        print(f"\nSaved to {out_file}")
    except OSError as e:
        print(f"\nCouldn't save the report: {e}")


def main() -> int:
    console_safe()
    rep = _Report()
    rep.say(f"Job Tracker public link check, {datetime.now():%d %b %Y %H:%M}")
    rep.say("")
    ts = tailscale_exe()
    rep.facts["tailscale"] = bool(ts)
    host = _tailscale(rep, ts) if ts else ""
    _warp(rep)
    rep.facts["firewall"] = firewall_summary()
    for line in rep.facts["firewall"]:
        rep.say(f"Windows Firewall: {line}")
    rep.facts["app_ok"], msg = app_answers()
    rep.say(f"Job Tracker on this computer ({APP}): {msg}")
    if host:
        rep.facts["local_ok"], msg = https_get(host)
        rep.say(f"Through Tailscale on this computer (https://{host}): {msg}")
    if host and not rep.facts.get("private_on"):  # a private link isn't meant to answer from the internet
        _from_the_internet(rep, host, ts)
    if ts:
        rep.say("")
        rep.say("Network check (tailscale netcheck):")
        rep.say("  " + run(ts, "netcheck", timeout=90)[1].replace("\n", "\n  "))
    rep.say("")
    rep.say(f"Result: {verdict(rep.facts)}")
    report = "\n".join(rep.lines)
    print(report)
    _save(report)
    return 0


if __name__ == "__main__":
    asked(__doc__)
    raise SystemExit(main())
