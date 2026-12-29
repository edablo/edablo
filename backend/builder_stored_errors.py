# SPDX-License-Identifier: AGPL-3.0-or-later
# backend/builder_stored_errors.py -- T2225: what a proposal is NOT refused for.
#
# builder_schema.validate_strict holds an AI config to the strict contract.
# The designer's own save is lenient (pageconfig_schema / recordlayout_schema),
# so a stored card can already carry a widget the strict contract refuses -- a
# progress chart whose axis is a text column (northwind 857, w_pl_b_notech). A
# proposal that leaves such a widget untouched must not be refused for it:
# that refused every change to the whole card. T2164 (tolerate_stale_fields)
# does the same for DELETED fields; this module does it for field-KIND errors.

import re

from . import builder_schema

__all__ = ["drop_preexisting_kind_errors"]

_LIST_INDEX = re.compile(r"\[\d+\]")
# "<path>: <role> needs a <kinds> field, <title> is <kind>" -- builder_schema._field_errors' wording
_KIND_ERR = re.compile(r"^\S+: .+ needs a [a-zA-Z/]+ field, .+ is \S+")
_KIND_ERR_MAX = 2000   # far above a path and two names; a longer text is no such message (T2695)


def _is_kind_error(text):
    return len(text) <= _KIND_ERR_MAX and bool(_KIND_ERR.match(text))


def drop_preexisting_kind_errors(kind, errors, catalog, stored):
    """Drop the field-kind errors the STORED config already has at the same
    place. Matched on the error with list indices removed: widgets sit under
    their id (x-values), so a section inserted above shifts sections[i] but not
    the widget's own path. A NEW widget carrying the same mistake has a new id
    and is still refused; unknown / hidden fields are not touched (T2164)."""
    if not errors or not isinstance(stored, dict) or not catalog:
        return errors
    try:
        before = builder_schema.validate_strict(kind, stored, catalog).get("errors") or []
    except (KeyError, TypeError, ValueError):
        return errors   # a stored config the walker cannot read excuses nothing
    known = {_LIST_INDEX.sub("[]", e) for e in before if _is_kind_error(e)}
    if not known:
        return errors
    return [e for e in errors
            if not (_is_kind_error(e) and _LIST_INDEX.sub("[]", e) in known)]
