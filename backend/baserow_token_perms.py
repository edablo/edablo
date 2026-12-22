# SPDX-License-Identifier: AGPL-3.0-or-later
# backend/baserow_token_perms.py
# Panel-minted API tokens: owner, permissions and scopes, PG direct.
# Split out of baserow_identity.py (T2434, file-size cap) as one block: it reads
# nothing from that module but a connection. baserow_identity re-exports every
# name, so `baserow_identity.set_token_permissions` (and tests that replace it
# there) keep working unchanged.


def _pg():
    from .pg import pg_connect
    return pg_connect()


def reassign_token_owner(baserow_token_id, user_id) -> None:
    """Repoint a Baserow database token at a different owning user (PG direct).
    The token KEY is unchanged -- anything already using it keeps working; only the
    created_by / last_modified_by attribution of the token's writes changes. Used
    to hand the panel-minted n8n token to its automation bot without a re-paste."""
    conn = _pg()
    try:
        cur = conn.cursor()
        cur.execute("UPDATE database_token SET user_id=%s WHERE id=%s",
                    (int(user_id), int(baserow_token_id)))
        conn.commit()
        cur.close()
    finally:
        conn.close()


# ---- token permissions + delete (PG direct, T249) ---------------------------
# Baserow's REST /api/database/tokens/* is scoped to the AUTHENTICATED user, and
# reassign_token_owner (above) hands panel-minted tokens to per-tenant bot
# accounts whose passwords are ephemeral -- so the admin JWT can neither see nor
# edit nor delete them (silent 404s; T249 debug 2026-07-28). Token metadata
# therefore goes PG-direct, like reveal / 'last used' / owner reassignment.
# Permission model (verified live on 2.3.1): table `database_tokenpermission`
# (type in create/read/update/delete, database_id, table_id, token_id); a row
# with NULL database_id+table_id = whole-workspace grant for that op; NO row for
# an op = op disabled. Baserow checks these rows per request -> changes apply to
# the existing key instantly. T1085: a row with table_id set narrows that op to
# ONE table, so a token can be limited to e.g. Orders only -- read + written
# here as `scopes`, alongside the four booleans.

_TOKEN_OPS = ("create", "read", "update", "delete")


def get_token_permissions(baserow_token_id) -> dict:
    """{create,read,update,delete: bool} for one token. An op counts as enabled
    when ANY permission row exists for it (whole-workspace or narrowed)."""
    conn = _pg()
    try:
        cur = conn.cursor()
        cur.execute("SELECT DISTINCT type FROM database_tokenpermission WHERE token_id=%s",
                    (int(baserow_token_id),))
        present = {r[0] for r in cur.fetchall()}
        cur.close()
        return {op: (op in present) for op in _TOKEN_OPS}
    finally:
        conn.close()


def get_workspace_token_permissions(workspace_id) -> dict:
    """{baserow_token_id: {op: bool}} for every token of a workspace, one query."""
    conn = _pg()
    try:
        cur = conn.cursor()
        cur.execute(
            "SELECT t.id, p.type FROM database_token t "
            "LEFT JOIN database_tokenpermission p ON p.token_id = t.id "
            "WHERE t.workspace_id=%s", (int(workspace_id),))
        rows = cur.fetchall()
        cur.close()
        out = {}
        for tid, ptype in rows:
            perms = out.setdefault(int(tid), {op: False for op in _TOKEN_OPS})
            if ptype in perms:
                perms[ptype] = True
        return out
    finally:
        conn.close()


def _scope_rows(conn, token_ids: list) -> dict:
    """{token_id: {op: None | [table_id, ...]}} for the given tokens, one query.

    None = the op is NOT narrowed to a table list -- either Baserow's NULL/NULL
    whole-workspace row, or a database-level row (database_id set, table_id
    NULL), which reaches more than any table list and is not something the panel
    writes (mint_scoped_token does, for per-user tokens). A list = the op is
    limited to exactly those tables. An op with no row at all is absent, which
    matches get_token_permissions' "no row = disabled"."""
    out = {int(t): {} for t in token_ids}
    if not token_ids:
        return out
    cur = conn.cursor()
    cur.execute("SELECT token_id, type, table_id FROM database_tokenpermission "
                "WHERE token_id = ANY(%s)", ([int(t) for t in token_ids],))
    rows = cur.fetchall()
    cur.close()
    raw = {}
    for tid, op, tbl_id in rows:
        raw.setdefault((int(tid), op), []).append(tbl_id)
    for (tid, op), tbls in raw.items():
        out.setdefault(tid, {})[op] = (
            None if any(t is None for t in tbls) else sorted({int(t) for t in tbls}))
    return out


