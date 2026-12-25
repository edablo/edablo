# SPDX-License-Identifier: AGPL-3.0-or-later
# backend/form_parent_link.py -- T2602: a locked "Parent record" default on a link to
# ANOTHER table than the parent's. The value is what the parent record itself links to
# there (the machine of the booking), read here and never taken from the client. The
# same rule as frontend/src/utils/parentLinks.js: exactly one such link, else nothing.


def links_of_parent(parent_table, row_id, target_table, user):
    from .also_set import _ids, read
    from .pg import pg_connect
    from .schema_lookup import field_catalog, link_meta_many
    conn = pg_connect()
    try:
        cur = conn.cursor()
        names = {fid: name for fid, name, _m in field_catalog(cur, int(parent_table))}
        hits = [f for f, meta in link_meta_many(cur, list(names)).items() if int(meta[0]) == int(target_table)]
    finally:
        conn.close()
    if len(hits) != 1:
        return []
    return [{'id': i} for i in _ids(read(parent_table, row_id, user).get(names[hits[0]]))]
