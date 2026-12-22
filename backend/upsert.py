# SPDX-License-Identifier: AGPL-3.0-or-later
"""One home for "match an existing row by a key field, or insert" (T1164).

T1071 built this branch for ONE channel -- the panel form -- and deliberately
kept it there: the endpoint owned the lookup, the refusal rules and the
sentinel. T1165/T1166/T1167 widen it to the public link, the importer and the
link picker, and four copies of a rule whose failure mode is "silently write
somebody else's row" is not a shape this codebase keeps. So the parts that are
the SAME in every channel live here, and the parts that differ stay at the call
site, where the difference has a name:

  same everywhere   resolving the key field, the matchable-type restriction,
                    turning "the lookup did not answer" into a refusal, the
                    advisory lock that closes the insert/insert race (T1169)
  per channel       who may use the key at all (role gate in the panel form,
                    an explicit per-link opt-in on the public link, a chosen
                    key column in the importer), and what a match is allowed to
                    overwrite

The one invariant worth stating out loud, because getting it backwards
duplicates the very row the caller meant to update: a lookup that FAILS is
REFUSE, never "no match". validate.unique_match_ids returns None for that case
precisely so it cannot be confused with []; this module converts it to the
REFUSE sentinel so no caller can `if not ids: create`.
"""
import hashlib
from decimal import Decimal, InvalidOperation
from time import monotonic as _time, sleep as _sleep

from . import sql_ident as _sid
from .pg import pg_connect
from .validate import unique_match_ids, _UNIQUE_MODELS, _num


class _OutOfScope:
    """Sentinel (T1764): the key DID match a row, and that row is outside the
    caller's row boundary.

    A third answer was unavoidable, and collapsing it into either of the other
    two is a different bug each way. Read as "no match", the upsert CREATES --
    a duplicate of a record the caller will never see, so nobody reports it and
    the data quietly forks. Read as "match", the upsert UPDATES somebody else's
    row. Both are silent; only a distinct answer lets the caller refuse.

    Not falsy, for the same reason REFUSE is not: `if not matched: create` must
    raise rather than guess."""
    __slots__ = ()

    def __repr__(self):
        return "<upsert.OUT_OF_SCOPE>"

    def __bool__(self):
        raise TypeError(
            "upsert.OUT_OF_SCOPE is not a boolean: a key that matched a row the "
            "caller may not see must be refused explicitly, never fall through "
            "to the create branch (that writes a duplicate) or the update branch "
            "(that writes somebody else's row).")


class _Refuse:
    """Sentinel: the key lookup did not answer. Falsy checks on it are a bug, so
    it is deliberately NOT falsy -- `if not matched:` on a REFUSE would insert."""
    __slots__ = ()

    def __repr__(self):
        return "<upsert.REFUSE>"

    def __bool__(self):
        raise TypeError(
            "upsert.REFUSE is not a boolean: a failed key lookup must be handled "
            "explicitly (refuse), never fall through to the create branch.")


REFUSE = _Refuse()
OUT_OF_SCOPE = _OutOfScope()


def resolve_key_field(tid: int, key_fid):
    """The schema entry for a configured key field, or None when it is unusable.

    None means "no usable key" -> the caller falls back to a plain INSERT, which
    is the pre-upsert behaviour and leaks nothing. Unusable covers a field that
    no longer exists AND a field whose type is not matchable: select / link /
    date / boolean / file / collaborator are excluded on purpose (T1071), because
    equality on them is either ambiguous or meaningless as an identity.
    """
    if not key_fid:
        return None
    try:
        from .ai_common import _fetch_schema
        _tname, fields = _fetch_schema(tid)
    except Exception as e:
        print(f"[UPSERT] schema read failed (table={tid}): {e}")
        return REFUSE
    fld = next((f for f in fields
                if f.get("fid") == key_fid or f.get("id") == key_fid), None)
    if fld is None or fld.get("model") not in _UNIQUE_MODELS:
        return None
    return fld


def field_col(fld: dict) -> str:
    """The `field_<id>` column name for a schema entry, whichever shape it uses."""
    fid = fld.get("id")
    if str(fid or "").startswith("field_"):
        return str(fid)
    return f"field_{fld.get('fid')}"


