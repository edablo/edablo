# SPDX-License-Identifier: AGPL-3.0-or-later
"""schema_lookup.py -- the Baserow schema reads that used to live in ~55 copies (T1347).

LEAF module: every function takes an OPEN CURSOR and imports nothing from the
app, so any router, helper or leaf can use it without an import cycle (the
same rule baserow_client.py states for itself). No caching here on purpose --
callers that cache (ai_common, validate, notify_assignee) keep their own TTL
around these calls; the SQL is the part that must not drift.

Why one place: the audit of 2026-09-02 grouped queries by SHAPE instead of by
function name and found the primary-field lookup in ten copies plus one WRONG
one (router_stat ordered by "order" instead of "primary" -- a column reorder
would relabel every link chip in a stat tile), the field catalogue JOIN in 16
copies, link metadata in 15, select options in 15. Two of the copies were
bugs the others did not have. A copy cannot be fixed everywhere; a function can.
"""

# The catalogue: every live field of a table with its type, in display order.
# `ct.model` is the Baserow type discriminator (database_field has no type
# column); "order" then id keeps the listing stable when two fields tie.
_CATALOG_TAIL = (
    'FROM database_field f '
    'JOIN django_content_type ct ON ct.id = f.content_type_id '
    'WHERE f.table_id = %s AND f.trashed = false '
    'ORDER BY f."order" ASC, f.id ASC'
)
FIELD_CATALOG_SQL = 'SELECT f.id, f.name, ct.model, f."primary" ' + _CATALOG_TAIL
# T1486: the same read plus the field's description. One route ships descriptions
# to the client and wrote the whole JOIN again for that one extra column; both
# statements are built from the SAME tail here, so the WHERE and the ORDER BY
# cannot drift between them the way the columns once did.
_FIELD_CATALOG_DESC_SQL = (
    'SELECT f.id, f.name, ct.model, f."primary", f.description ' + _CATALOG_TAIL)


# T2693: a Password column holds a hash. It is never a value anybody is given,
# compares, sorts by or counts by -- only whether one is set.
SECRET_MODELS = frozenset({"passwordfield"})


# T2733: a field Baserow keeps as configuration only. The Button field of Baserow 3 has
# no column in database_table_<id> and no junction table either, and almost every caller
# of field_catalog writes SELECT "field_<id>" from it: one such field and the whole table
# read fails with UndefinedColumn. So the catalogue leaves it out unless a caller that
# only needs NAMES asks for everything.
NO_DATA_MODELS = frozenset({"buttonfield"})


HIDDEN_VALUE = "\u2022" * 8


def masked(model, value):
    """What a reader hands out for `value` of a field of `model`."""
    return HIDDEN_VALUE if model in SECRET_MODELS and value not in (None, "") else value


def secret_cols(field_rows):
    """'field_<id>' of the secret columns in a field_catalog."""
    return {f"field_{r[0]}" for r in field_rows if r[2] in SECRET_MODELS}


def field_catalog(cur, table_id, every=False):
    """[(id, name, model), ...] for every live field of `table_id`, display order.
    Fields without data (NO_DATA_MODELS) only with every=True.

    The 3-tuple shape is what every former copy unpacked (`for fid, fname,
    fmodel in rows`), so call sites keep their loops; use
    field_catalog_with_primary when the primary flag is needed too."""
    cur.execute(FIELD_CATALOG_SQL, (int(table_id),))
    return [(r[0], r[1], r[2]) for r in cur.fetchall() if every or r[2] not in NO_DATA_MODELS]


def field_catalog_with_primary(cur, table_id, every=False):
    """[(id, name, model, is_primary), ...] -- same read, with the primary flag."""
    cur.execute(FIELD_CATALOG_SQL, (int(table_id),))
    return [(r[0], r[1], r[2], bool(r[3])) for r in cur.fetchall() if every or r[2] not in NO_DATA_MODELS]


def field_catalog_with_description(cur, table_id):
    """[(id, name, model, is_primary, description), ...] -- the catalogue plus the
    per-field description. Only the schema route needs it; every other caller
    takes one of the narrower shapes above."""
    cur.execute(_FIELD_CATALOG_DESC_SQL, (int(table_id),))
    return list(cur.fetchall())


