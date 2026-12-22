# SPDX-License-Identifier: AGPL-3.0-or-later
# backend/operator_schema.py -- T1755 S2/S4: what the Operator may answer, and
# the validation that makes the answer applicable.
#
# The Operator turns one sentence from an END USER ("pokaz moje opoznione
# zadania") into a view: a filter, a sort, a grouping, a column set. That is
# four vocabularies, and only the first one existed before this ticket --
# router_ai_nlfilter taught the model operators and date tokens, and nothing
# taught it how to say "sort by deadline".
#
# WHY THE SCHEMA AND THE VALIDATION LIVE TOGETHER. A sort naming a field the
# user cannot see, or a column id that does not exist, does not fail loudly: the
# client applies what it understands and drops the rest, so the user gets a view
# that is quietly not what they asked for and no error anywhere says why. The
# same shape as an over-wide filter, and the reason nl-filter validates every
# condition instead of trusting the model. So every part of the answer is
# checked against THIS caller's visible fields, and whatever does not survive is
# reported in `dropped` -- the caller shows it, rather than the user wondering.
#
# THE SHAPES ARE NOT INVENTED HERE. `sort`/`group` are [{fieldId, desc}] and
# columns are [{fieldId}] because that is what the table widget already stores
# and what useTableViewExport.js already sends for export and PDF. A fifth
# spelling of "sort descending by field 12" would have to be translated
# somewhere, and the translation is where they drift.
# backend/scripts/test_operator_vocab_mirror.py holds that to the frontend.

from .router_ai_nlfilter import _OPS, _kind_for

__all__ = ["OPERATOR_SCHEMA", "normalise_view", "SORT_KEYS", "COLUMN_KEYS"]

SORT_KEYS = ("fieldId", "desc")
COLUMN_KEYS = ("fieldId",)

# Handed to anthropic_client.call_structured, so the API constrains generation
# to this shape and ai_output.validate checks it again on our side.
OPERATOR_SCHEMA = {
    "type": "object",
    "additionalProperties": False,
    "required": ["explanation"],
    "properties": {
        "where": {
            "type": "object",
            "additionalProperties": False,
            "properties": {
                "logicalOperator": {"type": "string", "enum": ["and", "or"]},
                "conditions": {
                    "type": "array",
                    "items": {
                        "type": "object",
                        "additionalProperties": False,
                        "required": ["field", "operator"],
                        "properties": {
                            "field": {"type": "string"},
                            "operator": {"type": "string"},
                            # T1755 Verify: this was `{}` -- an EMPTY schema -- and
                            # the API REFUSES it outright: "Empty schema ({}) that
                            # accepts any JSON value is not supported. Please specify
                            # a concrete type." So every `mode=view` call died 400
                            # upstream and reached the panel as "AI could not process
                            # that request (400)", i.e. the ONE mode this feature
                            # exists for never worked on a live build. `mode=explain`
                            # kept working and hid it, because its schema has no
                            # free-form value.
                            # The list is the types a filter value really carries:
                            # text and select values, numbers, checkboxes, empty-ness,
                            # and the ID LISTS that link_row and multi-select use
                            # (INSTRUKCJA: link_row [1,2,3]). `items` applies only to
                            # the array branch. A union, not anyOf, deliberately --
                            # ai_output.validate understands a type LIST and does not
                            # understand anyOf, so this way BOTH belts hold: the API
                            # constrains generation and we still check the result.
                            "value": {"type": ["string", "number", "boolean", "null", "array"],
                                      "items": {"type": "string"}},
                        },
                    },
                },
            },
        },
        "sort": {
            "type": "array",
            "items": {
                "type": "object",
                "additionalProperties": False,
                "required": ["fieldId"],
                "properties": {"fieldId": {"type": "string"},
                               "desc": {"type": "boolean"}},
            },
        },
        "group": {
            "type": "array",
            "items": {
                "type": "object",
                "additionalProperties": False,
                "required": ["fieldId"],
                "properties": {"fieldId": {"type": "string"},
                               "desc": {"type": "boolean"}},
            },
        },
        "columns": {
            "type": "array",
            "items": {
                "type": "object",
                "additionalProperties": False,
                "required": ["fieldId"],
                "properties": {"fieldId": {"type": "string"}},
            },
        },
        # Required: a view the user cannot read back in words is a view they
        # cannot check. This is also what S5's "explain this view" returns.
        "explanation": {"type": "string"},
    },
}


