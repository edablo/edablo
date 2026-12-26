# SPDX-License-Identifier: AGPL-3.0-or-later
"""T2436 -- what a snapshot freezes besides the tables.

A snapshot held the rows and the fields only, so "the company as it was on Tuesday"
had no pages, menu, record layouts or settings in it. From now on they are stored in
the snapshot's own schema, in one table `edablo_files (path, content)`: written in the
same transaction as the rows, gone with the same DROP SCHEMA, never a file on the disk.

T2632: the automations too (copy_automations.py), read through Baserow's API just before
the transaction opens (T2636) and stored without keys, tokens, passwords and trigger addresses.

ALLOWLIST, not a list of what to leave out: a new file or folder of a company stays
out until somebody adds it here. `tenant_settings/ai.json`, passwords, tokens, keys,
2FA, public links and publish history are out on purpose.
"""
from __future__ import annotations

import json
import os
import re
import time

from psycopg2 import sql

FILES_TABLE = "edablo_files"

# Draft and live, the folders a page is made of.
_INTERFACE_DIRS = ("page_configs", "record_layouts", "record_forms", "record_miniatures",
                   "manual_orders", "sidebar_config")
# Not split into draft and live.
_FLAT_DIRS = ("raw_views", "field_meta", "conditional_rollups", "import_presets")
_SETTINGS = ("settings.json", "row_scope.json", "table_access.json", "widget_boundary.json",
             "ai_profile.json")
_JSON = re.compile(r"[A-Za-z0-9_-]{1,120}\.json")
_IMAGE = re.compile(r"[A-Za-z0-9_@-][A-Za-z0-9_.@-]{0,120}\.(?:png|jpe?g|svg|webp|gif)")
_USER_FIELDS = ("email", "name", "role", "roles", "active", "designer", "developer")


def _files(folder, *patterns):
    """(name, path) of the plain files of `folder` that fit; a symlink never does."""
    try:
        with os.scandir(folder) as it:
            found = [(e.name, e.path) for e in it if e.is_file(follow_symlinks=False)
                     and any(p.fullmatch(e.name) for p in patterns)]
    except FileNotFoundError:
        return []
    return sorted(found)


def interface_files(root):
    """Yield (path in the copy, path on disk) for one company's data folder."""
    for ns in ("live", "draft"):
        for d in _INTERFACE_DIRS:
            kinds = (_JSON, _IMAGE) if d == "sidebar_config" else (_JSON,)
            for name, path in _files(os.path.join(root, ns, d), *kinds):
                yield f"interfaces/{ns}/{d}/{name}", path
    for d in _FLAT_DIRS:
        for name, path in _files(os.path.join(root, d), _JSON):
            yield f"interfaces/{d}/{name}", path
    for name, path in _files(os.path.join(root, "avatars"), _IMAGE):
        yield f"interfaces/avatars/{name}", path
    for name in _SETTINGS:
        path = os.path.join(root, "tenant_settings", name)
        if os.path.isfile(path) and not os.path.islink(path):
            yield f"settings/{name}", path


def _dump(value):
    return json.dumps(value, ensure_ascii=False, default=str, indent=1).encode("utf-8")


def _rows(cur, table, columns, tenant_id):
    """The company's rows of one panel.* table as dicts; [] when nobody has used the
    feature yet and the table does not exist."""
    cur.execute("SELECT to_regclass(%s)", ("panel." + table,))
    if cur.fetchone()[0] is None:
        return []
    cur.execute(sql.SQL("SELECT {} FROM panel.{} WHERE tenant_id = %s ORDER BY id").format(
        sql.SQL(", ").join(map(sql.Identifier, columns)), sql.Identifier(table)), (tenant_id,))
    return [dict(zip(columns, r)) for r in cur.fetchall()]


def panel_records(cur, tenant_id):
    """Yield (path, bytes) for what the panel keeps in its own tables."""
    from .tenant_users import list_tenant_users
    users = [{k: u.get(k) for k in _USER_FIELDS} for u in list_tenant_users(tenant_id) or []]
    yield "settings/users.json", _dump(users)
    yield "data/comments.json", _dump(_rows(cur, "comments", (
        "id", "table_id", "row_id", "author", "body", "parent_comment_id", "created_at",
        "edited_at", "resolved"), tenant_id))
    yield "settings/notification_rules.json", _dump(_rows(cur, "notif_rules", (
        "id", "table_id", "date_field_id", "offsets", "kind", "recipient_mode", "recipient",
        "active"), tenant_id))