def visible_ids(tid: int, current):
    """The row ids `current` may see in `tid`, or None when nothing restricts
    them (T1764). None is "no boundary here", NOT "nothing visible" -- the two
    read alike at a call site and mean opposite things, so callers compare
    against None explicitly.

    `current` of None means "no session to scope by" and is the PUBLIC form's
    answer: a link with no logged-in caller has no role, so it has no row
    boundary, exactly as T1756/T1757 decided for the write side. Said here
    rather than left to each caller, because an unstated exemption is the thing
    that later reads as an oversight."""
    if current is None:
        return None
    from .row_scope import row_scope_ids     # lazy: row_scope stands on filters_sql
    return row_scope_ids(tid, current)


def _scoped(matched, visible):
    """`matched` (a list of row ids) judged against the caller's boundary.
    -> the same list, or OUT_OF_SCOPE when ANY match lies outside it.

    ANY, not "the ones inside": if a key matched two rows and one is hidden,
    narrowing to the visible one would update a row while a second row silently
    holds the same key -- which is the ambiguity the duplicate-key refusal
    already exists to prevent, arrived at from the other side."""
    if visible is None or not matched:
        return matched
    return matched if all(r in visible for r in matched) else OUT_OF_SCOPE


def match_ids(tid: int, fld: dict, value, limit: int = 2, current=None):
    """Row ids holding `value` in `fld`: [] (insert), [id] (update), a longer
    list (ambiguous -- the caller refuses), REFUSE (unknown) or OUT_OF_SCOPE
    (matched a row this caller may not see -- T1764)."""
    ids = unique_match_ids(tid, field_col(fld), fld.get("model"), value, limit=limit)
    if ids is None:
        return REFUSE
    return _scoped(ids, visible_ids(tid, current))


def match_ids_bulk(tid: int, fld: dict, values, current=None, fold=False):
    """The same question asked once for MANY values (T1166): one
    `WHERE col IN (...)` instead of a query per row, because an import of 5000
    rows would otherwise be 5000 round trips and simply never finish.

    Returns {normalized value -> [row id, ...]} or REFUSE. A value absent from
    the map has no match; a value mapping to more than one id is ambiguous and
    the caller must refuse it exactly as the single-row path does.

    `fold` (T2433) ignores letter case; the map is then keyed by the folded
    value, and two rows that differ only in case come back as one ambiguous key.

    Keys are normalized with `norm_value` so the caller can look a row's own
    value up without repeating the comparison rules the SQL uses.
    """
    model = fld.get("model")
    if model not in _UNIQUE_MODELS:
        return {}
    wanted = []
    seen = set()
    for v in values:
        nv = norm_value(model, v, fold)
        if nv is None or nv in seen:
            continue
        seen.add(nv)
        wanted.append(nv)
    if not wanted:
        return {}
    col = field_col(fld)
    try:
        bare = col[6:] if col.startswith("field_") else col
        column = _sid.col(bare)
        if model == "numberfield":
            sql = (f'SELECT "{column}", id FROM {_sid.tbl(tid)} '
                   f'WHERE trashed = false AND "{column}" = ANY(%s) ORDER BY id')
        else:
            lhs = f'lower("{column}"::text)' if fold else f'"{column}"::text'
            sql = (f'SELECT "{column}"::text, id FROM {_sid.tbl(tid)} '
                   f'WHERE trashed = false AND {lhs} = ANY(%s) ORDER BY id')
        conn = pg_connect()
        try:
            cur = conn.cursor()
            cur.execute(sql, (wanted,))
            out = {}
            for val, rid in cur.fetchall():
                out.setdefault(_key_of(model, val, fold), []).append(rid)
            # T1764: judged per KEY, after the one query -- the boundary is the
            # same for every key in the run, so it is read once.
            vis = visible_ids(tid, current)
            if vis is not None:
                out = {k: _scoped(v, vis) for k, v in out.items()}
            return out
        finally:
            conn.close()
    except Exception as e:
        print(f"[UPSERT] bulk key lookup failed (table={tid} field={col}): {e}")
        return REFUSE


def norm_value(model, val, fold=False):
    """The comparison form of a key value, or None when it can never match.

    Mirrors validate.unique_match_ids: an empty / blank value matches NOTHING
    (a blank key is a plain create, not a match on every blank row), and a
    numeric key compares as a number so "7" and 7 are the same key.
    """
    if val is None:
        return None
    if isinstance(val, str) and not val.strip():
        return None
    if model == "numberfield":
        n = _num(val)
        return None if n is None else _key_of(model, n)
    return _key_of(model, val, fold)


