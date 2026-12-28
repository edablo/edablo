# SPDX-License-Identifier: AGPL-3.0-or-later
"""T1762 -- the join between an ACCOUNT and the customer's own idea of a PERSON.

THE GAP THIS FILLS. A row-scope rule (T1744) can say "the caller" exactly on a
Collaborator / CreatedBy field, because those hold a real account and
filters_user._user_ids resolves one by name OR e-mail. The trouble is that this
is not how customers model people. In northwind a person is a ROW in the tenant's own
table ("Baza uzytkownikow", "Pracownicy") and a task points at it with a LINK --
and nothing anywhere connects that row to the login of the person it describes.
So "a foreman sees their own jobs", on the model the data is actually in, could
not be written: T1744 REFUSES a {{currentUser}} rule on a link, because the only
link operator that accepts a name is a substring match on the related table's
primary column ("Anna Kowal" also matches "Anna Kowalska").

WHAT THIS MODULE IS. One declaration per tenant -- "people live in table X, and
column Y of it holds the address they log in with" -- and the lookup that turns
the caller into the ID of their row. With the id in hand the rule compiles to
`link_row_has <id>`, which is an EQUALITY on a row id: exact, immune to two
people sharing a surname, and unaffected by which column the customer chose as
primary.

WHY THE MAPPING IS DECLARED AND NOT GUESSED. The temptation is to find the
people table by looking for a table with an e-mail column, or by name. Both
guess, and a wrong guess here does not fail -- it silently scopes rows by the
wrong person. The same reasoning as the worktree owner stamp: there is no
external signal for which table means "people", so it has to be RECORDED.

WHY IT IS STILL REFUSAL-FIRST. Three ways this can fail to identify somebody,
and all three DENY rather than approximate, because the caller of this module is
a security boundary:
  * the tenant has no mapping                      -> the rule is refused
  * the link points at some OTHER table            -> the rule is refused
  * the account has no row in the people table     -> the caller sees nothing
The last one is the one worth arguing about, because "no row" is the normal
state of a brand-new account and denying looks harsh. It is still right: the
rule says "rows belonging to the caller", and for somebody with no person-row
the honest answer to that question is none. The alternative -- treating an
unknown person as unrestricted -- is the fail-open this whole family of tickets
exists to remove.
"""
import logging

from . import sql_ident as _sid
from .observability.swallow import swallow, swallowed
from .row_scope_store import RowScopeUnreadable, identity_map
from .scoped_cache import ScopedTTLCache   # T2404

_log = logging.getLogger("edablo.people_map")

# (tenant_id, email, people table) -> (expires_at, (state, row_id|None)), see person_of. A person's row does not move
# often, and this is consulted on every scoped read of every link-ruled table,
# so it is cached on the same reasoning (and roughly the same horizon) as
# router_baserow._user_map_cache. A NEGATIVE answer is cached too, deliberately:
# an account with no person-row would otherwise pay a full table scan on every
# request, and that is exactly the account most likely to be hammering a screen
# that shows it nothing.
#
# WHAT THE TTL COSTS, and it is not the same thing the neighbouring caches cost.
# _user_map_cache going stale shows an old NAME; this going stale keeps an old
# ANSWER ABOUT WHO SOMEBODY IS. Delete a person's row and for up to _TTL they
# still resolve to it, so their rule still admits the rows that row owns; move a
# person's address to a different row and for up to _TTL they see the old
# person's rows. Sixty seconds, bounded, and the alternative is a lookup per
# scoped read -- but it is an access window, not a cosmetic one, so: any change
# to the MAPPING clears it immediately (router_row_scope calls clear_cache), and
# since T2673 so does any write to the people table itself (table_changed).
_TTL = 60.0
_cache = ScopedTTLCache("people rows", _TTL, maxsize=2000)   # T2404
_UNSET = object()


def mapping_for(tenant_id) -> dict:
    """{"tableId": int, "emailField": "field_<id>"} or {}. Thin pass-through so
    callers do not each learn where the declaration is stored."""
    return identity_map(tenant_id)


def is_people_table(tenant_id, table_id) -> bool:
    """Is this the table the tenant declared as its people table?"""
    m = mapping_for(tenant_id)
    try:
        return bool(m) and int(table_id) == int(m["tableId"])
    except (TypeError, ValueError, KeyError):
        return False


def clear_cache(tenant_id=None):
    """Drop cached lookups -- all of them, or one tenant's. Called when the
    mapping changes, because a stale row id is a stale ANSWER about who
    somebody is, not merely a stale label."""
    if tenant_id is None:
        _cache.clear()
        return
    _cache.pop_where(lambda k: k[0] == tenant_id)


