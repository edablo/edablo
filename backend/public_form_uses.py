# SPDX-License-Identifier: AGPL-3.0-or-later
"""How many times a public form link may be used: the counters of one link.

Moved out of router_public_form (T2638, file-size cap): the single use of an update
link (T831) and the cap of a create link (T832), now with a log line when the database
cannot answer. New here: a ceiling per link
and DAY. The limit per address does not stop many addresses, and a link without
"Max submissions" had no other end.

The day is the UTC day. A submission that was not saved gives its place back.
"""
import contextlib

from fastapi import HTTPException

from .observability.swallow import swallow
from .pg import pg_connect

DEFAULT_PER_DAY = 200
MAX_PER_DAY = 100_000
_NOT_SAVED = {"code": "public_form_save_failed", "params": {}}
FULL = {"code": "public_form_full", "params": {}}

_DDL = """
CREATE SCHEMA IF NOT EXISTS panel;
CREATE TABLE IF NOT EXISTS panel.form_link_days (
    link_id bigint      NOT NULL,
    day     date        NOT NULL,
    used    integer     NOT NULL DEFAULT 0,
    told_at timestamptz,
    PRIMARY KEY (link_id, day)
);
CREATE TABLE IF NOT EXISTS panel.form_upload_days (
    link_id bigint NOT NULL,
    day     date   NOT NULL,
    files   bigint NOT NULL DEFAULT 0,
    bytes   bigint NOT NULL DEFAULT 0,
    PRIMARY KEY (link_id, day)
);
"""
_ready = False


def _claim_single_use(link_id: int) -> bool:
    """Atomic consume: exactly ONE submit wins a single-use link (double-click /
    parallel-tab safe). Returns True when this request holds the claim."""
    try:
        conn = pg_connect(connect_timeout=5)
        try:
            with conn, conn.cursor() as cur:
                cur.execute(
                    "UPDATE panel.form_links SET used_at=now() "
                    "WHERE id=%s AND used_at IS NULL AND revoked_at IS NULL AND expires_at > now() RETURNING id",
                    (link_id,))
                return cur.fetchone() is not None
        finally:
            conn.close()
    except Exception:
        swallow("public_form_uses._claim_single_use", link_id=link_id)
        return False


def _release_single_use(link_id: int):
    """Roll a failed claim back so a transient write error does not burn the link."""
    try:
        conn = pg_connect(connect_timeout=5)
        try:
            with conn, conn.cursor() as cur:
                cur.execute("UPDATE panel.form_links SET used_at=NULL WHERE id=%s", (link_id,))
        finally:
            conn.close()
    except Exception:
        swallow("public_form_uses._release_single_use", link_id=link_id)


def _claim_create_use(link_id: int):
    """T832 atomic counter claim: bump use_count iff the link is alive and under
    its max_uses cap. Returns (use_count_after, max_uses) or None when the claim
    lost (exhausted/revoked/expired race) -- caller answers the generic 404."""
    try:
        conn = pg_connect(connect_timeout=5)
        try:
            with conn, conn.cursor() as cur:
                cur.execute(
                    "UPDATE panel.form_links SET use_count = use_count + 1 "
                    "WHERE id=%s AND revoked_at IS NULL AND expires_at > now() "
                    "  AND (max_uses IS NULL OR use_count < max_uses) "
                    "RETURNING use_count, max_uses",
                    (link_id,))
                return cur.fetchone()
        finally:
            conn.close()
    except Exception:
        swallow("public_form_uses._claim_create_use", link_id=link_id)
        return None


def _release_create_use(link_id: int):
    """Roll a failed create back so a transient error does not eat a use."""
    try:
        conn = pg_connect(connect_timeout=5)
        try:
            with conn, conn.cursor() as cur:
                cur.execute(
                    "UPDATE panel.form_links SET use_count = GREATEST(use_count - 1, 0) "
                    "WHERE id=%s", (link_id,))
        finally:
            conn.close()
    except Exception:
        swallow("public_form_uses._release_create_use", link_id=link_id)


def _bump_use_count(link_id: int):
    try:
        conn = pg_connect(connect_timeout=5)
        try:
            with conn, conn.cursor() as cur:
                cur.execute(
                    "UPDATE panel.form_links SET use_count=use_count+1 WHERE id=%s", (link_id,))
        finally:
            conn.close()
    except Exception:
        swallow("public_form_uses._bump_use_count", link_id=link_id)


# ── the ceiling per day (T2638) ──────────────────────────────────
def per_day(link: dict) -> int:
    """The ceiling of this link; a link nobody changed has the default."""
    return int(link.get("max_per_day") or DEFAULT_PER_DAY)


def clean_per_day(raw):
    """What a person typed: a whole number, or None for the default. 400 otherwise."""
    if raw in (None, ""):
        return None
    try:
        n = int(raw)
    except (TypeError, ValueError):
        n = 0
    if isinstance(raw, (bool, float)) or not 1 <= n <= MAX_PER_DAY:
        raise HTTPException(status_code=400,
                            detail=f"Max per day must be a whole number from 1 to {MAX_PER_DAY}.")
    return n


