# SPDX-License-Identifier: AGPL-3.0-or-later
# backend/gone_tables.py -- T2550
#
# Record layouts, forms, cards and saved row orders are files named by the table id. The
# table goes to Baserow's trash; its files stay, because restoring the table must bring
# them back. So Publish listed "Record layout: X" of a table that is not there, and nobody
# could take it off: PUT /api/record-layouts/{id} answers 404 without the table.
#
# The rule: files of a deleted table are not part of a Publish -- not listed, not promoted,
# the live copy untouched -- and the designer may remove them for good.
#
# T2564: deleted = in Baserow's trash or nowhere at all. A table that exists in a database
# outside the tenant's list (a detached database, which can be attached again) is NOT
# deleted: not listed, not removable, its name never read out. Publish skips its files the
# same way, so the live copy stays as it is and the draft waits for the database to return.

import os

from fastapi import HTTPException

from .interface_lock import interface_swap_lock
from .observability.swallow import swallow
from .pg import PgError, pg_connect
from .tenant_paths import NS_DRAFT, NS_LIVE, interface_dir

# subdir -> the kind word of interface_diff; row orders have none, Publish never lists them.
KIND = {"record_layouts": "layout", "record_forms": "form", "record_miniatures": "card", "manual_orders": None}


def _files(tenant_id):
    """{table id: {subdirs}} of every per-table file, draft and live."""
    out = {}
    for sub in KIND:
        for ns in (NS_DRAFT, NS_LIVE):
            try:
                names = os.listdir(interface_dir(tenant_id, sub, ns))
            except FileNotFoundError:
                continue
            for fn in names:
                if fn.endswith(".json") and fn[:-5].isdigit():
                    out.setdefault(int(fn[:-5]), set()).add(sub)
    return out


def _absent(tenant_id):
    """(deleted, outside) among the tables that have files. deleted: {table id (str): {"name",
    "kinds"}}, in the trash or gone for good. outside: ids (str) of living tables in a database
    the tenant does not list. A failed lookup answers nothing: then nothing is hidden, held
    back or removable, as before T2550."""
    files = _files(tenant_id)
    if not files:
        return {}, set()
    from .tenant_manager import tenant_app_ids   # noqa: PLC0415 -- the registry reads the database too
    app_ids = set(tenant_app_ids(tenant_id))
    if not app_ids:
        return {}, set()
    try:
        # The live schema on purpose: a table made after the opened snapshot is not a deleted one.
        conn = pg_connect(_apply_snapshot=False)
        try:
            cur = conn.cursor()
            # Every database, not only the tenant's: "not in your list" is not "deleted".
            cur.execute("SELECT t.id, t.name, t.trashed OR a.trashed, t.database_id FROM database_table t "
                        "JOIN core_application a ON a.id = t.database_id "
                        "WHERE t.id = ANY(%s)", (sorted(files),))
            known = {int(r[0]): (r[1], bool(r[2]), int(r[3]) in app_ids) for r in cur.fetchall()}
        finally:
            conn.close()
    except PgError:
        swallow("gone_tables.lookup", tenant=tenant_id)
        return {}, set()
    deleted, outside = {}, set()
    for tid, subs in sorted(files.items()):
        name, trashed, ours = known.get(tid, (None, True, False))
        if trashed:
            deleted[str(tid)] = {"name": name if ours else None,
                                 "kinds": sorted(k for k in map(KIND.get, subs) if k)}
        elif not ours:
            outside.add(str(tid))
    return deleted, outside


def gone_tables(tenant_id):
    """The deleted tables that left files: what the Publish window lists and Remove accepts."""
    return _absent(tenant_id)[0]


def unpublished_tables(tenant_id):
    """Ids (str) whose files a Publish neither lists nor promotes: deleted or outside."""
    deleted, outside = _absent(tenant_id)
    return set(deleted) | outside


def held_back(table_ids, subdir):
    """File names of `subdir` a Publish leaves as they are in live."""
    return tuple(tid + ".json" for tid in table_ids) if subdir in KIND else ()


def remove_files(tenant_id, table_id):
    """Delete the draft and live files of a DELETED table. 409 for one that exists."""
    tid = str(table_id)
    with interface_swap_lock(tenant_id):
        if tid not in gone_tables(tenant_id):
            raise HTTPException(409, "This table is not deleted, or nothing of it is left.")
        removed = []
        for sub in KIND:
            for ns in (NS_DRAFT, NS_LIVE):
                try:
                    os.remove(os.path.join(interface_dir(tenant_id, sub, ns), tid + ".json"))
                    removed.append(f"{ns}/{sub}")
                except FileNotFoundError:
                    continue
    from .table_reach import invalidate_access_caches   # noqa: PLC0415
    invalidate_access_caches()
    return removed
