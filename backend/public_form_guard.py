# SPDX-License-Identifier: AGPL-3.0-or-later
"""T2638 -- a public form is sent by our page, not by a script that found the address.

Three checks, all on the server, no outside service (a self-hosted panel has no key for
one, and a visitor is nobody else's business):

  * a TRAP: a text box a person cannot see or reach. Filled = a machine filled it;
  * a CHALLENGE: signed here, bound to one link, valid for TTL_S. The browser finds a
    number whose SHA-256 with the challenge's id starts with BITS zero bits. That costs
    a visitor a fraction of a second, unseen, and a sender of a million forms days;
  * a MINIMUM TIME between the two. The page waits by itself.

ONE USE. Spending is one statement in PostgreSQL, so of two sends at the same moment
exactly one passes, and a restart does not make an old challenge new. An upload needs
the challenge too and does not spend it; it counts against MAX_FILES.

The refusal is ONE sentence for every reason. The reason goes to the log only. A
question the database cannot answer is a refusal as well.

This is no proof of a person: a program that runs our page, or repeats its arithmetic,
passes at the price of time. The ceiling per link (public_form_uses) is for that one.
"""
import hashlib
import hmac
import os
import secrets
import threading
import time

from fastapi import HTTPException

from .observability.swallow import swallow
from .pg import pg_connect

TTL_S = 30 * 60
MIN_S = 3
BITS = 16
MAX_FILES = 20
REFUSED = {"code": "public_form_refused", "params": {}}
HEADER = "x-form-proof"

# Without FILE_TOKEN_KEY (every self-hosted installation has one) a key of this process:
# a restart then ends the open challenges and the page takes new ones.
_PROCESS_KEY = secrets.token_bytes(32)

_DDL = """
CREATE SCHEMA IF NOT EXISTS panel;
CREATE TABLE IF NOT EXISTS panel.form_challenges (
    id         text        PRIMARY KEY,
    expires_at timestamptz NOT NULL,
    files      integer     NOT NULL DEFAULT 0,
    spent_at   timestamptz
);
CREATE INDEX IF NOT EXISTS form_challenges_expires_idx ON panel.form_challenges (expires_at);
"""
_ready = False
_ready_lock = threading.Lock()


def _sign(text: str) -> str:
    base = (os.environ.get("FILE_TOKEN_KEY") or "").strip().encode("utf-8") or _PROCESS_KEY
    key = hmac.new(base, b"public-form-challenge-v1", hashlib.sha256).digest()
    return hmac.new(key, text.encode("utf-8"), hashlib.sha256).hexdigest()


def issue(link: dict) -> dict:
    """What the page needs to send this form once."""
    cid, now = secrets.token_urlsafe(16), int(time.time() * 1000)
    head = f"{cid}.{now}"
    return {"challenge": f"{head}.{_sign(f'{head}.{link['id']}')}", "bits": BITS,
            "waitMs": MIN_S * 1000, "ttlMs": TTL_S * 1000}


def _refuse(link: dict, reason: str):
    print(f"[form_link {link.get('id')}] not sent by the form page: {reason}", flush=True)
    raise HTTPException(status_code=409, detail=REFUSED)


def _checked(link: dict, proof):
    """(id, end of life in seconds) of a solved, unexpired challenge of this link."""
    parts = proof.split(";") if isinstance(proof, str) and len(proof) <= 300 else []
    if len(parts) != 2:
        _refuse(link, "no challenge")
    challenge, answer = parts
    bits = challenge.split(".")
    if len(bits) != 3 or not challenge.isascii() or not (bits[1].isdigit() and answer.isascii() and answer.isdigit()):
        _refuse(link, "unreadable challenge")
    cid, issued, sig = bits
    if not hmac.compare_digest(sig, _sign(f"{cid}.{issued}.{link['id']}")):
        _refuse(link, "not a challenge of this link")
    age = time.time() - int(issued) / 1000
    if age > TTL_S:
        _refuse(link, "challenge ran out")
    if age < MIN_S:
        _refuse(link, "too fast")
    digest = hashlib.sha256(f"{cid}:{answer}".encode("ascii")).digest()
    if int.from_bytes(digest[:4], "big") >> (32 - BITS):
        _refuse(link, "not solved")
    return cid, int(issued) / 1000 + TTL_S


def _ensure(cur):
    global _ready
    if _ready:
        return
    with _ready_lock:
        cur.execute(_DDL)
    _ready = True


# A row outlives its challenge by an hour, so a clock that differs between the panel and
# the database can never forget a challenge the signature would still accept.
_SPEND = """INSERT INTO panel.form_challenges AS c (id, expires_at, spent_at)
VALUES (%s, to_timestamp(%s) + interval '1 hour', now())
ON CONFLICT (id) DO UPDATE SET spent_at = now() WHERE c.spent_at IS NULL RETURNING id"""
_FILE = """INSERT INTO panel.form_challenges AS c (id, expires_at, files)
VALUES (%s, to_timestamp(%s) + interval '1 hour', 1)
ON CONFLICT (id) DO UPDATE SET files = c.files + 1
WHERE c.spent_at IS NULL AND c.files < """ + str(MAX_FILES) + " RETURNING id"


def _take(link: dict, statement: str, cid: str, ends: float):
    try:
        conn = pg_connect(connect_timeout=5)
        try:
            with conn, conn.cursor() as cur:
                _ensure(cur)
                cur.execute(statement, (cid, ends))
                won = cur.fetchone() is not None
                if won and statement is _SPEND:
                    cur.execute("DELETE FROM panel.form_challenges WHERE expires_at < now()")
        finally:
            conn.close()
    except Exception:   # any failure to ask is a refusal, never a pass
        swallow("public_form_guard", link_id=link.get("id"))
        won = False
    if not won:
        _refuse(link, "challenge used before")


def spend(link: dict, body: dict):
    """The submit: passes once per challenge, or raises the one refusal."""
    if body.get("info"):
        _refuse(link, "trap filled")
    _take(link, _SPEND, *_checked(link, body.get("proof")))


def allow_file(link: dict, request):
    """One upload. The proof comes in a header, so it is judged before the file is read."""
    _take(link, _FILE, *_checked(link, request.headers.get(HEADER)))


# T2672: characters in one answer of a public form, about four printed pages.
MAX_TEXT = 10_000


# T2691: and the size of one answer as a whole: entries of a list, and their text together.
MAX_ITEMS = 1_000
MAX_TOTAL = 100_000


def _measure(value):
    """(entries, characters together, longest single text) of one answer."""
    items = total = longest = 0
    todo = [value]
    while todo:
        v = todo.pop()
        if isinstance(v, str):
            total += len(v)
            longest = max(longest, len(v))
        elif isinstance(v, (dict, list)):
            items += len(v)
            todo.extend(v.values() if isinstance(v, dict) else v)
    return items, total, longest


def refuse_oversized(values, max_text, max_items, max_total):
    """422 in the per-field shape of the form: the person reads which answer is too long."""
    errors = {}
    for name, value in values.items():
        items, total, longest = _measure(value)
        for limit, n in ((max_text, longest), (max_items, items), (max_total, total)):
            if limit is not None and n > limit:
                errors[name] = {"code": "text_too_long", "params": {"max": limit, "length": n}}
                break
    if errors:
        raise HTTPException(status_code=422, detail=errors)


def refuse_long_text(values):
    refuse_oversized(values, MAX_TEXT, MAX_ITEMS, MAX_TOTAL)
