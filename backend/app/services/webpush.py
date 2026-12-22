"""Web Push: notifications to a browser (usually your phone), with nothing beyond libraries the app already uses.

A message is encrypted for that one browser (RFC 8291, "aes128gcm"), so the push service that carries it (Google's
for Chrome, Apple's, Mozilla's, Microsoft's) can't read it, and signed with this server's own key (VAPID, RFC 8292),
which the browser was given when you turned notifications on. The key is made once and kept in data/push-key.pem.
"""

from __future__ import annotations

import base64
import os
import struct
import threading
import time
from dataclasses import dataclass
from urllib.parse import urlsplit

import httpx
import jwt
from cryptography.hazmat.primitives import hashes, serialization
from cryptography.hazmat.primitives.asymmetric import ec
from cryptography.hazmat.primitives.ciphers.aead import AESGCM
from cryptography.hazmat.primitives.kdf.hkdf import HKDF

from ..config import get_settings

KEY_FILE = "push-key.pem"
RECORD_SIZE = 4096
# The push services browsers use. Anything else is refused, so a subscription can't make this server call
# addresses of your own network.
PUSH_HOSTS = ("fcm.googleapis.com", "android.googleapis.com", "push.services.mozilla.com", "push.apple.com",
              "notify.windows.com")

_key_lock = threading.Lock()


def b64e(data: bytes) -> str:
    return base64.urlsafe_b64encode(data).rstrip(b"=").decode()


def b64d(text: str) -> bytes:
    return base64.urlsafe_b64decode(text + "=" * (-len(text) % 4))


def allowed_endpoint(url: str) -> bool:
    try:
        u = urlsplit(url)
    except ValueError:
        return False
    host = (u.hostname or "").lower()
    return u.scheme == "https" and any(host == h or host.endswith("." + h) for h in PUSH_HOSTS)


def valid_keys(p256dh: str, auth: str) -> bool:
    """What a browser sends to be written to: its public key (a point on P-256) and a 16-byte secret."""
    try:
        point, secret = b64d(p256dh), b64d(auth)
        ec.EllipticCurvePublicKey.from_encoded_point(ec.SECP256R1(), point)
    except (ValueError, TypeError):
        return False
    return len(point) == 65 and len(secret) == 16


# ------------------------------------------------------------------ this server's key (VAPID)
def server_key() -> ec.EllipticCurvePrivateKey:
    path = get_settings().data_path / KEY_FILE
    with _key_lock:
        if path.is_file():
            key = serialization.load_pem_private_key(path.read_bytes(), password=None)
            if isinstance(key, ec.EllipticCurvePrivateKey):
                return key
        key = ec.generate_private_key(ec.SECP256R1())
        path.write_bytes(key.private_bytes(serialization.Encoding.PEM, serialization.PrivateFormat.PKCS8,
                                           serialization.NoEncryption()))
        return key


def _raw_public(key: ec.EllipticCurvePrivateKey | ec.EllipticCurvePublicKey) -> bytes:
    pub = key.public_key() if isinstance(key, ec.EllipticCurvePrivateKey) else key
    return pub.public_bytes(serialization.Encoding.X962, serialization.PublicFormat.UncompressedPoint)


def public_key() -> str:
    """What the browser needs to subscribe (its applicationServerKey)."""
    return b64e(_raw_public(server_key()))


def vapid_header(endpoint: str, contact: str, key: ec.EllipticCurvePrivateKey | None = None) -> str:
    key = key or server_key()
    u = urlsplit(endpoint)
    token = jwt.encode({"aud": f"{u.scheme}://{u.netloc}", "exp": int(time.time()) + 12 * 3600, "sub": contact},
                       key, algorithm="ES256", headers={"typ": "JWT"})
    return f"vapid t={token}, k={b64e(_raw_public(key))}"


# ------------------------------------------------------------------ encryption (RFC 8291 / RFC 8188)
def _hkdf(salt: bytes, ikm: bytes, info: bytes, length: int) -> bytes:
    return HKDF(algorithm=hashes.SHA256(), length=length, salt=salt, info=info).derive(ikm)


def encrypt(plaintext: bytes, p256dh: str, auth: str, *, salt: bytes | None = None,
            local_key: ec.EllipticCurvePrivateKey | None = None) -> bytes:
    """The request body for one browser: a header (salt, record size, our one-off public key) and one record."""
    ua_public = b64d(p256dh)
    browser_key = ec.EllipticCurvePublicKey.from_encoded_point(ec.SECP256R1(), ua_public)
    local_key = local_key or ec.generate_private_key(ec.SECP256R1())
    as_public = _raw_public(local_key)
    secret = local_key.exchange(ec.ECDH(), browser_key)
    ikm = _hkdf(b64d(auth), secret, b"WebPush: info\x00" + ua_public + as_public, 32)
    salt = salt or os.urandom(16)
    cek = _hkdf(salt, ikm, b"Content-Encoding: aes128gcm\x00", 16)
    nonce = _hkdf(salt, ikm, b"Content-Encoding: nonce\x00", 12)
    record = AESGCM(cek).encrypt(nonce, plaintext + b"\x02", None)  # 0x02: the last (and only) record
    return salt + struct.pack("!IB", RECORD_SIZE, len(as_public)) + as_public + record


# ------------------------------------------------------------------ sending
@dataclass
class Sent:
    ok: bool
    status: int = 0
    gone: bool = False  # the browser unsubscribed or the subscription expired: forget it
    error: str = ""


def send(endpoint: str, p256dh: str, auth: str, payload: bytes, *, ttl: int = 12 * 3600, topic: str | None = None,
         urgency: str = "normal", timeout: float = 15.0) -> Sent:
    if not allowed_endpoint(endpoint):
        return Sent(False, error="Not a browser push service.")
    s = get_settings()
    headers = {
        "Authorization": vapid_header(endpoint, s.push_contact),
        "Content-Encoding": "aes128gcm",
        "Content-Type": "application/octet-stream",
        "TTL": str(ttl),
        "Urgency": urgency,
    }
    if topic:
        headers["Topic"] = topic  # an undelivered message with the same topic is replaced, not piled up
    try:
        r = httpx.post(endpoint, content=encrypt(payload, p256dh, auth), headers=headers, timeout=timeout)
    except httpx.HTTPError as e:
        return Sent(False, error=f"Couldn't reach the push service: {type(e).__name__}")
    if r.status_code in (200, 201, 202):
        return Sent(True, r.status_code)
    return Sent(False, r.status_code, gone=r.status_code in (404, 410),
                error=f"Push service answered {r.status_code}: {r.text[:150]}".strip())
