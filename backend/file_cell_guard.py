# SPDX-License-Identifier: AGPL-3.0-or-later
# backend/file_cell_guard.py -- T2604: which stored files a row write may put into
# a file cell.
#
# The file store is one pool for every workspace and the database service checks
# only that a stored name exists. Reading a file needs a link signed for the
# reader's workspace (file_tokens), and a row answer signs every file it carries.
# So the rule for what may be WRITTEN into a file cell is the rule for what the
# workspace may read, and it lives here, in one place, called from
# validate.validate_write -- the step every row write with a payload passes
# (single, bulk, import, duplicate, forms, timeline, AI fill, assistant, tokens).
#
# A stored name is accepted in a file cell when ONE of these holds:
#   (a) it is already in that same cell;
#   (b) this workspace owns it (file_tokens ledger: uploads through the panel,
#       copies made by the server, files a cell of this workspace held before);
#   (c) it is in a record of this workspace that the person can read
#       (table reachable, field not hidden from the role, row inside the role's
#       row rule) -- this is what covers files that arrived through an
#       integration or before the ledger existed.
# A public form has no person: there (a) holds, and otherwise only names uploaded
# through that same link (PUBLIC_TABLE).
#
# Anything else is refused before the upstream call, so nothing is stored and
# nothing is signed. A check that cannot be made (database error, rules that will
# not read) REFUSES with 503 (T1422), it never lets the write through.
import contextvars
import csv
import io
import json
import threading

from fastapi import HTTPException

from . import file_tokens as _ft
from .limits import require_store_room   # T2704
from .observability.swallow import swallow
from .permissions_common import refuse_unreadable

CODE = "file_not_allowed"
PUBLIC_TABLE = "panel.public_form_file_names"

# A public form submit sets the link id for the length of the request: the cores
# it calls run with a stand-in user, and that stand-in must not lend its rights.
_public_link = contextvars.ContextVar("file_cell_public_link", default=None)
# Names the server itself made while building this write (a duplicate re-uploads
# every file of the row it copies).
_server_made = contextvars.ContextVar("file_cell_server_made", default=None)

_ddl_done = False
_ddl_lock = threading.Lock()


# ── request context ──────────────────────────────────────────────
def public_scope(link_id):
    """Mark this request as a public form submit of `link_id`
    (public_link_author sets it). Not ended by hand: every request runs in its
    own copy of the context. Returns the token for public_scope_end (tests)."""
    return _public_link.set(str(link_id) if link_id is not None else "")


def public_scope_end(token):
    _public_link.reset(token)


def trust_server_copy(file):
    """A file ({name, ...}) the server has just stored itself for the write it is
    building. Returns it."""
    name = (file or {}).get("name")
    if isinstance(name, str) and name:
        made = _server_made.get()
        if made is None:
            made = set()
            _server_made.set(made)
        made.add(name)
    return file


# ── uploads of a public form ─────────────────────────────────────
def _ensure_public(cur):
    global _ddl_done
    if _ddl_done:
        return
    with _ddl_lock:
        if _ddl_done:
            return
        cur.execute("CREATE SCHEMA IF NOT EXISTS panel")
        cur.execute(
            f"CREATE TABLE IF NOT EXISTS {PUBLIC_TABLE} ("
            "  link_id    TEXT        NOT NULL,"
            "  name       TEXT        NOT NULL,"
            "  created_at TIMESTAMPTZ NOT NULL DEFAULT now(),"
            "  PRIMARY KEY (link_id, name))")
        _ddl_done = True


def register_public_upload(link_id, name):
    """Record that `name` was uploaded through public link `link_id`. Raises on a
    database failure: an upload nobody can attach afterwards must not look fine."""
    if link_id is None or not isinstance(name, str) or not _ft.LEDGER_NAME.match(name):
        return
    conn = _ft._conn()
    try:
        with conn, conn.cursor() as cur:
            _ensure_public(cur)
            cur.execute(f"INSERT INTO {PUBLIC_TABLE} (link_id, name) VALUES (%s, %s) "
                        "ON CONFLICT DO NOTHING", (str(link_id), name))
    finally:
        conn.close()


def public_upload_names(link_id, names):
    """The subset of `names` uploaded through this public link. Raises on a
    database failure."""
    names = sorted({n for n in names if isinstance(n, str)})   # noqa: collation -- media ids
    if not link_id or not names:
        return set()
    conn = _ft._conn()
    try:
        with conn, conn.cursor() as cur:
            _ensure_public(cur)
            cur.execute(f"SELECT name FROM {PUBLIC_TABLE} WHERE link_id=%s AND name = ANY(%s)",
                        (str(link_id), names))
            return {r[0] for r in cur.fetchall()}
    finally:
        conn.close()


