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


def gone_tables(tenant_id):
    """{table id (str): {"name", "kinds"}} for files whose table is deleted: in the trash (its
    name is still known) or gone for good. A failed lookup answers {}: then nothing is hidden,
    held back or removable, as before T2550."""
    files = _files(tenant_id)
    if not files:
        return {}
    from .tenant_manager import tenant_app_ids   # noqa: PLC0415 -- the registry reads the database too
    app_ids = tenant_app_ids(tenant_id)
    if not app_ids:
        return {}
    try:
        # The live schema on purpose: a table made after the opened snapshot is not a deleted one.
        conn = pg_connect(_apply_snapshot=False)
        try:
            cur = conn.cursor()
            cur.execute("SELECT t.id, t.name, t.trashed OR a.trashed FROM database_table t "
                        "JOIN core_application a ON a.id = t.database_id "
                        "WHERE t.id = ANY(%s) AND t.database_id = ANY(%s)", (sorted(files), list(app_ids)))
            known = {int(r[0]): (r[1], bool(r[2])) for r in cur.fetchall()}
        finally:
            conn.close()
    except PgError:
        swallow("gone_tables.lookup", tenant=tenant_id)
        return {}
    return {str(tid): {"name": known.get(tid, (None, True))[0],
                       "kinds": sorted(k for k in map(KIND.get, subs) if k)}
            for tid, subs in sorted(files.items()) if known.get(tid, (None, True))[1]}


def held_back(gone, subdir):
    """File names of `subdir` a Publish leaves as they are in live."""
    return tuple(tid + ".json" for tid in gone) if subdir in KIND else ()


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
