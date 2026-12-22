# SPDX-License-Identifier: AGPL-3.0-or-later
"""T2436 -- the age v1 file format (https://age-encryption.org/v1), X25519 recipients.

The copy a customer downloads is encrypted to THEIR public key, so the server can
write it and cannot read it back. age, and not a format of our own, because the file
must open without us: with the `age` program or with any of its libraries.

Only the primitives of `cryptography` are used (already a dependency). The output is
checked against the reference JavaScript library in frontend/scripts/test_copy_crypto.cjs.

    out = AgeWriter(raw_file, "age1...")
    out.write(data); ...; out.close()      # close() writes the last chunk; raw_file stays open
"""
from __future__ import annotations

import base64
import hashlib
import hmac
import os

from cryptography.exceptions import InvalidTag
from cryptography.hazmat.primitives.asymmetric.x25519 import X25519PrivateKey, X25519PublicKey
from cryptography.hazmat.primitives.ciphers.aead import ChaCha20Poly1305
from cryptography.hazmat.primitives.hashes import SHA256
from cryptography.hazmat.primitives.kdf.hkdf import HKDF

CHUNK = 64 * 1024
_TAG = 16
_INTRO = b"age-encryption.org/v1\n"
_X25519 = b"age-encryption.org/v1/X25519"
_B32 = "qpzry9x8gf2tvdw0s3jn54khce6mua7l"


class AgeError(ValueError):
    """Not a key, not an age file, the wrong key, or a damaged file."""


# ── keys: bech32 text ────────────────────────────────────────────────────────

def _polymod(values):
    chk = 1
    for v in values:
        top = chk >> 25
        chk = (chk & 0x1FFFFFF) << 5 ^ v
        for i, g in enumerate((0x3B6A57B2, 0x26508E6D, 0x1EA119FA, 0x3D4233DD, 0x2A1462B3)):
            chk ^= g if (top >> i) & 1 else 0
    return chk


def _expand(hrp):
    return [ord(c) >> 5 for c in hrp] + [0] + [ord(c) & 31 for c in hrp]


def _regroup(data, frm, to, pad):
    acc = bits = 0
    out = []
    for v in data:
        acc = (acc << frm) | v
        bits += frm
        while bits >= to:
            bits -= to
            out.append((acc >> bits) & ((1 << to) - 1))
    if pad and bits:
        out.append((acc << (to - bits)) & ((1 << to) - 1))
    elif not pad and (bits >= frm or (acc & ((1 << bits) - 1))):
        raise AgeError("not a key")
    return out


def _bech32_encode(hrp, raw):
    data = _regroup(raw, 8, 5, True)
    mod = _polymod(_expand(hrp) + data + [0] * 6) ^ 1
    return hrp + "1" + "".join(_B32[d] for d in data + [(mod >> 5 * (5 - i)) & 31 for i in range(6)])


def _bech32_decode(text, hrp):
    s = (text or "").strip()
    if s not in (s.lower(), s.upper()):
        raise AgeError("not a key")
    s = s.lower()
    if not s.startswith(hrp + "1") or any(c not in _B32 for c in s[len(hrp) + 1:]):
        raise AgeError("not a key")
    data = [_B32.index(c) for c in s[len(hrp) + 1:]]
    if len(data) < 7 or _polymod(_expand(hrp) + data) != 1:
        raise AgeError("not a key")
    raw = bytes(_regroup(data[:-6], 5, 8, False))
    if len(raw) != 32:
        raise AgeError("not a key")
    return raw


def check_recipient(text) -> str:
    """The public key in its canonical form, or AgeError."""
    raw = _bech32_decode(text, "age")
    # A low-order point gives an all-zero shared secret: everybody could open the file.
    try:
        X25519PrivateKey.generate().exchange(X25519PublicKey.from_public_bytes(raw))
    except ValueError as e:
        raise AgeError("not a key") from e
    return _bech32_encode("age", raw)


def new_identity():
    """(secret key text, public key text). The panel makes keys in the browser;
    this is for tests and scripts."""
    k = X25519PrivateKey.generate()
    return (_bech32_encode("age-secret-key-", k.private_bytes_raw()).upper(),
            _bech32_encode("age", k.public_key().public_bytes_raw()))


# ── the file ─────────────────────────────────────────────────────────────────

def _hkdf(key, salt, info):
    return HKDF(algorithm=SHA256(), length=32, salt=salt, info=info).derive(key)


def _b64(b):
    return base64.b64encode(b).rstrip(b"=")


def _unb64(b):
    return base64.b64decode(b + b"=" * (-len(b) % 4), validate=True)


def _nonce(n, last):
    return n.to_bytes(11, "big") + (b"\x01" if last else b"\x00")