def get_token_scopes(baserow_token_id) -> dict:
    """{op: None | [table_id, ...]} for ONE token (see _scope_rows). Used by
    Regenerate, which must carry a narrowing over to the fresh key -- rotation
    changes the secret, not the owner's chosen scope."""
    tid = int(baserow_token_id)
    conn = _pg()
    try:
        return _scope_rows(conn, [tid]).get(tid, {})
    finally:
        conn.close()


def get_workspace_token_scopes(workspace_id) -> dict:
    """{baserow_token_id: {op: None | [table_id, ...]}} for a whole workspace --
    the table-scope half of get_workspace_token_permissions, kept as its own
    function so the boolean map keeps its shape."""
    conn = _pg()
    try:
        cur = conn.cursor()
        cur.execute("SELECT id FROM database_token WHERE workspace_id=%s",
                    (int(workspace_id),))
        ids = [int(r[0]) for r in cur.fetchall()]
        cur.close()
        return _scope_rows(conn, ids)
    finally:
        conn.close()


def set_token_permissions(baserow_token_id, perms: dict, scopes: dict | None = None) -> None:
    """Replace a token's permission set with grants for exactly the ops enabled
    in `perms` (single transaction: wipe + re-insert).

    `scopes` (T1085) narrows an enabled op to a list of table ids: {"read":
    [851, 852]} writes one row per table instead of the single whole-workspace
    row. An op absent from `scopes`, or mapped to None/[], keeps the
    workspace-global row (database_id + table_id NULL) -- the pre-T1085
    behaviour, and still what a freshly minted token gets.

    Because this replaces the rows WHOLESALE, a caller that omits `scopes` for a
    currently-narrowed op WIDENS that op back to the whole workspace. Until
    T1085 that widening was silent and unavoidable: narrowing was declared out of
    scope in T249, so every save from the panel flattened a token that had been
    narrowed in Baserow's own UI, while the panel's toggles kept reporting the
    op as merely "enabled".

    Table ids are TRUSTED here -- the caller validates that they belong to the
    token's workspace (router_tokens._tenant_table_ids). Baserow honours a
    table-level permission row on its own, without re-checking the token's
    workspace, so an unvalidated id from another tenant would punch a hole
    straight through the per-tenant boundary."""
    tid = int(baserow_token_id)
    scopes = scopes or {}
    conn = _pg()
    try:
        cur = conn.cursor()
        cur.execute("DELETE FROM database_tokenpermission WHERE token_id=%s", (tid,))
        for op in _TOKEN_OPS:
            if not perms.get(op):
                continue
            tables = scopes.get(op)
            if tables:
                for t in sorted({int(x) for x in tables}):
                    cur.execute(
                        "INSERT INTO database_tokenpermission (type, database_id, table_id, token_id) "
                        "VALUES (%s, NULL, %s, %s)", (op, t, tid))
            else:
                cur.execute(
                    "INSERT INTO database_tokenpermission (type, database_id, table_id, token_id) "
                    "VALUES (%s, NULL, NULL, %s)", (op, tid))
        conn.commit()
        cur.close()
    finally:
        conn.close()


def delete_token(baserow_token_id) -> bool:
    """Hard-delete a token + its permission rows (PG direct, single transaction).
    Works regardless of which user owns the token -- unlike the admin-JWT REST
    delete, which 404s on bot-owned tokens and used to leave the live key behind
    as an orphan. Returns True when a token row was actually removed."""
    tid = int(baserow_token_id)
    conn = _pg()
    try:
        cur = conn.cursor()
        cur.execute("DELETE FROM database_tokenpermission WHERE token_id=%s", (tid,))
        cur.execute("DELETE FROM database_token WHERE id=%s", (tid,))
        gone = cur.rowcount > 0
        conn.commit()
        cur.close()
        return gone
    finally:
        conn.close()
