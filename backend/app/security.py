import socket
from datetime import UTC, datetime, timedelta
from ipaddress import ip_address, ip_network

import jwt
from fastapi import Depends, HTTPException, Request, status
from fastapi.security import OAuth2PasswordBearer
from pwdlib import PasswordHash
from pwdlib.hashers.bcrypt import BcryptHasher
from sqlalchemy.orm import Session

from .config import get_settings
from .db import get_db
from .models import User

_LOCAL_HOSTS = {"127.0.0.1", "::1", "localhost", "testclient"}
_TAILSCALE = ip_network("100.64.0.0/10"), ip_network("fd7a:115c:a1e0::/48")  # where every device in Tailscale has its addresses


def is_local(request: Request) -> bool:
    """A request made on this computer, not one passed on by a proxy such as a Tailscale Funnel public link (a proxy
    adds X-Forwarded-For, and uvicorn then reports the visitor's address as the client)."""
    host = request.client.host if request.client else ""
    return "x-forwarded-for" not in request.headers and host in _LOCAL_HOSTS


def on_this_computer(request: Request) -> bool:
    """A request made on this computer, at localhost or at the phone link's address. Opened here, that address leads straight back
    to this computer, and Tailscale says who asked, whatever a visitor claims. For what needs a sign-in as well: the Guard (main.py),
    which judges a request before that, goes by is_local."""
    return is_local(request) or _own_tailscale(request.client.host if request.client else "")


def _own_tailscale(address: str) -> bool:
    """Whether it's one of this computer's own addresses in Tailscale. A socket can only be bound to those, not to another device's."""
    try:
        ip = ip_address(address)
        if not any(ip in net for net in _TAILSCALE):
            return False
        with socket.socket(socket.AF_INET6 if ip.version == 6 else socket.AF_INET) as s:
            s.bind((address, 0))
        return True
    except (ValueError, OSError):
        return False


password_hash = PasswordHash((BcryptHasher(),))
oauth2_scheme = OAuth2PasswordBearer(tokenUrl="/api/auth/login")

# Verified against when the email doesn't exist, so a login attempt takes the same time either way and response timing
# doesn't reveal which emails have accounts. It's "timing-equaliser-not-a-real-password", hashed once here rather than at
# every start, which it slowed by a fifth of a second.
_DUMMY_HASH = "$2b$12$ZjJVqKSlaJy8F1BzwoH87OZDeXDX0hX4vtcUxuXwjk4x5Q.74rOk2"

# A short list of the most common passwords; anything here is refused at signup / password change.
COMMON_PASSWORDS = {
    "password", "password1", "password12", "password123", "12345678", "123456789", "1234567890", "qwerty123",
    "qwertyuiop", "11111111", "00000000", "abc12345", "iloveyou", "welcome1", "admin123", "letmein1",
    "sunshine1", "princess1", "football1", "monkey123", "dragon123", "passw0rd", "p@ssw0rd", "changeme",
    "trustno1", "baseball1", "superman1", "1q2w3e4r", "qwerty12", "asdfghjk", "zaq12wsx", "india123",
}


MIN_PASSWORD_LENGTH = 8
MAX_PASSWORD_BYTES = 72  # bcrypt only looks at these, and bcrypt>=5 raises on anything longer


def password_problem(password: str, email: str | None = None) -> str | None:
    """Why a password is unacceptable ("is too common"), or None. Every way of setting one asks this: signing up,
    changing it in Settings, and the reset script."""
    if len(password) < MIN_PASSWORD_LENGTH:
        return f"must be at least {MIN_PASSWORD_LENGTH} characters"
    if len(password.encode("utf-8")) > MAX_PASSWORD_BYTES:
        return f"must be at most {MAX_PASSWORD_BYTES} bytes"
    lowered = password.lower()
    if lowered in COMMON_PASSWORDS:
        return "is too common"
    if len(set(password)) <= 2:
        return "is too repetitive"
    if email and lowered == email.split("@")[0].lower():
        return "can't be your email name"
    return None


def hash_password(pw: str) -> str:
    return password_hash.hash(pw)


def verify_password(pw: str, hashed: str | None) -> bool:
    # Registration caps passwords at 72 bytes, so anything longer can't match. Checking first also avoids
    # bcrypt>=5 raising ValueError (a 500) when someone types a very long password into the login form.
    if len(pw.encode("utf-8")) > MAX_PASSWORD_BYTES:
        password_hash.verify("x", _DUMMY_HASH)
        return False
    try:
        return password_hash.verify(pw, hashed or _DUMMY_HASH) and hashed is not None
    except ValueError:
        return False


def create_access_token(user: User) -> str:
    s = get_settings()
    now = datetime.now(UTC)
    payload = {
        "sub": str(user.id),
        "tv": user.token_version or 0,
        "iat": now,
        "exp": now + timedelta(minutes=s.access_token_minutes),
    }
    return jwt.encode(payload, s.jwt_secret, algorithm=s.jwt_algorithm)


def create_signed_state(user_id: int, purpose: str, minutes: int = 10, extra: dict | None = None) -> str:
    """Short-lived signed value for OAuth `state`: proves which user started the flow and that it's fresh.
    `extra` claims ride along (e.g. which address to return the browser to)."""
    s = get_settings()
    exp = datetime.now(UTC) + timedelta(minutes=minutes)
    claims = {**(extra or {}), "sub": str(user_id), "purpose": purpose, "exp": exp}
    return jwt.encode(claims, s.jwt_secret, algorithm=s.jwt_algorithm)


def read_signed_claims(state: str, purpose: str) -> dict | None:
    """The state's claims if it's genuine, unexpired and for this purpose (its user id under "sub")."""
    s = get_settings()
    try:
        payload = jwt.decode(state, s.jwt_secret, algorithms=[s.jwt_algorithm])
    except jwt.PyJWTError:
        return None
    if payload.get("purpose") != purpose:
        return None
    try:
        payload["sub"] = int(payload["sub"])
    except (KeyError, ValueError):
        return None
    return payload


def get_current_user(token: str = Depends(oauth2_scheme), db: Session = Depends(get_db)) -> User:
    s = get_settings()
    unauthorized = HTTPException(
        status_code=status.HTTP_401_UNAUTHORIZED,
        detail="Invalid or expired token",
        headers={"WWW-Authenticate": "Bearer"},
    )
    try:
        payload = jwt.decode(token, s.jwt_secret, algorithms=[s.jwt_algorithm])
        if "purpose" in payload:  # an OAuth state value is not a login token
            raise unauthorized
        user_id = int(payload["sub"])
        token_version = int(payload.get("tv", 0))
    except (jwt.PyJWTError, KeyError, ValueError, TypeError):
        raise unauthorized from None
    user = db.get(User, user_id)
    if user is None or (user.token_version or 0) != token_version:
        raise unauthorized
    return user
