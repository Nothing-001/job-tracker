"""Gmail over OAuth 2.0: the connect flow, token refresh, and the few API calls the app needs.

You can connect from the laptop (http://localhost:8000) or, while the Tailscale link is on, from its .ts.net address:
each start remembers its own callback address (redirect_uris) in the signed state, and the code is exchanged with it.

Scopes are read + send only (no delete, no settings). Tokens are stored encrypted (crypto.py). With the Google
Cloud app in "Testing" status, Google expires the grant after 7 days (publishing the app removes that limit); the
account then shows "Reconnect".
"""

import logging
import re
import threading
import time
from collections import deque
from datetime import UTC, datetime, timedelta
from email.utils import parsedate_to_datetime
from urllib.parse import urlencode

import httpx
from sqlalchemy import select
from sqlalchemy.orm import Session

from ..clock import utcnow
from ..config import get_settings
from ..crypto import decrypt, encrypt
from ..models import GmailAccount, User

log = logging.getLogger("uvicorn.error")

AUTH_URL = "https://accounts.google.com/o/oauth2/v2/auth"
TOKEN_URL = "https://oauth2.googleapis.com/token"
REVOKE_URL = "https://oauth2.googleapis.com/revoke"
API = "https://gmail.googleapis.com/gmail/v1/users/me"
SCOPES = ["https://www.googleapis.com/auth/gmail.readonly", "https://www.googleapis.com/auth/gmail.send"]

# Tests replace this with an httpx.MockTransport.
transport: httpx.BaseTransport | None = None

# Gmail allows each user 6,000 quota units a minute (2026), and reading one full email costs 60 of them, so
# reading 100 emails at once trips the limit. Requests are spaced out to stay under a budget (with room left for
# sending), and when Gmail still says "slow down" the request waits and is tried again.
QUOTA_BUDGET = 4800  # units per rolling minute, per inbox
QUOTA_WINDOW = 60.0
QUOTA_WAIT = 30.0  # after a quota error that names no Retry-After
QUOTA_RETRIES = 2
_spent: dict[str, deque[tuple[float, int]]] = {}
_spent_guard = threading.Lock()


class GmailError(RuntimeError):
    pass


class GmailAuthError(GmailError):
    """The grant was revoked or expired: the user has to reconnect the account."""


class GmailQuotaError(GmailError):
    """Gmail's per-minute limit was still reached after waiting: the rest is read on the next sync."""


def _cost(path: str, params: dict | None) -> int:
    """Gmail's price for one call, in quota units."""
    if path.endswith("/send"):
        return 100
    if re.fullmatch(r"/messages/[^/]+", path):
        return 60 if (params or {}).get("format", "full") in ("full", "raw", "html") else 20
    return 5


def _reserve(key: str, units: int) -> None:
    """Wait until spending `units` keeps this inbox under its budget for the last minute, then book them."""
    while True:
        with _spent_guard:
            q = _spent.setdefault(key, deque())
            now = time.monotonic()
            while q and q[0][0] <= now - QUOTA_WINDOW:
                q.popleft()
            if not q or sum(u for _, u in q) + units <= QUOTA_BUDGET:
                q.append((now, units))
                return
            wait = q[0][0] + QUOTA_WINDOW - now  # until the oldest booking leaves the window
        time.sleep(max(wait, 0.05))


def _fill_window(key: str, wait: float) -> None:
    """Gmail says this minute's quota is used up (perhaps by another app on the same account): book the whole
    budget for the next `wait` seconds, so every request for this inbox waits that long."""
    with _spent_guard:
        q = _spent.setdefault(key, deque())
        q.clear()
        q.append((time.monotonic() - QUOTA_WINDOW + wait, QUOTA_BUDGET))


def reset_quota() -> None:
    """Forget what each inbox spent (tests)."""
    with _spent_guard:
        _spent.clear()


def _quota_error(r: httpx.Response) -> bool:
    if r.status_code == 429:
        return True
    text = r.text.lower()
    return r.status_code == 403 and any(k in text for k in ("ratelimitexceeded", "rate limit", "quota exceeded"))