def table_changed(table_id):
    """Records of this table were written: whoever was looked up in it is looked up
    again (T2673). Called after a write of ours (baserow_client) and on Baserow's own
    row events (baserow_ws), so a corrected address counts at once."""
    try:
        tid = int(table_id)
    except (TypeError, ValueError):
        return
    _cache.pop_where(lambda k: k[2] == tid)


def login_column(current, table_id, tenant_id=None):
    """"field_<id>" of the column that says which login a person has, when `table_id` is
    the People table and this caller may NOT write that column; else None. T2673: it
    decides whose records an account gets, so it belongs to those who set the rules:
    the owner, and a designer as themselves. Nobody signed in counts as may not."""
    tenant = tenant_id or (current or {}).get("tenant_id")
    if not tenant:
        return None
    try:
        if not is_people_table(tenant, table_id):
            return None
        col = mapping_for(tenant)["emailField"]
    except RowScopeUnreadable:
        from .permissions_common import refuse_unreadable
        refuse_unreadable("people_map.login_column", table=table_id)
    from .table_reach import unrestricted   # local: it reads permissions, which read this
    return None if current and unrestricted(current) else col


def login_column_changes(cur, table_id, row_id, payload, schema, current, tenant_id=None):
    """Titles in `payload` that would set or change the login column for a caller who
    may not. Repeating what the record already holds changes nothing, and a new record
    may leave it empty."""
    col = login_column(current, table_id, tenant_id)
    title = next((t for t in payload if col and "field_%s" % (schema.get(t) or {}).get("id") == col), None)
    if title is None:
        return []
    stored = None
    if row_id is not None:
        cur.execute('SELECT "%s"::text FROM "%s" WHERE id = %%s' % (col, _sid.tbl(table_id)), (int(row_id),))
        row = cur.fetchone()
        stored = row[0] if row else None
    return [] if str(payload[title] or "").strip() == str(stored or "").strip() else [title]


def person_of(cur, tenant_id, current):
    """(state, row_id) of the caller in the people table. T1931: a create form
    needs to know WHY there is no row, a boundary must not care (row_id_for).

      "found"      exactly one row; the only state with an id
      "missing"    the table was read and nobody has this login (a shared
                   workshop account)
      "duplicate"  two or more rows claim it
      "unknown"    not answered: no mapping, no identity, or a failed lookup"""
    m = mapping_for(tenant_id)
    if not m:
        return "unknown", None
    from . import user_tokens as _utok      # local: user_tokens imports nothing of ours
    email = (_utok.identity_of(current) or {}).get("email") or ""
    if not email:
        return "unknown", None

    key = (tenant_id, email, int(m["tableId"]))
    hit = _cache.get(key, _UNSET)
    if hit is not _UNSET:
        return hit

    tid, col = int(m["tableId"]), m["emailField"]
    try:
        cur.execute(
            'SELECT id FROM "%s" WHERE NOT trashed AND lower("%s"::text) = %%s '
            'ORDER BY id LIMIT 2' % (_sid.tbl(tid), col),
            (email.lower(),))
        rows = cur.fetchall()
    except Exception as exc:
        # A lookup that FAILED is not a person who does not exist. Both deny,
        # but only one of them is our bug, so it says so instead of being
        # cached as an absence.
        return swallowed("people_map.lookup_failed", ("unknown", None), tenant=str(tenant_id),
                         table_id=tid, error=type(exc).__name__)

    if len(rows) > 1:
        # Two rows claiming one login. Picking either would scope somebody to
        # half their data, silently and differently depending on row order.
        swallow("people_map.duplicate_person", tenant=str(tenant_id),
                table_id=tid, email_domain=email.split("@")[-1])
        answer = ("duplicate", None)
    else:
        answer = ("found", rows[0][0]) if rows else ("missing", None)

    _cache.put(key, answer)
    return answer


def row_id_for(cur, tenant_id, current):
    """The caller's row id in the tenant's people table, or None.

    None means "cannot identify this person", and every caller must treat it as
    DENY -- it is returned for a missing mapping, an empty identity, a missing
    row and a failed lookup alike, because none of those four is an answer to
    "which row is this person" and a boundary must not distinguish between
    kinds of not-knowing.

    Matched on e-mail, case-insensitively, and never on the display name: two
    people share a name far more easily than a login, and the login is what the
    account IS."""
    return person_of(cur, tenant_id, current)[1]


def link_leaf_identity(cur, tenant_id, current, target_table_id):
    """For a LINK leaf carrying {{currentUser}}: the value it should become, or
    None when this link cannot carry an identity.

    Returns the `[{"id": N}]` shape filters_sql._link_ref_ids already accepts,
    so the compiler needs to learn nothing: with an id in the value,
    `link_row_has` is an equality on a row id -- the exact comparison the name
    could never be."""
    if not is_people_table(tenant_id, target_table_id):
        return None
    rid = row_id_for(cur, tenant_id, current)
    if rid is None:
        return None
    return [{"id": int(rid)}]