def freeze(cur, schema, tenant_id, data_root=None, flows=None):
    """Write the files into `schema`, in the caller's transaction. -> how many.
    `flows` is what read_automations() gave BEFORE that transaction was opened.
    `data_root` is the company's folder; a background thread has to be told, because
    the beta channel's choice of folder lives in the request."""
    if data_root is None:
        from .tenant_paths import tenant_data_root
        data_root = tenant_data_root(tenant_id)
    table = sql.Identifier(schema, FILES_TABLE)
    cur.execute(sql.SQL("CREATE TABLE {} (path text PRIMARY KEY, content bytea NOT NULL)").format(table))
    put = sql.SQL("INSERT INTO {} VALUES (%s, %s)").format(table)
    n = 0
    for path, disk in interface_files(data_root):
        try:
            with open(disk, "rb") as f:
                content = f.read()
        except FileNotFoundError:
            continue        # deleted since the folder was listed: it is not part of this moment
        cur.execute(put, (path, content))
        n += 1
    for path, content in panel_records(cur, tenant_id):
        cur.execute(put, (path, content))
        n += 1
    for path, content in flows or ():
        cur.execute(put, (path, content))
        n += 1
    return n


READ_LIMIT = 60       # seconds


def read_automations(tenant_id, limit=None):
    """([(path, bytes)] of the automations, already without their secrets, ""), or (None, the
    name of the one that could not be read, "" when none of them could).

    T2636: called BEFORE the snapshot's transaction opens. They come over HTTP, two calls
    for each automation, and that transaction holds a lock on every table of the company
    until it ends: a Baserow that is slow to answer must not hold them.

    T2632: all of them or none. A snapshot that holds them says so with
    automations/index.json, and only then. Baserow not answering must not cost the snapshot
    its rows and pages, so the failure is reported and the snapshot says "no automations"
    (a copy to download refuses: snapshot_manager).

    `limit` (seconds, looked at after each automation) is for the snapshots somebody waits
    for: before a restore, an Undo or a conversion, and those of the schedule."""
    try:
        out, start = [], time.monotonic()
        for item in automation_files(tenant_id):
            out.append(item)
            if limit and time.monotonic() - start > limit:
                raise TimeoutError("the automations took longer than %d s" % limit)
        return out, ""
    except Exception as e:  # noqa: BLE001 -- reported; the snapshot is honest about what it lacks
        from .observability.swallow import swallow
        from .copy_automations import Unreadable
        swallow("copy_freeze.automations", exc=e, tenant=tenant_id)
        return None, str(e) if isinstance(e, Unreadable) else ""


def automation_files(tenant_id):
    """(path, bytes) of the company's automations. A name of this module, so a test without
    a Baserow puts its own in."""
    from .copy_automations import of_company
    return of_company(tenant_id)


def has_files(cur, schema):
    """False for a snapshot taken before T2436: it holds data only."""
    cur.execute("SELECT 1 FROM information_schema.tables WHERE table_schema = %s AND table_name = %s",
                (schema, FILES_TABLE))
    return cur.fetchone() is not None


def has_automations(cur, schema):
    """False for a snapshot taken before T2632: it does not hold the automations."""
    if not has_files(cur, schema):
        return False
    cur.execute(sql.SQL("SELECT 1 FROM {} WHERE path = 'automations/index.json'").format(sql.Identifier(schema, FILES_TABLE)))
    return cur.fetchone() is not None


def read_files(cur, schema):
    """Yield (path, bytes), one at a time."""
    table = sql.Identifier(schema, FILES_TABLE)
    cur.execute(sql.SQL("SELECT path FROM {} ORDER BY path").format(table))
    for (path,) in cur.fetchall():
        cur.execute(sql.SQL("SELECT content FROM {} WHERE path = %s").format(table), (path,))
        yield path, bytes(cur.fetchone()[0])