def _retry_after(value: str | None) -> float | None:
    if not value:
        return None
    v = value.strip()
    if v.isdigit():
        return float(v)
    try:
        when = parsedate_to_datetime(v)
    except (TypeError, ValueError):
        return None
    if when.tzinfo is None:
        when = when.replace(tzinfo=UTC)
    return max(0.0, (when - datetime.now(UTC)).total_seconds())


def _client() -> httpx.Client:
    return httpx.Client(timeout=30, transport=transport)


CALLBACK_PATH = "/api/gmail/callback"


def redirect_uris() -> list[str]:
    """Where Google may send the browser back after you sign in: GOOGLE_REDIRECT_URI (the laptop, by default), and
    the same callback on Job Tracker's Tailscale address while the public or private link is on, so you can connect
    an inbox from your phone. Google accepts only the addresses registered in the Google Cloud OAuth client."""
    from .. import public_link

    uris = [get_settings().google_redirect_uri]
    origin, _ = public_link.link()
    if origin and (hosted := origin.rstrip("/") + CALLBACK_PATH) not in uris:
        uris.append(hosted)
    return uris


def redirect_uri_for(origin: str | None) -> str:
    """The callback on the site a connection starts from, when Job Tracker answers there; else GOOGLE_REDIRECT_URI."""
    if origin:
        here = origin.rstrip("/") + CALLBACK_PATH
        if here in redirect_uris():
            return here
    return get_settings().google_redirect_uri


def auth_url(state: str, redirect_uri: str | None = None) -> str:
    s = get_settings()
    params = {
        "client_id": s.google_client_id,
        "redirect_uri": redirect_uri or s.google_redirect_uri,
        "response_type": "code",
        "scope": " ".join(SCOPES),
        "access_type": "offline",
        # select_account lets you connect a second inbox; consent guarantees a refresh token.
        "prompt": "consent select_account",
        "include_granted_scopes": "true",
        "state": state,
    }
    return f"{AUTH_URL}?{urlencode(params)}"


def _token_request(data: dict) -> dict:
    s = get_settings()
    data = {**data, "client_id": s.google_client_id, "client_secret": s.google_client_secret}
    try:
        with _client() as c:
            r = c.post(TOKEN_URL, data=data)
    except httpx.HTTPError as e:
        raise GmailError(f"Couldn't reach Google: {e}") from e
    if r.status_code != 200:
        try:
            err = r.json().get("error", "")
        except ValueError:
            err = r.text[:200]
        if err in ("invalid_grant", "unauthorized_client", "invalid_client", "invalid_request"):
            raise GmailAuthError(f"Google rejected the credentials ({err}). Reconnect this account.")
        raise GmailError(f"Google token error {r.status_code}: {err}")
    return r.json()


def exchange_code(code: str, redirect_uri: str | None = None) -> dict:
    """Trade the sign-in code for tokens. Google requires the same redirect_uri the sign-in was started with."""
    return _token_request(
        {"code": code, "redirect_uri": redirect_uri or get_settings().google_redirect_uri,
         "grant_type": "authorization_code"}
    )


def fetch_profile_email(access_token: str) -> str:
    with _client() as c:
        r = c.get(f"{API}/profile", headers={"Authorization": f"Bearer {access_token}"})
    if r.status_code != 200:
        raise GmailError(f"Couldn't read the Gmail profile ({r.status_code}). Was Gmail access allowed?")
    return r.json()["emailAddress"].lower()


def revoke(token: str | None) -> None:
    if not token:
        return
    try:
        with _client() as c:
            c.post(REVOKE_URL, params={"token": token})
    except httpx.HTTPError:
        pass  # best effort: the local copy is deleted regardless


def store_tokens(account: GmailAccount, tokens: dict) -> None:
    account.access_token_enc = encrypt(tokens["access_token"])
    account.access_expires_at = utcnow() + timedelta(seconds=int(tokens.get("expires_in", 3600)))
    if tokens.get("refresh_token"):
        account.refresh_token_enc = encrypt(tokens["refresh_token"])
    account.status = "ok"
    account.last_error = None


