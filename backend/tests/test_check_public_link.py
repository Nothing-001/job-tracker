"""The public-link check names the first step that fails."""

from app import check_public_link as C
from app.config import get_settings

OK = {"tailscale": True, "backend_state": "Running", "funnel_on": True, "app_ok": True, "local_ok": True,
      "public_ips": ["203.0.113.5"], "public_ok": True}


def test_verdict_names_the_first_failing_step():
    assert C.verdict(OK).startswith("Everything works")
    assert "isn't installed" in C.verdict({**OK, "tailscale": False})
    assert "isn't connected" in C.verdict({**OK, "backend_state": "NeedsLogin"})
    assert "Both links are off" in C.verdict({**OK, "funnel_on": False})
    assert "private link works" in C.verdict({**OK, "funnel_on": False, "private_on": True, "public_ips": []})
    assert "Start in background" in C.verdict({**OK, "app_ok": False})
    assert "certificate" in C.verdict({**OK, "local_ok": False})
    assert "public DNS" in C.verdict({**OK, "public_ips": []})
    assert "relays can't reach" in C.verdict({**OK, "public_ok": False})
    assert "shields" not in C.verdict({**OK, "public_ok": False}) and "Allow incoming" in C.verdict(
        {**OK, "public_ok": False, "shields_up": True})
    assert "Block all incoming" in C.verdict(
        {**OK, "public_ok": False, "firewall": ["Public profile: Firewall Policy BlockInboundAlways,AllowOutbound"]})
    assert "WARP fix" in C.verdict({**OK, "public_ok": False, "warp": "Status update: Connected"})
    assert "WARP" not in C.verdict({**OK, "public_ok": False, "warp": "Status update: Disconnected"})
    assert "WARP fix" in C.verdict(
        {**OK, "public_ok": False, "warp": "Status update: Connected", "public_ok_without_warp": True})
    assert "even through Tailscale's relay servers" in C.verdict(
        {**OK, "public_ok": False, "warp": "Status update: Connected", "derp_only": True})


def test_derp_only_reads_tailscales_env_file(monkeypatch, tmp_path):
    monkeypatch.setenv("ProgramData", str(tmp_path))
    assert C.derp_only() is False  # no file yet
    (tmp_path / "Tailscale").mkdir()
    (tmp_path / "Tailscale" / "tailscaled-env.txt").write_text("FOO=1\nTS_DEBUG_ALWAYS_USE_DERP=true\n")
    assert C.derp_only() is True


def test_relay_paths_describe_how_each_relay_is_reached():
    st = {"Peer": {"a": {"HostName": "funnel-ingress-node", "TailscaleIPs": ["fd7a:115c:a1e0::1"], "CurAddr": "",
                         "Relay": "bom", "Active": True, "RxBytes": 10, "TxBytes": 20, "LastHandshake": "t"},
                   "b": {"HostName": "laptop", "TailscaleIPs": ["100.1.2.3"]}}}
    assert C.relay_paths(st) == ["fd7a:115c:a1e0::1: direct=- derp=bom active=True rx=10 tx=20 handshake=t"]


def test_report_is_saved_without_tailscale(monkeypatch, tmp_path, capsys):
    monkeypatch.setattr(C, "tailscale_exe", lambda: None)
    monkeypatch.setattr(C, "app_answers", lambda: (True, "answered: 200"))
    monkeypatch.setattr(get_settings(), "data_dir", str(tmp_path))
    assert C.main() == 0
    saved = (tmp_path / "logs" / "public-link-check.txt").read_text()
    assert "Tailscale isn't installed" in saved and "answered: 200" in saved
    assert "Result:" in capsys.readouterr().out