def field_name_map(cur, table_id):
    """{field TITLE -> 'field_<id>'} for every live field (no type needed)."""
    cur.execute(
        "SELECT id, name FROM database_field WHERE table_id = %s AND trashed = false",
        (int(table_id),),
    )
    return {r[1]: f"field_{r[0]}" for r in cur.fetchall()}


def primary_field(cur, table_id):
    """(id, name) of the table's primary field, or (None, None).

    The ONLY correct predicate is `"primary" = true`: the primary is a flag,
    not a position. `ORDER BY "order" LIMIT 1` (the copy router_stat carried
    until T1347) returns whatever column happens to be first after a reorder."""
    # T2204: the primary must also HAVE a column. Every caller turns the id into
    # SELECT "field_N", and a link / multiple-select / collaborators field has no
    # column at all (it lives in a junction table). Baserow refuses those as
    # primary, but the panel's set-primary-field writes the flag straight into PG,
    # so on trial1 (12.11, GlitchTip EDABLO-BACKEND-6I) one such primary made
    # every table LINKING to it fail with UndefinedColumn. Reported as absent, the
    # callers take their existing no-primary paths (label = row id) instead.
    # pg_attribute + to_regclass rather than information_schema: an index lookup,
    # not a privilege-checked view over every table in the database.
    cur.execute(
        'SELECT f.id, f.name FROM database_field f '
        'WHERE f.table_id = %s AND f."primary" = true AND f.trashed = false '
        'AND EXISTS (SELECT 1 FROM pg_attribute a '
        "WHERE a.attrelid = to_regclass('database_table_' || f.table_id) "
        "AND a.attname = 'field_' || f.id AND NOT a.attisdropped) "
        'ORDER BY f.id LIMIT 1',
        (int(table_id),),
    )
    r = cur.fetchone()
    return (r[0], r[1]) if r else (None, None)


def label_field(cur, table_id, models):
    """(id, is_primary) of the field that can label a row of `table_id`, or
    (None, False). The primary when its model is in `models`, otherwise the
    first such field by "order" then id.

    T2201: the primary is not always a column. Baserow lets a LINK field be the
    primary (trial1: "Lista usług" had "Cena" -> table 1465 as primary), and a
    link field has no column in database_table_<id> -- its data lives in the
    relation table. Reading the primary blindly as a chip label ran
    SELECT "field_<link>" and the 500 took the WHOLE table read down: the source
    table showed 0 rows whenever its link column was visible. One query, so the
    per-link-field cost on wide tables (BOM: 38 link fields) stays what it was."""
    cur.execute(
        'SELECT f.id, COALESCE(f."primary", false) FROM database_field f '
        'JOIN django_content_type ct ON ct.id = f.content_type_id '
        'WHERE f.table_id = %s AND f.trashed = false AND ct.model = ANY(%s) '
        'ORDER BY COALESCE(f."primary", false) DESC, f."order", f.id LIMIT 1',
        (int(table_id), sorted(models)),
    )
    r = cur.fetchone()
    return (r[0], bool(r[1])) if r else (None, False)


def field_has_column(cur, table_id, field_id):
    """True when field_<id> is a physical column of database_table_<table_id>.

    T2204: link, multiple-select and collaborator fields have NO column (they
    live in junction tables), so they cannot be a primary every reader SELECTs.
    set-primary-field writes the flag straight into PG, past Baserow's own rule,
    and asks this first (trial1, 12.11, GlitchTip EDABLO-BACKEND-6I)."""
    cur.execute(
        "SELECT 1 FROM pg_attribute WHERE attrelid = to_regclass(%s) "
        "AND attname = %s AND NOT attisdropped",
        (f"database_table_{int(table_id)}", f"field_{int(field_id)}"),
    )
    return cur.fetchone() is not None