def connect(db: Session, user: User, code: str, callback: str | None) -> GmailAccount:
    """Finish connecting an inbox: trade Google's sign-in code for tokens and store them. The first inbox you connect
    is the one your emails leave from."""
    tokens = exchange_code(code, callback if callback in redirect_uris() else None)
    email = fetch_profile_email(tokens["access_token"])
    allowed = set((tokens.get("scope") or "").split())
    if allowed and not set(SCOPES) <= allowed:
        raise GmailError("Both Gmail permissions (read and send) are needed. Please connect again and allow both.")
    account = db.scalar(select(GmailAccount).where(GmailAccount.user_id == user.id, GmailAccount.email == email))
    if account is None:
        if not tokens.get("refresh_token"):
            raise GmailError("Google didn't return a refresh token. Remove the app's access in your Google account and connect again.")
        first = db.scalar(select(GmailAccount.id).where(GmailAccount.user_id == user.id).limit(1)) is None
        account = GmailAccount(user_id=user.id, email=email, refresh_token_enc=encrypt(tokens["refresh_token"]),
                               is_default_sender=first)
        db.add(account)
    store_tokens(account, tokens)
    db.commit()
    return account


class Gmail:
    def __init__(self, account: GmailAccount):
        self.account = account

    def _access_token(self, force: bool = False) -> str:
        a = self.account
        token = decrypt(a.access_token_enc)
        if not force and token and a.access_expires_at and a.access_expires_at > utcnow() + timedelta(seconds=60):
            return token
        refresh = decrypt(a.refresh_token_enc)
        if not refresh:
            a.status, a.last_error = "reauth", "Stored credentials can't be read (the app's secret changed)."
            raise GmailAuthError(a.last_error)
        try:
            tokens = _token_request({"refresh_token": refresh, "grant_type": "refresh_token"})
        except GmailAuthError as e:
            a.status, a.last_error = "reauth", str(e)[:500]
            raise
        store_tokens(a, tokens)
        return tokens["access_token"]

    def _request(self, method: str, path: str, **kw) -> dict:
        key = f"{self.account.user_id}:{self.account.email}"
        units = _cost(path, kw.get("params"))
        refreshed, waits = False, 0
        while True:
            _reserve(key, units)
            token = self._access_token(force=refreshed)
            try:
                with _client() as c:
                    r = c.request(method, API + path, headers={"Authorization": f"Bearer {token}"}, **kw)
            except httpx.HTTPError as e:
                raise GmailError(f"Couldn't reach Gmail: {e}") from e
            if r.status_code == 401 and not refreshed:
                refreshed = True
                continue  # access token went stale early; refresh once and retry
            if r.status_code == 403 and "insufficient" in r.text.lower():
                self.account.status = "reauth"
                self.account.last_error = "Gmail permission missing. Reconnect and allow read + send access."
                raise GmailAuthError(self.account.last_error)
            if _quota_error(r):
                if waits < QUOTA_RETRIES:
                    waits += 1
                    wait = min(_retry_after(r.headers.get("retry-after")) or QUOTA_WAIT, QUOTA_WINDOW)
                    log.info("Gmail asked %s to slow down; waiting %.0fs", self.account.email, wait)
                    _fill_window(key, wait)  # the next _reserve waits it out, and so does every other request
                    continue
                raise GmailQuotaError(
                    "Gmail's limit on reads per minute was reached, so this sync stopped early. "
                    "The rest is read on the next sync.")
            if r.status_code >= 400:
                raise GmailError(f"Gmail API error {r.status_code}: {r.text[:200]}")
            return r.json()

    def list_ids(self, query: str, limit: int = 200) -> list[str]:
        """Ids of the emails matching `query`, newest first, up to `limit`."""
        ids: list[str] = []
        page: str | None = None
        while len(ids) < limit:
            params = {"q": query, "maxResults": min(500, limit - len(ids))}
            if page:
                params["pageToken"] = page
            data = self._request("GET", "/messages", params=params)
            ids += [m["id"] for m in data.get("messages", [])]
            page = data.get("nextPageToken")
            if not page:
                break
        return ids

    def get(self, message_id: str) -> dict:
        return self._request("GET", f"/messages/{message_id}", params={"format": "full"})

    def send(self, raw: str, thread_id: str | None = None) -> dict:
        body = {"raw": raw}
        if thread_id:
            body["threadId"] = thread_id
        return self._request("POST", "/messages/send", json=body)
