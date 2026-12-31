"""Rotating the app's secrets: the .env file keeps everything else, Gmail tokens move to the new key."""

from cryptography.fernet import MultiFernet

from app import rotate_secrets as RS
from app.crypto import _key
from app.models import GmailAccount, User, utcnow


def test_env_values_are_replaced_in_place_and_the_rest_kept():
    text = "﻿# Job Tracker\r\nJWT_SECRET = old\r\nexport GOOGLE_CLIENT_ID=abc\r\n\r\n# Gmail\r\nGOOGLE_CLIENT_SECRET=x\r\n"
    out = RS.set_env_values(text, {"JWT_SECRET": "new1", "GOOGLE_CLIENT_SECRET": "new2", "TOKEN_ENCRYPTION_KEY": "new3"})
    lines = out.split("\r\n")
    assert lines[:6] == ["﻿# Job Tracker", "JWT_SECRET=new1", "export GOOGLE_CLIENT_ID=abc", "", "# Gmail",
                         "GOOGLE_CLIENT_SECRET=new2"]
    assert "TOKEN_ENCRYPTION_KEY=new3" in lines and "old" not in out
    assert RS.set_env_values("A=1\n", {"A": "2"}) == "A=2\n"


def test_a_new_computer_gets_a_secret_of_its_own_and_only_once(tmp_path, monkeypatch, capsys):
    env = tmp_path / ".env"
    (tmp_path / ".env.example").write_text("# Copy this file\nJWT_SECRET=replace-me\n# GROQ_API_KEY=\n", encoding="utf-8")
    monkeypatch.setattr(RS.first_time, "__defaults__", (env,))
    monkeypatch.setattr("sys.argv", ["rotate_secrets", "--first-time"])
    assert RS.main() == 0
    made = env.read_text(encoding="utf-8")
    secret = made.split("JWT_SECRET=")[1].split("\n")[0]
    assert len(secret) >= 60 and made == f"# Copy this file\nJWT_SECRET={secret}\n# GROQ_API_KEY=\n"
    assert RS.main() == 0 and env.read_text(encoding="utf-8") == made  # what's there already stays
    said = capsys.readouterr().out
    assert "stays as it is" in said and secret not in said


def test_rotation_moves_gmail_tokens_and_writes_new_secrets(db, session_factory, tmp_path):
    old = MultiFernet([_key("old-jwt-secret")])
    user = User(email="a@b.co", name="A", password_hash="x", created_at=utcnow())
    db.add(user)
    db.flush()
    db.add(GmailAccount(user_id=user.id, email="a@gmail.com", refresh_token_enc=old.encrypt(b"refresh-1").decode(),
                        access_token_enc=old.encrypt(b"access-1").decode()))
    db.add(GmailAccount(user_id=user.id, email="b@gmail.com", refresh_token_enc="not-a-token"))
    db.commit()
    env = tmp_path / ".env"
    env.write_text("JWT_SECRET=old-jwt-secret\nGOOGLE_CLIENT_ID=abc\n")
    made = iter(["NEW-JWT", "NEW-KEY"])
    result = RS.rotate(env, session_factory, old, google_secret="GOCSPX-new", make=lambda: next(made))
    assert result == {"tokens_moved": 2, "tokens_unreadable": 1, "google": True}
    text = env.read_text()
    assert "JWT_SECRET=NEW-JWT" in text and "TOKEN_ENCRYPTION_KEY=NEW-KEY" in text and "GOOGLE_CLIENT_SECRET=GOCSPX-new" in text
    assert "old-jwt-secret" not in text and "GOOGLE_CLIENT_ID=abc" in text
    assert not (tmp_path / ".env.new").exists()
    new = MultiFernet([_key("NEW-KEY")])
    db.expire_all()
    a = db.query(GmailAccount).filter_by(email="a@gmail.com").one()
    assert new.decrypt(a.refresh_token_enc.encode()) == b"refresh-1" and new.decrypt(a.access_token_enc.encode()) == b"access-1"


def test_it_refuses_while_the_app_runs(monkeypatch, capsys):
    monkeypatch.setattr(RS, "app_running", lambda: True)
    assert RS.main([]) == 1 and "Stop it first" in capsys.readouterr().out