def _known(entries, by_id, what, dropped, seen):
    """Keep the entries naming a field this caller can actually see.

    `by_id` is ALREADY role-stripped (ai_common.visible_fields), so an id that
    is missing here is either invented or hidden from this user -- and the two
    must behave the same way. A sort on a field the user may not see would
    otherwise order their rows by a value the product spent T1100 hiding."""
    out = []
    for e in entries or []:
        if not isinstance(e, dict):
            continue
        fid = str(e.get("fieldId") or "").strip()
        field = by_id.get(fid)
        if not field:
            dropped.append("%s: unknown or hidden field %s" % (what, fid or "(empty)"))
            continue
        if fid in seen:
            dropped.append("%s: %s named twice" % (what, field["title"]))
            continue
        seen.add(fid)
        out.append({"fieldId": fid, "desc": bool(e.get("desc"))})
    return out


def normalise_view(raw, by_id, transform_conditions):
    """Model answer -> a view this caller can actually be shown.

    `transform_conditions(raw_conditions)` is router_ai_nlfilter's existing
    validator, passed in rather than imported at module scope: the filter half
    of the Operator IS nl-filter, and re-deriving it here would be the fifth
    copy of a rule this codebase has already been bitten by twice today.

    Returns {conditions, logicalOperator, mode, sort, group, columns,
    explanation, dropped}. `dropped` is never silent -- the caller renders it."""
    if not isinstance(raw, dict):
        return {"conditions": [], "logicalOperator": "and", "mode": "replace",
                "sort": [], "group": [], "columns": [], "explanation": "",
                "dropped": ["the model returned no usable view"]}
    dropped = []
    where = raw.get("where") if isinstance(raw.get("where"), dict) else {}
    raw_conds = where.get("conditions")
    conditions, cond_dropped = transform_conditions(
        raw_conds if isinstance(raw_conds, list) else [])
    dropped.extend(cond_dropped)

    sort = _known(raw.get("sort"), by_id, "sort", dropped, set())
    group = _known(raw.get("group"), by_id, "grouping", dropped, set())

    cols, seen = [], set()
    for c in (raw.get("columns") or []):
        if not isinstance(c, dict):
            continue
        fid = str(c.get("fieldId") or "").strip()
        if not by_id.get(fid):
            dropped.append("columns: unknown or hidden field %s" % (fid or "(empty)"))
            continue
        if fid in seen:
            continue
        seen.add(fid)
        cols.append({"fieldId": fid})

    return {
        "conditions": conditions,
        "logicalOperator": "or" if str(where.get("logicalOperator", "and")).lower() == "or" else "and",
        "mode": "append" if str(where.get("mode", "replace")).lower() == "append" else "replace",
        "sort": sort,
        "group": group,
        "columns": cols,
        "explanation": str(raw.get("explanation") or "").strip(),
        "dropped": dropped,
    }


def vocabulary_block(fields):
    """The part of the system prompt that teaches sort / grouping / columns.

    Separate from nl-filter's field catalogue on purpose: that one answers "what
    can I filter on", this one answers "what else may I change about the view",
    and they are versioned independently (see *_PROMPT_VERSION)."""
    ids = ", ".join(f["id"] for f in fields[:60])
    return (
        "\nBEYOND FILTERING you may also set, all optional:\n"
        '- "sort": [{"fieldId":"field_XXXX","desc":true|false}] -- order of rows, first entry wins ties last.\n'
        '- "group": [{"fieldId":"field_XXXX","desc":true|false}] -- group rows under headings.\n'
        '- "columns": [{"fieldId":"field_XXXX"}] -- which columns to show, in this order.\n'
        "Use ONLY these field ids: " + ids + ".\n"
        "Omit a key entirely when the request does not ask for it -- an empty sort is not the same "
        "as no sort, and replacing the user's columns because they asked about a filter is not helpful.\n"
        '- "explanation": one short sentence, in the USER\'S LANGUAGE, saying what this view shows. '
        "Always required.\n"
    )


def known_operator_for(field):
    """The operators offered for a field, from nl-filter's single table."""
    return _OPS.get(_kind_for(field), _OPS["text"])
