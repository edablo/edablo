# SPDX-License-Identifier: AGPL-3.0-or-later
"""T2439 p.2 -- two gates of the record-form router, kept apart for its size cap.

require_parent_row: the parentRecord lock writes a link to parentCtx.rowId, so
that row must be one the caller can reach -- not any id in the tenant.
redact_fm_entry: what a NON-designer gets of a field's rules (GET /api/field-meta)."""
from fastapi import HTTPException

from .baserow_rows_common import _require_rows_in_scope


def require_parent_row(user, parent_tid, row_id):
    from .table_reach import require_table_reachable
    require_table_reachable(user, parent_tid)
    if row_id in (None, ''):
        return
    try:
        rid = int(row_id)
    except (TypeError, ValueError):
        raise HTTPException(status_code=422, detail='parentCtx.rowId must be a row id')
    _require_rows_in_scope(user, parent_tid, [rid])


_FM_ROLE_LIST_KEYS = ('roleAccess', 'editRoles', 'addRoles')


def redact_fm_entry(entry, user):
    """T2439 p.2: what a NON-designer gets of one field's rules -- enough for the
    client to decide the same thing, nothing about anyone else.

    Role lists are cut to the caller's own roles; a list the caller is not on
    becomes ["owner"], which the client reads exactly as before ("not you") and
    which says nothing about which other roles hold it. ai_fill keeps only what
    the grid reads (enabled + the source it groups by): the prompt, the
    instructions and the model are the designer's, and they cost money."""
    if not isinstance(entry, dict):
        return entry
    out = dict(entry)
    from .permissions_common import effective_roles
    mine = set(effective_roles(user))   # the REAL role set off the user record (current has no top-level 'roles')
    for k in _FM_ROLE_LIST_KEYS:
        lst = out.get(k)
        if isinstance(lst, list) and lst:
            out[k] = [r for r in lst if r in mine] or ['owner']
    af = out.get('ai_fill')
    if isinstance(af, dict):
        src = af.get('source') if isinstance(af.get('source'), dict) else {}
        keep_src = {kk: src[kk] for kk in ('kind', 'field_id') if kk in src}
        out['ai_fill'] = {'enabled': af.get('enabled') is True, **({'source': keep_src} if keep_src else {})}
    return out