def _run(sql, args):
    """One statement in its own transaction -> its row or None. Raises when it cannot."""
    global _ready
    conn = pg_connect(connect_timeout=5)
    try:
        with conn, conn.cursor() as cur:
            if not _ready:
                cur.execute(_DDL)
            cur.execute(sql, args)
            row = cur.fetchone() if cur.description else None
        _ready = True
        return row
    finally:
        conn.close()


def is_full(link: dict) -> bool:
    """For the page: say so before somebody types. The submit asks again, exactly."""
    try:
        row = _run("SELECT used FROM panel.form_link_days "
                   "WHERE link_id=%s AND day=(now() AT TIME ZONE 'UTC')::date", (link["id"],))
    except Exception:
        swallow("public_form_uses.is_full", link_id=link.get("id"))
        return False   # deny-ok: only the look of the page; the submit counts for itself
    return bool(row and row[0] >= per_day(link))


@contextlib.contextmanager
def one_today(link: dict):
    """Around the write: takes one of today's places, or answers 429 when none is left.
    The place comes back when the write raises. Not counted means not saved."""
    cap = per_day(link)
    try:
        row = _run("INSERT INTO panel.form_link_days AS d (link_id, day, used) "
                   "VALUES (%s, (now() AT TIME ZONE 'UTC')::date, 1) "
                   "ON CONFLICT (link_id, day) DO UPDATE SET used = d.used + 1 WHERE d.used < %s "
                   "RETURNING used, day", (link["id"], cap))
    except Exception:
        swallow("public_form_uses.one_today", link_id=link.get("id"))
        raise HTTPException(status_code=502, detail=_NOT_SAVED)
    if row is None:
        _tell_once(link, cap)
        raise HTTPException(status_code=429, detail=FULL)
    used, day = row
    try:
        yield
    except BaseException:
        try:
            _run("UPDATE panel.form_link_days SET used = GREATEST(used - 1, 0) "
                 "WHERE link_id=%s AND day=%s", (link["id"], day))
        except Exception:
            swallow("public_form_uses.give_back", link_id=link.get("id"))
        raise
    if used >= cap:
        _tell_once(link, cap)


# T2691: files a link takes in one day, sent with the form or not. Far above what the
# submissions of a day attach; it grows with "Max per day".
UPLOAD_FILES_MIN = 1_000
UPLOAD_BYTES_PER_FILE = 2 * 1024 * 1024


def take_upload(link: dict, size: int):
    """Count one file of `size` bytes against today, or 429. Not counted means not stored."""
    files = max(UPLOAD_FILES_MIN, 5 * per_day(link))
    try:
        row = _run("INSERT INTO panel.form_upload_days AS d (link_id, day, files, bytes) "
                   "VALUES (%s, (now() AT TIME ZONE 'UTC')::date, 1, %s) "
                   "ON CONFLICT (link_id, day) DO UPDATE SET files = d.files + 1, "
                   "bytes = d.bytes + EXCLUDED.bytes "
                   "WHERE d.files < %s AND d.bytes + EXCLUDED.bytes <= %s "
                   "RETURNING day", (link["id"], size, files, files * UPLOAD_BYTES_PER_FILE))
    except Exception:
        swallow("public_form_uses.take_upload", link_id=link.get("id"))
        raise HTTPException(status_code=502, detail=_NOT_SAVED)
    if row is None:
        raise HTTPException(status_code=429, detail=FULL)
    return row[0]


def give_back_upload(link: dict, size: int, day):
    """T2697: a counted file that was not stored gives its place back."""
    try:
        _run("UPDATE panel.form_upload_days SET files = GREATEST(files - 1, 0), "
             "bytes = GREATEST(bytes - %s, 0) WHERE link_id=%s AND day=%s", (size, link["id"], day))
    except Exception:
        swallow("public_form_uses.give_back_upload", link_id=link.get("id"))


def _tell_once(link: dict, cap: int):
    """One message per link and day: to every owner, and to the author of the link."""
    try:
        if not _run("UPDATE panel.form_link_days SET told_at=now() "
                    "WHERE link_id=%s AND day=(now() AT TIME ZONE 'UTC')::date AND told_at IS NULL "
                    "RETURNING link_id", (link["id"],)):
            return
        from .notifications import notify, notify_role
        from .tenant_users import get_tenant_user
        tenant, author = link["tenant_id"], link.get("created_by") or ""
        title = f"Public form \"{link.get('label') or 'without a name'}\" is full for today"
        body = (f"It took {cap} submissions today, the most this link takes in one day. Visitors are asked to "
                "come back later. It opens again at midnight UTC. "
                + (link.get("full_hint") or "If you expected so many, raise Max per day "
                   "in the window Public link; if not, revoke the link."))
        notify_role("owner", "form_full", title, tenant, body=body)
        user = get_tenant_user(author, tenant) or {}
        if user.get("active") and "owner" not in (user.get("roles") or []):
            notify(author, "form_full", title, body=body, tenant_id=tenant)
    except Exception:
        swallow("public_form_uses.tell", link_id=link.get("id"))   # the submission stands without the message
