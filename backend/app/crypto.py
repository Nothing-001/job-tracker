"""Encryption at rest for OAuth tokens.

Tokens are encrypted with a key derived from TOKEN_ENCRYPTION_KEY if it's set (in the environment or
backend/.env), otherwise from JWT_SECRET. Decryption tries both, so setting TOKEN_ENCRYPTION_KEY later keeps
tokens saved before it readable (as long as JWT_SECRET is unchanged). A token no key can read makes that Gmail
account show "Reconnect" instead of failing silently.
"""

import base64
import hashlib

from cryptography.fernet import Fernet, InvalidToken, MultiFernet

from .config import get_settings


def _key(secret: str) -> Fernet:
    digest = hashlib.sha256(("job-tracker/token-encryption/" + secret).encode()).digest()
    return Fernet(base64.urlsafe_b64encode(digest))


def _fernet() -> MultiFernet:
    s = get_settings()
    secrets = [k for k in dict.fromkeys([s.token_encryption_key, s.jwt_secret]) if k]
    return MultiFernet([_key(k) for k in secrets])  # encrypts with the first, decrypts with any


def encrypt(plaintext: str) -> str:
    return _fernet().encrypt(plaintext.encode()).decode()


def decrypt(ciphertext: str | None) -> str | None:
    if not ciphertext:
        return None
    try:
        return _fernet().decrypt(ciphertext.encode()).decode()
    except InvalidToken:
        return None