def _key_of(model, val, fold=False):
    """Map a raw SQL value onto the same key `norm_value` produces."""
    if model == "numberfield":
        try:
            d = Decimal(str(val))
            return format(d.normalize(), "f")
        except (InvalidOperation, ValueError):   # T1300: Decimal() refuses non-numeric text as InvalidOperation
            return str(val)
    return str(val).lower() if fold else str(val)


def filled_only(values: dict) -> dict:
    """The subset of a submission that actually carries a value (T1165).

    the maintainer's rule for the public link, 2026-08-26: a match may OVERWRITE, but a
    field left blank in the submission must not CLEAR what the row already
    holds. So an empty string / null / empty list is dropped rather than
    written. `False` and `0` are values, not blanks, and stay.
    """
    out = {}
    for k, v in (values or {}).items():
        if v is None:
            continue
        if isinstance(v, str) and not v.strip():
            continue
        if isinstance(v, (list, dict)) and not v:
            continue
        out[k] = v
    return out


# ── T1169: the insert/insert race ────────────────────────────────
# Baserow has no UNIQUE constraint on the column, so two submits carrying the
# same key can both find nothing and both insert. The window is real for every
# channel where writes arrive in parallel -- the public link and the importer
# above all -- so lookup and write happen while holding a PG advisory lock.
#
# The lock key is (table id, key field id), NOT (table, field, VALUE). Coarser
# than strictly necessary, and that is the point: every channel then takes the
# SAME lock, so they exclude each other. Two granularities would not compose --
# a batch holding a per-table lock would not block a form holding a per-value
# one, and the race would survive in exactly the mixed case it was built for.
#
# The lock lives on a DEDICATED connection (`_apply_snapshot=False` bypasses the
# pool), because a session-level advisory lock survives a pooled connection being
# handed back. A real close() releases it unconditionally -- there is no path,
# exception or otherwise, that leaks a lock onto a connection someone else reuses.
_LOCK_TIMEOUT_S = 10.0
_LOCK_POLL_S = 0.05


class key_lock:
    """Context manager serialising upserts on one (table, key field).

    Best effort by design: if the lock cannot be taken (no database, contention
    past the timeout) the body still runs. Refusing the write would trade a rare
    duplicate -- which the next submit reports loudly, see T1169 -- for a certain
    outage, and that is the worse bargain.
    """

    def __init__(self, tid: int, fld: dict):
        self.k1 = int(tid) & 0x7FFFFFFF
        col = field_col(fld)
        bare = col[6:] if col.startswith("field_") else col
        try:
            self.k2 = int(bare) & 0x7FFFFFFF
        except (TypeError, ValueError):
            self.k2 = int(hashlib.sha1(str(bare).encode()).hexdigest()[:8], 16) & 0x7FFFFFFF
        self._conn = None
        self.held = False

    def __enter__(self):
        try:
            conn = pg_connect(_apply_snapshot=False, connect_timeout=5)   # conn-ok: held for the lock, closed in __exit__
        except Exception as e:
            print(f"[UPSERT] advisory lock unavailable (table={self.k1}): {e}")
            return self
        try:
            conn.autocommit = True
            deadline = _time() + _LOCK_TIMEOUT_S
            while True:
                with conn.cursor() as cur:
                    cur.execute("SELECT pg_try_advisory_lock(%s, %s)", (self.k1, self.k2))
                    if cur.fetchone()[0]:
                        self._conn = conn
                        self.held = True
                        return self
                if _time() >= deadline:
                    print(f"[UPSERT] advisory lock timed out (table={self.k1} field={self.k2}); "
                          "proceeding unserialised")
                    break
                _sleep(_LOCK_POLL_S)
        except Exception as e:
            print(f"[UPSERT] advisory lock failed (table={self.k1}): {e}")
        try:
            conn.close()
        except Exception:   # silent-ok: a close that throws already dropped the socket
            pass
        return self

    def __exit__(self, exc_type, exc, tb):
        conn, self._conn = self._conn, None
        self.held = False
        if conn is None:
            return False
        try:
            with conn.cursor() as cur:
                cur.execute("SELECT pg_advisory_unlock(%s, %s)", (self.k1, self.k2))
        except Exception:   # silent-ok: close() in `finally` is what really releases
            pass
        finally:
            try:
                conn.close()      # dedicated connection: close releases regardless
            except Exception:   # silent-ok: a dead session has released the lock already
                pass
        return False