class AgeWriter:
    """A write-only stream: plaintext in, an age file out. No tell() and no seek(),
    which is how zipfile recognises a stream it must not rewind."""

    def __init__(self, raw, recipient):
        pub = _bech32_decode(recipient, "age")
        file_key, eph = os.urandom(16), X25519PrivateKey.generate()
        share = eph.public_key().public_bytes_raw()
        wrap = _hkdf(eph.exchange(X25519PublicKey.from_public_bytes(pub)), share + pub, _X25519)
        body = ChaCha20Poly1305(wrap).encrypt(bytes(12), file_key, None)
        head = _INTRO + b"-> X25519 " + _b64(share) + b"\n" + _b64(body) + b"\n---"
        mac = hmac.new(_hkdf(file_key, b"", b"header"), head, hashlib.sha256).digest()
        seed = os.urandom(16)
        self._raw, self._buf, self._n, self.closed = raw, bytearray(), 0, False
        self._aead = ChaCha20Poly1305(_hkdf(file_key, seed, b"payload"))
        raw.write(head + b" " + _b64(mac) + b"\n" + seed)

    def write(self, data):
        if self.closed:
            raise ValueError("write to a closed file")
        self._buf += data
        # Strictly more than one chunk: the last chunk is marked as the last, and
        # it may be empty only in an empty file.
        done = 0
        while len(self._buf) - done > CHUNK:
            self._chunk(bytes(self._buf[done:done + CHUNK]), False)
            done += CHUNK
        del self._buf[:done]
        return len(data)

    def _chunk(self, data, last):
        self._raw.write(self._aead.encrypt(_nonce(self._n, last), data, None))
        self._n += 1

    def flush(self):
        pass

    def close(self):
        if not self.closed:
            self._chunk(bytes(self._buf), True)
            self._buf.clear()
            self.closed = True


def encrypted_size(n):
    """How long the age file of `n` bytes is (one X25519 recipient)."""
    head = _Count()
    AgeWriter(head, _bech32_encode("age", X25519PrivateKey.generate().public_key().public_bytes_raw()))
    return head.n + n + _TAG * max(1, -(-n // CHUNK))


class _Count:
    n = 0

    def write(self, data):
        self.n += len(data)


def encrypt_stream(chunks, recipient):
    """Yield the age file of the plaintext `chunks`, as it is made."""
    out = _Parts()
    w = AgeWriter(out, recipient)
    for c in chunks:
        w.write(c)
        if out.parts:
            yield out.take()
    w.close()
    yield out.take()


class _Parts:
    def __init__(self):
        self.parts = []

    def write(self, data):
        self.parts.append(data)

    def take(self):
        data, self.parts = b"".join(self.parts), []
        return data


def _file_key(raw, secret):
    line = raw.readline(200)
    if line != _INTRO:
        raise AgeError("not an encrypted copy")
    head, stanza, found = line, None, None
    mine = X25519PrivateKey.from_private_bytes(secret)
    pub = mine.public_key().public_bytes_raw()
    while True:
        line = raw.readline(4096)
        if line.startswith(b"--- "):
            break
        if not line.endswith(b"\n") or len(head) > 65536:
            raise AgeError("damaged file")
        head += line
        if line.startswith(b"-> "):
            stanza = line.split()
        elif stanza and len(stanza) == 3 and stanza[1] == b"X25519" and not found:
            try:
                share = _unb64(stanza[2])
                wrap = _hkdf(mine.exchange(X25519PublicKey.from_public_bytes(share)), share + pub, _X25519)
                found = ChaCha20Poly1305(wrap).decrypt(bytes(12), _unb64(line.strip()), None)
            except (InvalidTag, ValueError):
                found = None
    if not found:
        raise AgeError("this key does not open the file")
    mac = hmac.new(_hkdf(found, b"", b"header"), head + b"---", hashlib.sha256).digest()
    if not hmac.compare_digest(_b64(mac), line[4:].strip()):
        raise AgeError("damaged file")
    return found


def decrypt(raw, secret_text):
    """Yield the plaintext of the age file `raw` (a binary stream), chunk by chunk.
    AgeError for a wrong key, a changed byte or a file cut short. What was yielded
    before the error is genuine, but the file as a whole is not complete."""
    key = _file_key(raw, _bech32_decode(secret_text, "age-secret-key-"))
    seed = raw.read(16)
    if len(seed) != 16:
        raise AgeError("damaged file")
    aead, n, cur = ChaCha20Poly1305(_hkdf(key, seed, b"payload")), 0, raw.read(CHUNK + _TAG)
    while True:
        nxt = raw.read(CHUNK + _TAG) if len(cur) == CHUNK + _TAG else b""
        try:
            yield aead.decrypt(_nonce(n, not nxt), cur, None)
        except InvalidTag as e:
            raise AgeError("damaged or incomplete file") from e
        if not nxt:
            return
        cur, n = nxt, n + 1


# ── for selfhosted/backup.sh and restore.sh, inside the image ────────────────

def _main(argv, stdin, stdout):
    """keygen | seal <public key> | open (the first line of stdin is the private key)."""
    if argv == ["keygen"]:
        secret, public = new_identity()
        stdout.write(("# edablo: the key that opens the backups of this server\n"
                      "# Keep it in a safe place, NOT on this server. Nobody can make it again.\n"
                      "# public key: %s\n%s\n" % (public, secret)).encode())
    elif len(argv) == 2 and argv[0] == "seal":
        out = AgeWriter(stdout, argv[1])
        for chunk in iter(lambda: stdin.read(1 << 20), b""):
            out.write(chunk)
        out.close()
    elif argv == ["open"]:
        for chunk in decrypt(stdin, stdin.readline(200).decode("ascii", "replace").strip()):
            stdout.write(chunk)
    else:
        raise AgeError("usage: keygen | seal <public key> | open")
    stdout.flush()


if __name__ == "__main__":
    import sys
    try:
        _main(sys.argv[1:], sys.stdin.buffer, sys.stdout.buffer)
    except (AgeError, OSError) as e:
        sys.exit("age: %s" % e)
