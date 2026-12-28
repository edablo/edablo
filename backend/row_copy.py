# SPDX-License-Identifier: AGPL-3.0-or-later
"""T2512 (R3-05-01) -- what a copy of a record may carry for THIS caller.

the maintainer's decision, 2026-12-22: in a copy, the fields the person may not see or may
not edit stay EMPTY -- table-wide (roleAccess, editRoles), columns the widget
hides, and files (not even copied). The same for one record and for many. Owner
and a designer as themselves copy everything.

An ordinary create refuses those fields (_reject_hidden_write); a copy used to
carry them over, so a role could make a record with an approved status or a price
it may not write.
"""
from fastapi import HTTPException

from .permissions import (blocked_cols_for_request, edit_blocked_cols_for_request,
                          hidden_cols_for_request)
from .permissions_common import refuse_unreadable
from .table_reach import unrestricted


def _no_value(v):
    """Nothing to lose. False counts: a boolean copies as Baserow's own default."""
    return v is None or v is False or v == "" or v == []


def refusal_text(errors):
    """T2516: validate_write's {title: {code, params}} as one sentence for a copy of
    many records (the single copy hands the codes to the panel to translate).
    Every title here is a field the caller sees: strip() took the others out of the
    payload, and only what is in the payload is judged."""
    title, err = next(iter(errors.items()))
    code = (err or {}).get("code")
    if title == "_table":
        return "Cannot copy: records of this table cannot be added by copying."
    name = '"%s"' % str(title)[:50]
    why = {"required": "%s is required and is empty in the record being copied.",
           "not_unique": "%s must be unique, so a copy cannot repeat its value.",
           "transition_not_allowed": "your role may not create a record with this value of %s."}.get(
               code, "the value of %s is not accepted.")
    more = len(errors) - 1
    return "Cannot copy: " + why % name + (" (%d more fields refused.)" % more if more else "")


class CopyRules:
    """left_out: field ids (field_<id>) the copy leaves empty; unseen: those of
    them whose NAME the caller may not learn; required: ids that may not be empty."""

    def __init__(self, left_out=frozenset(), unseen=frozenset(), required=frozenset()):
        self.left_out, self.unseen, self.required = set(left_out), set(unseen), set(required)

    def strip(self, row, fields):
        """The source row without the fields left out. `fields` = the live field
        list ([{id, name}]). 422 when that would empty a required field that has a
        value in the source -- in words, before anything is written or copied."""
        if not self.left_out:
            return row
        col_of = {f.get("name"): "field_%s" % f.get("id") for f in (fields or [])}
        out = {}
        for name, value in row.items():
            col = col_of.get(name)
            if col not in self.left_out:
                out[name] = value
            elif col in self.required and not _no_value(value):
                raise HTTPException(status_code=422, detail=(
                    "Cannot copy: a required field is not available for your role."
                    if col in self.unseen else
                    'Cannot copy: "%s" is required and your role may not fill it in.' % str(name)[:50]))
        return out


def copy_rules(current, table_id, page_id=None, widget_id=None):
    """The rules for one request. Rules that will not read REFUSE (503, T1422)."""
    try:
        if unrestricted(current):
            return CopyRules()
        unseen = set(hidden_cols_for_request(current, page_id, widget_id)) | set(blocked_cols_for_request(current, table_id))
        left_out = unseen | set(edit_blocked_cols_for_request(current, table_id))
        if not left_out:
            return CopyRules()
        from .permissions import _field_meta_fields
        meta = _field_meta_fields(table_id, (current or {}).get("tenant_id")) or {}
        required = {c for c in left_out if isinstance(meta.get(c), dict) and meta[c].get("required") is True}
        return CopyRules(left_out, unseen, required)
    except HTTPException:
        raise
    except Exception:
        refuse_unreadable("row_copy.copy_rules", tid=table_id, page=page_id, widget=widget_id)


def copy_check(current, tid, row_id, page, widget):
    """T2577: what the duplicate route WOULD meet, writing nothing and copying no file:
    (names of the fields with a value that stay empty and that this caller sees,
    validate_write's errors). The route decides again when the copy is made."""
    from . import router_baserow_write as W
    from .link_targets import LinkCheck
    rules = copy_rules(current, tid, page, widget)
    fields = W._br_read("/api/database/fields/table/%s/" % tid) or []
    row = W._br_read("/api/database/rows/table/%s/%s/?user_field_names=true" % (tid, row_id))
    schema = {f["name"]: f["type"] for f in fields}
    kept = rules.strip(row, fields)
    payload = W._dup_payload({k: v for k, v in kept.items() if schema.get(k) != "file"}, schema)
    payload.update({k: v for k, v in kept.items() if schema.get(k) == "file" and v})
    linked = {k for k in payload if schema.get(k) == "link_row" and payload[k]}
    payload = LinkCheck(current, tid).keep_visible(payload)   # T2673
    empty = [f["name"] for f in fields if f["type"] not in W._READONLY_DUP_TYPES
             and "field_%s" % f["id"] in rules.left_out and "field_%s" % f["id"] not in rules.unseen
             and not _no_value(row.get(f["name"]))] + sorted(k for k in linked if not payload[k])
    errors = W.validate_write(tid, payload, current["tenant_id"], roles=W._perm_gate_roles(current), current=current)
    return empty, errors or {}
