"""The public-link check names the first step that fails."""

from app import check_public_link as C
from app.config import get_settings

OK = {"tailscale": True, "backend_state": "Running", "funnel_on": True, "app_ok": True, "local_ok": True,
      "public_ips": ["203.0.113.5"], "public_ok": True}


def test_verdict_names_the_first_failing_step():
    assert C.verdict(OK).startswith("Everything works")
    assert "isn't installed" in C.verdict({**OK, "tailscale": False})
    assert "isn't connected" in C.verdict({**OK, "backend_state": "NeedsLogin"})
    assert "public link is off" in C.verdict({**OK, "funnel_on": False})
    assert "Start in background" in C.verdict({**OK, "app_ok": False})
    assert "certificate" in C.verdict({**OK, "local_ok": False})
    assert "public DNS" in C.verdict({**OK, "public_ips": []})
    assert "relays can't reach" in C.verdict({**OK, "public_ok": False})


def test_report_is_saved_without_tailscale(monkeypatch, tmp_path, capsys):
    monkeypatch.setattr(C, "tailscale_exe", lambda: None)
    monkeypatch.setattr(C, "app_answers", lambda: (True, "answered: 200"))
    monkeypatch.setattr(get_settings(), "data_dir", str(tmp_path))
    assert C.main() == 0
    saved = (tmp_path / "logs" / "public-link-check.txt").read_text()
    assert "Tailscale isn't installed" in saved and "answered: 200" in saved
    assert "Result:" in capsys.readouterr().out