# ── the cell ─────────────────────────────────────────────────────
def names_in(value):
    """Stored names in a file cell value, as written or as read."""
    out = []
    if isinstance(value, list):
        for item in value:
            name = item.get("name") if isinstance(item, dict) else item
            if isinstance(name, str) and name and name not in out:
                out.append(name)
    return out


def as_written(value):
    """A file cell value in the one form that is checked and sent on: None, or
    a list of {name, ...}. The database service also reads a text of names
    separated by commas and a list of bare names; both become that list here
    (its own split rule), so what is checked is exactly what is stored.
    -> (value, True), or (None, False) for anything that is not a file cell."""
    if value is None:
        return None, True
    if isinstance(value, str):
        text = value.strip()
        value = next(csv.reader(io.StringIO(text), delimiter=",", quotechar='"',
                                skipinitialspace=True), []) if text else []
    if not isinstance(value, list):
        return None, False
    out = []
    for item in value:
        if isinstance(item, str):
            item = {"name": item}
        if not isinstance(item, dict) or not isinstance(item.get("name"), str) or not item["name"]:
            return None, False
        out.append(item)
    return out, True


def _cells_now(cur, tid, row_id, field_ids):
    """{field id: names} of the row as it is stored."""
    cols = ", ".join('"field_%d"' % int(f) for f in field_ids)
    cur.execute('SELECT %s FROM "database_table_%d" WHERE id = %%s' % (cols, int(tid)), (int(row_id),))
    row = cur.fetchone()
    if not row:
        return {}
    return {fid: set(names_in(_as_list(v))) for fid, v in zip(field_ids, row)}


def _as_list(v):
    if isinstance(v, str):
        try:
            v = json.loads(v)
        except ValueError:
            return []   # deny-ok: a cell that will not read holds no name, so nothing counts as "already there"
    return v if isinstance(v, list) else []


# ── (c) a record of this workspace the person can read ───────────
def _file_columns(cur, tenant_id):
    """{table id: [field ids]} of every file field in the workspace's tables."""
    from .tenant_manager import tenant_app_ids
    apps = [int(a) for a in tenant_app_ids(tenant_id)]
    if not apps:
        return {}
    cur.execute(
        "SELECT f.table_id, f.id FROM database_field f "
        "JOIN database_table t ON t.id = f.table_id "
        "JOIN django_content_type ct ON ct.id = f.content_type_id "
        "WHERE t.database_id = ANY(%s) AND NOT t.trashed AND NOT f.trashed "
        "AND ct.model = 'filefield' ORDER BY f.table_id, f.id", (apps,))
    out = {}
    for table_id, fid in cur.fetchall():
        out.setdefault(int(table_id), []).append(int(fid))
    return out


def _table_open(current, tenant_id, table_id):
    """May this person read rows of the table at all? False for 'no'; any other
    failure raises."""
    from .table_reach import require_table_reachable
    from .tenant_context import require_table_in_tenant
    try:
        require_table_in_tenant(table_id, tenant_id)
        require_table_reachable(current, table_id)
    except HTTPException as e:
        if e.status_code in (403, 404):
            return False
        raise
    return True


def readable_names(cur, tenant_id, current, names, first_table=None):
    """The subset of `names` found in a file cell the person can read."""
    from .permissions_fields import blocked_cols_for_request
    from .row_scope import row_scope_ids
    left, found = set(names), set()
    columns = _file_columns(cur, tenant_id)
    order = sorted(columns, key=lambda t: (t != first_table, t))
    for table_id in order:
        if not left:
            break
        if not _table_open(current, tenant_id, table_id):
            continue
        blocked = blocked_cols_for_request(current, table_id) or set()
        cols = ["field_%d" % f for f in columns[table_id] if "field_%d" % f not in blocked]
        if not cols:
            continue
        wanted = sorted(left)   # noqa: collation -- media ids
        where = " OR ".join('"%s" @> %%s::jsonb' % c for c in cols for _n in wanted)
        params = [json.dumps([{"name": n}]) for _c in cols for n in wanted]
        cur.execute('SELECT id, %s FROM "database_table_%d" WHERE NOT trashed AND (%s)'
                    % (", ".join('"%s"' % c for c in cols), table_id, where), params)
        rows = cur.fetchall()
        if not rows:
            continue
        scope = row_scope_ids(table_id, current)   # None = no row rule for this person
        for row in rows:
            if scope is not None and row[0] not in scope:
                continue
            for cell in row[1:]:
                hit = left & set(names_in(_as_list(cell)))
                found |= hit
                left -= hit
    return found