# Link fields: the four columns of database_linkrowfield every reader wants.
# Order is (target_table_id, relation_id, related_field_id, multiple) -- the
# first three match the tuple the older per-file caches stored.
def field_type(cur, field_id, include_trashed=False):
    """(table_id, model) of ONE field, or None. `model` is the Baserow type
    discriminator, the same value field_catalog returns.

    T1486: three copies asked exactly this and differed in one clause -- two
    filtered `trashed = false`, the third (a link TARGET lookup) did not. That
    difference is real and worth keeping, so it is a PARAMETER rather than a
    reason to keep a third query: the odd caller now says out loud that it
    accepts a trashed field, instead of saying it by omitting a line."""
    sql = ('SELECT f.table_id, ct.model FROM database_field f '
           'JOIN django_content_type ct ON ct.id = f.content_type_id '
           'WHERE f.id = %s')
    if not include_trashed:
        sql += ' AND f.trashed = false'
    cur.execute(sql, (int(field_id),))
    r = cur.fetchone()
    return (r[0], r[1]) if r else None


_LINK_META_SQL = (
    "SELECT field_ptr_id, link_row_table_id, link_row_relation_id, "
    "link_row_related_field_id, link_row_multiple_relationships "
    "FROM database_linkrowfield WHERE field_ptr_id = ANY(%s)"
)


def link_meta_many(cur, field_ids):
    """{field_id: (target_table_id, relation_id, related_field_id, multiple)}
    for every link field in `field_ids` that exists; missing ids are absent."""
    ids = [int(f) for f in field_ids]
    if not ids:
        return {}
    cur.execute(_LINK_META_SQL, (ids,))
    return {r[0]: (r[1], r[2], r[3], True if r[4] is None else bool(r[4])) for r in cur.fetchall()}


def link_meta(cur, field_id):
    """(target_table_id, relation_id, related_field_id, multiple) or None."""
    return link_meta_many(cur, [field_id]).get(int(field_id))


_SELECT_OPTIONS_SQL = (
    'SELECT field_id, id, value, color, "order" FROM database_selectoption '
    'WHERE field_id = ANY(%s) ORDER BY field_id, "order" ASC, id ASC'
)


def select_options_many(cur, field_ids):
    """{field_id: [(id, value, color, order), ...]} for the fields given.

    T1486: the shape the canon was MISSING. Five call sites asked for options
    across several fields at once (import presets, stat, link filters, raw data,
    validate) and each wrote its own query, because `select_options` answers for
    one field and calling it in a loop is a query per field. A canon that does
    not offer a shape people need is a canon they route around, so the next
    router would have written a sixth.

    The 4-tuple is deliberately WIDER than select_options' 3-tuple: raw data
    surfaces the stored `order` to the client, so dropping it here would have
    forced that one caller to keep its own query -- which is the whole failure
    being fixed. Callers that do not want it unpack three and ignore the rest.
    Unknown or option-less fields are simply absent from the mapping."""
    ids = [int(x) for x in field_ids if x is not None]
    if not ids:
        return {}
    cur.execute(_SELECT_OPTIONS_SQL, (ids,))
    out = {}
    for fid, oid, value, color, order in cur.fetchall():
        out.setdefault(fid, []).append((oid, value, color or "", order))
    return out


def select_options(cur, field_id):
    """[(id, value, color), ...] of one select field, in option order.

    T1486: deliberately NOT delegating to select_options_many. Making it do so
    was tried and reverted: the single-field read is an existing surface, and
    three test fakes are canned to its exact statement -- rewriting the SQL under
    them would have been a change to a working path bought for tidiness. The two
    statements live twenty lines apart in ONE file, which is not the failure this
    ticket is about (copies spread across eleven files); the order clause is
    asserted for both in test_schema_lookup_canon.py so they cannot drift apart
    unnoticed."""
    cur.execute(
        'SELECT id, value, color FROM database_selectoption '
        'WHERE field_id = %s ORDER BY "order" ASC, id ASC',
        (int(field_id),),
    )
    return [(r[0], r[1], r[2] or "") for r in cur.fetchall()]


def option_labels(cur, option_ids):
    """{option_id: value} for the ids given (any field); unknown ids are absent."""
    ids = [int(x) for x in option_ids if x is not None]
    if not ids:
        return {}
    cur.execute("SELECT id, value FROM database_selectoption WHERE id = ANY(%s)", (ids,))
    return {r[0]: r[1] for r in cur.fetchall()}
