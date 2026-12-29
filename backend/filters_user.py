# SPDX-License-Identifier: AGPL-3.0-or-later
"""backend/filters_user.py -- the CreatedBy / LastModifiedBy / Collaborators
registry of the filter compiler (T1565).

Moved out of filters_sql.py, unchanged line for line. Two reasons, and the first
one is the honest one: filters_sql sat at 1121 lines against a 1121 cap, so a
genuine bug fix elsewhere in it -- numeric operators on a Duration column raising
`cannot cast type interval to numeric` -- had nowhere to land. The second is that
this block earns its own file anyway: it is one field kind, it holds no module
state, and every function here takes the condition object and nothing else, which
is why the move needed no edits at all.

filters_sql re-imports `_OPS_USER`, so it still resolves as an attribute of that
module -- test_filter_op_coverage reads it as `FS._OPS_USER`, and the operator
coverage it guards is exactly the thing that must not quietly stop being checked.
"""


# ── CreatedBy / LastModifiedBy / MultipleCollaborators ───────────
def _mc_tbl(c):
    return ('database_multiplecollaborators_%d' % c.fid,
            'table%dmodel_id' % c.tid,
            'multiplecollaboratorsfield%duser_id' % c.fid)


def _mc(c): return c.fmodel == 'multiplecollaboratorsfield'


def _mc_exists(c, extra="", negate=False):
    tbl, src, _ = _mc_tbl(c)
    sql = 'EXISTS (SELECT 1 FROM "%s" mc WHERE mc."%s"=t.id%s)' % (tbl, src, extra)
    return ("NOT " + sql) if negate else sql


def _user_is(c):
    ids = c.user_ids()
    is_not = c.oper in ('user_is_not', 'unlike')
    ph = ",".join(["%s"] * len(ids))
    if _mc(c):
        _, _, ucol = _mc_tbl(c)
        if not ids:
            # A negated operator with no resolvable user matches every row, so it
            # contributes nothing; a positive one matches none.
            return None if is_not else ("false", [])
        return (_mc_exists(c, ' AND mc."%s" IN (%s)' % (ucol, ph), negate=is_not), list(ids))
    if not ids:
        return None if is_not else ("false", [])
    if is_not:
        return ("(%s IS NULL OR %s NOT IN (%s))" % (c.col, c.col, ph), list(ids))
    return ("%s IN (%s)" % (c.col, ph), list(ids))


def _user_exactly(c):
    ids = c.user_ids()
    ph = ",".join(["%s"] * len(ids))
    if _mc(c):
        if not ids:
            # T2692: "exactly nobody" only when nobody was named. A name that is no
            # account matches no row, as for "is" above.
            return ("false", []) if c.csv else (_mc_exists(c, negate=True), [])
        tbl, src, ucol = _mc_tbl(c)
        n = len(ids)
        return ('((SELECT COUNT(*) FROM "%s" mc WHERE mc."%s"=t.id) = %%s'
                ' AND (SELECT COUNT(*) FROM "%s" mc WHERE mc."%s"=t.id AND mc."%s" IN (%s)) = %%s)'
                % (tbl, src, tbl, src, ucol, ph), [n, *ids, n])
    if not ids:
        return ("false", [])
    return ("%s IN (%s)" % (c.col, ph), list(ids))


def _user_presence(c):
    empty = c.oper == "empty"
    if _mc(c):
        return (_mc_exists(c, negate=empty), [])
    return ("%s IS %s" % (c.col, "NULL" if empty else "NOT NULL"), [])


_OPS_USER = {
    **{op: _user_is for op in ("user_is", "user_is_not", "like", "unlike")},
    "user_is_exactly": _user_exactly,
    "empty": _user_presence, "not_empty": _user_presence,
}


MAX_FILTER_NAMES = 200


def user_ids(cur, tid, tenant_id, value):
    """Account ids for the names / e-mails in a user-filter operand (comma separated).
    T2430: only people of the workspace the TABLE lives in -- the instance holds every
    company's accounts, and a name typed in one must not find another's."""
    from . import filter_patterns as _pat
    names = list(dict.fromkeys(v.strip() for v in str(value).split(',') if v.strip())) if value else []
    if len(names) > MAX_FILTER_NAMES:
        from fastapi import HTTPException
        raise HTTPException(400, "A person filter takes at most %d names." % MAX_FILTER_NAMES)
    out = []
    if names:
        likes = [_pat.ilike_escape(n) for n in names]   # T2443: a name, not a pattern (% matched every account)
        cur.execute(
            "SELECT DISTINCT u.id FROM auth_user u "
            "JOIN core_workspaceuser wu ON wu.user_id = u.id "
            "JOIN core_application a ON a.workspace_id = wu.workspace_id "
            "JOIN database_table dt ON dt.database_id = a.id "
            "WHERE dt.id = %s AND (TRIM(u.first_name || ' ' || u.last_name) ILIKE ANY(%s) OR u.email ILIKE ANY(%s))",
            (tid, likes, likes)
        )
        out.extend(r[0] for r in cur.fetchall())
    for uname in names:
        out.extend(tenant_account_ids(tenant_id, uname))   # T2434
    return list(dict.fromkeys(out))   # one account once, whichever lookup found it


def tenant_account_ids(tenant_id, login):
    """T2434: a login's accounts in THIS tenant's token store. Since T2434 a write
    identity lives at user.<tenant>.<hash>@users.example.com, so the e-mail lookup
    alone misses it.

    A failed lookup FAILS the request (503), whatever raised it -- a database
    error or the pool refusing a connection (pg_connect's own 503). Falling back
    to the e-mail answer would quietly show a person fewer of "my" rows, which
    reads as data, not as an outage."""
    if tenant_id is None or "@" not in str(login):
        return ()
    from fastapi import HTTPException
    from .baserow_identity import account_ids_for_login
    from .pg import PgError
    try:
        return sorted(account_ids_for_login(tenant_id, login))
    except (PgError, HTTPException) as e:
        raise HTTPException(503, "Could not look up who you are for this filter. "
                                 "Try again in a moment.") from e