# The search above reads every table with a file field, so it is bounded: a write that
# brings more unknown names than this gets no search, and what one request did not find
# it does not look for again on its next row.
MAX_SEARCHED_NAMES = 200
_not_found = contextvars.ContextVar("file_names_not_found", default=None)


def _searched(cur, tenant_id, current, names, table_id):
    missed = _not_found.get()
    if missed is None:
        missed = set()
        _not_found.set(missed)
    who = str((current.get("session") or {}).get("login") or current.get("email") or "")
    ask = {n for n in names if (tenant_id, who, table_id, n) not in missed}
    if not ask or len(ask) > MAX_SEARCHED_NAMES:
        return set()
    found = readable_names(cur, tenant_id, current, ask, first_table=table_id)
    missed.update((tenant_id, who, table_id, n) for n in ask - found)
    return found


# ── the decision ─────────────────────────────────────────────────
def check(cur, table_id, row_id, tenant_id, current, cells, payload=None):
    """`cells` = {field title: (field id, value)} of the file fields in one row
    write. Returns {field title: {code, params}} for every cell that names a file
    the write may not carry, or whose value is not a file cell at all; empty when
    all are fine. Every accepted value is put into `payload` (the dict the caller
    sends on) in its list form, see as_written. `cur` is a cursor on the data
    database (validate_write's)."""
    errors, listed = {}, {}
    for title, (fid, value) in cells.items():
        value, fine = as_written(value)
        if not fine:
            errors[title] = {"code": CODE, "params": {"count": 0}}
            continue
        listed[title] = (fid, value)
        if payload is not None:
            payload[title] = value
    if not listed:
        return errors
    try:
        errors.update(_check(cur, int(table_id), row_id, tenant_id, current, listed))
        return errors
    except HTTPException:
        raise
    except Exception:
        refuse_unreadable("file_cell_guard.check", table=table_id, row=row_id)


def _check(cur, tid, row_id, tenant_id, current, cells):
    wanted = {title: names_in(value) for title, (_fid, value) in cells.items()}
    if not row_id and not any(wanted.values()):
        return {}
    fids = {title: int(fid) for title, (fid, _v) in cells.items()}
    have = _cells_now(cur, tid, row_id, sorted(set(fids.values()))) if row_id else {}
    made = _server_made.get() or set()
    new = {title: [n for n in names if n not in have.get(fids[title], set()) and n not in made]
           for title, names in wanted.items()}
    pending = {n for names in new.values() for n in names}
    link = _public_link.get()
    if pending and tenant_id:
        if link is not None:
            pending -= public_upload_names(link, pending)
        elif current:
            pending -= _ft.owned_names(tenant_id, pending)
            if pending:
                pending -= _searched(cur, tenant_id, current, pending, tid)
    errors = {title: {"code": CODE, "params": {"count": len([n for n in names if n in pending])}}
              for title, names in new.items() if any(n in pending for n in names)}
    if not errors and link is None and tenant_id and current:
        _keep_removed(tenant_id, wanted, have, fids)
    return errors


def _keep_removed(tenant_id, wanted, have, fids):
    """A file taken out of a cell stays this workspace's, so the removal can be
    undone. Best effort: a failure here only costs that undo."""
    gone = set()
    for title, names in wanted.items():
        gone |= have.get(fids[title], set()) - set(names)
    if not gone:
        return
    try:
        _ft.register(tenant_id, gone, "cell")
    except Exception:   # noqa: BLE001 -- psycopg2/OS errors
        swallow("file_cell_guard.keep_removed", tenant=tenant_id)


def copy_cell_files(val, current, copy):
    """The attachments of one cell for a duplicate, `copy(file)` -> the new file or None.
    A file the cell lists more than once is copied once (T2704), and what is copied
    counts against the day's room."""
    made, out = {}, []
    for f in val:
        if not isinstance(f, dict) or not f.get("name"):
            continue
        if f["name"] not in made:
            require_store_room(current, f.get("size"))
            made[f["name"]] = copy(f)
        if made[f["name"]]:
            out.append({**made[f["name"]], "visible_name": f.get("visible_name") or f["name"]})
    return out
