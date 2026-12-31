# SPDX-License-Identifier: AGPL-3.0-or-later
"""T2692: the option names of a row rule must still exist.

A rule keeps select options by NAME. "Is one of" a name that is gone matches no
row, which is the safe direction. "Is none of" it would match every row, so the
rule is no longer the one the owner wrote: row_scope refuses it (as for a missing
field, rule 4b) and the save refuses to store it.
"""
from .filter_field_gate import field_col
from .filter_ops import canonical_op
from .option_names import split_names

_LIST_OPS = frozenset({"nanyof", "multiselect_has_none_of", "multiselect_is_not_exactly"})
_SELECT_MODELS = ("singleselectfield", "multipleselectfield")


def _option_source(cur, fid, model):
    """The field whose options a condition on `fid` names, or None."""
    if model in _SELECT_MODELS:
        return fid
    if model != "lookupfield":
        return None
    cur.execute("SELECT target_field_id FROM database_lookupfield WHERE formulafield_ptr_id=%s", (fid,))
    row = cur.fetchone()
    return row[0] if row and row[0] else None


def shown_options(table_id, tenant_id):
    """{field id: [option names]} of the text fields the panel shows as a select."""
    from .permissions import _field_meta_fields
    out = {}
    for key, entry in (_field_meta_fields(table_id, tenant_id) or {}).items():
        style = (entry or {}).get("selectStyle")
        if isinstance(style, dict) and style.get("options"):
            out[int(str(key).split("_", 1)[1])] = {str(o.get("value") or "") for o in style["options"] if isinstance(o, dict)}
    return out


def gone_options(cur, leaf_list, field_rows, shown=None):
    """["field_N=name", ...] -- names a negated select condition of the rule uses
    that no option carries any more. `shown` = shown_options of the table."""
    names = {name: fid for fid, name, _m in field_rows}
    models = {fid: model for fid, _n, model in field_rows}
    out = []
    for leaf in leaf_list:
        op = canonical_op(leaf.get("operator") or leaf.get("type") or "")
        if op not in _LIST_OPS and op != "neq":
            continue
        col = field_col(leaf.get("field"), names)
        fid = int(col.split("_", 1)[1]) if col else None
        value = leaf.get("value")
        if fid is None or value in (None, ""):
            continue
        source = _option_source(cur, fid, models.get(fid))
        if source is not None:
            cur.execute("SELECT value FROM database_selectoption WHERE field_id=%s", (source,))
            live = {r[0] for r in cur.fetchall()}
        elif models.get(fid) == "formulafield" and fid in (shown or {}):
            live = shown[fid]
        else:
            continue
        if not live and models.get(fid) == "lookupfield":
            continue        # a lookup of something that is not a select
        # The same split as the compiler: a list operator reads "a, b", "not equal" one name.
        wanted = split_names(value, live) if op in _LIST_OPS else [str(value)]
        out += ["%s=%s" % (col, v) for v in wanted if v not in live]
    return out
