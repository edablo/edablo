# SPDX-License-Identifier: AGPL-3.0-or-later
"""backend/crypto.py — symmetric encryption for at-rest secrets (T53-S1).

Single source of truth for encrypting/decrypting per-user Baserow API tokens
before they are persisted in the user store. Uses Fernet (AES-128-CBC + HMAC)
from the `cryptography` package.

The key lives ONLY in .env (BASEROW_TOKEN_KEY, gitignored) — never in a tracked
file and never in a Baserow table a tenant can open (see CLAUDE.md incident).

Fail-closed by design: if the key is absent or malformed, encrypt()/decrypt()
RAISE rather than degrading to plaintext. We never silently store a secret
unencrypted.

Generate a fresh key for .env with:
    python3 -c "from cryptography.fernet import Fernet; print(Fernet.generate_key().decode())"
"""
from __future__ import annotations

import os
from functools import lru_cache

from cryptography.fernet import Fernet, InvalidToken

__all__ = [
    "encrypt",
    "decrypt",
    "generate_key",
    "CryptoKeyMissing",
    "CryptoError",
]

_ENV_KEY = "BASEROW_TOKEN_KEY"


class CryptoKeyMissing(RuntimeError):
    """BASEROW_TOKEN_KEY is not set or is malformed — we never fall back to plaintext."""


class CryptoError(RuntimeError):
    """A ciphertext could not be decrypted (wrong/rotated key, tampered or corrupt data)."""


@lru_cache(maxsize=1)
def _fernet() -> Fernet:
    """Build the Fernet engine once from the env key. Process restart re-reads .env."""
    raw = (os.environ.get(_ENV_KEY) or "").strip()
    if not raw:
        raise CryptoKeyMissing(
            f"{_ENV_KEY} is not set in the environment — refusing to handle secrets in plaintext"
        )
    try:
        return Fernet(raw.encode("utf-8"))
    except (ValueError, TypeError) as exc:  # not a valid 32-byte url-safe base64 key
        raise CryptoKeyMissing(f"{_ENV_KEY} is malformed: {exc}") from exc



def encrypt(plaintext: str) -> str:
    """Encrypt a UTF-8 secret into a url-safe base64 ciphertext string for at-rest storage."""
    if plaintext is None:
        raise ValueError("encrypt() requires a non-None plaintext")
    return _fernet().encrypt(plaintext.encode("utf-8")).decode("ascii")


def decrypt(ciphertext: str) -> str:
    """Decrypt a ciphertext produced by encrypt() back into the original UTF-8 secret."""
    if not ciphertext:
        raise CryptoError("empty ciphertext")
    try:
        return _fernet().decrypt(ciphertext.encode("ascii")).decode("utf-8")
    except InvalidToken as exc:
        raise CryptoError(
            "ciphertext could not be decrypted (wrong/rotated key or tampered data)"
        ) from exc


def generate_key() -> str:
    """Return a fresh Fernet key string. Ops convenience only — not used at runtime."""
    return Fernet.generate_key().decode("ascii")
