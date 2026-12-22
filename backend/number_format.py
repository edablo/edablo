# SPDX-License-Identifier: AGPL-3.0-or-later
"""
Number display format of a Baserow field — the single reader shared by every
aggregating widget (T1183).

An aggregate is still a value OF the source field: a summed price is a price.
So the widget that prints it must print it the way the grid prints the cell —
same thousands separator, same decimals, same "EUR" — and the designer must not
have to retype that format per widget (the maintainer 2026-08-27: "cena komórka jest już
sformatowana … nie dawać go tutaj do ustawiania").

Two SQL homes, because Baserow splits numeric fields across two tables:
  database_numberfield   — Number / Decimal / Currency / Percent
  database_formulafield  — formula / rollup / count / lookup, numeric result
Reading only the first is the T1031 S16 bug: a summed "Czas pracy" (a rollup)
silently lost its "h". The formula branch is gated on the RESULT type, since a
text or date formula has no number format to inherit.

Two rules live in format_for_agg(), and both were learned by shipping them
wrong once:
  - COUNT aggregates inherit NOTHING (T1031 S17). Counting rows yields a
    cardinality, not a quantity in the field's unit — "12 EUR" for twelve
    records is a lie the widget states with a straight face.
  - avg/median widen to >= 2 decimals, so averaging a 0-decimal field does not
    round the answer away.

Callers (T1188 closed the list): router_chart (chart axes + tooltip),
router_pivot (metric cells), router_export (CSV / XLSX, and through
_build_export the PDF as well), router_stat (StatTile). The last two keep their
own key vocabulary -- export returns a tuple with stripped affixes and drops
plain columns so XLSX keeps real numbers, stat speaks decimalPlaces and
lowercased separator tokens -- but both do so as a thin PRESENTATION layer over
this read, not as a second query.

Still reading database_numberfield directly, and deliberately NOT merged here:
backend/router_baserow_schema.py (two sites, ~l.221 and ~l.506). That is the
SCHEMA echo the grid renders from -- a different contract in a different
vocabulary (`dtxs` as a STRING, plus number_negative, interleaved with duration,
rating and progress-bar metadata in one per-field loop). Folding it in is its
own ticket, not a side effect of this one.
"""

# Aggregates that count ROWS: the result is a cardinality, never a quantity in
# the value field's unit (T1031 S17). 'distinct' and 'count_distinct' are the
# two spellings the chart and the pivot use for the same thing.
COUNT_AGGS = frozenset({"count", "distinct", "count_distinct"})

# Averaging a 0-decimal field must not round the average away (T1031 S8).
_WIDEN_AGGS = frozenset({"avg", "median"})

# Numeric formula result types. Anything else (text, date, boolean) has no
# number format and falls through to None rather than to a made-up default.
_NUMERIC_FORMULA_TYPES = ("number", "decimal", "int")


def _row_format(dec, sep, pfx, sfx):
    return {
        "decimals": int(dec or 0),
        "separator": sep or "",
        "prefix": pfx or "",
        "suffix": sfx or "",
    }


def fetch_number_formats(cur, field_ids):
    """{field_id: {decimals, separator, prefix, suffix}} for the ids that HAVE
    a number format. Ids with none are simply absent — an empty dict is a valid
    answer and means "nothing to inherit", never "use defaults".

    `cur` is an open cursor on the Baserow database; the caller owns the
    transaction (both queries are plain reads).
    """
    ids = sorted({int(f) for f in (field_ids or []) if f})
    if not ids:
        return {}

    out = {}
    cur.execute(
        "SELECT field_ptr_id, number_decimal_places, number_separator, number_prefix, number_suffix "
        "FROM database_numberfield WHERE field_ptr_id = ANY(%s)",
        (ids,),
    )
    for fid, dec, sep, pfx, sfx in cur.fetchall():
        out[int(fid)] = _row_format(dec, sep, pfx, sfx)

    missing = [f for f in ids if f not in out]
    if missing:
        cur.execute(
            "SELECT field_ptr_id, number_decimal_places, number_separator, number_prefix, number_suffix "
            "FROM database_formulafield WHERE field_ptr_id = ANY(%s) "
            "AND lower(coalesce(array_formula_type, formula_type, '')) = ANY(%s)",
            (missing, list(_NUMERIC_FORMULA_TYPES)),
        )
        for fid, dec, sep, pfx, sfx in cur.fetchall():
            out[int(fid)] = _row_format(dec, sep, pfx, sfx)

    return out


def format_for_agg(fmt, agg):
    """The format an aggregate of `agg` over a field formatted `fmt` prints in,
    or None when there is nothing to inherit. Returns a COPY — callers layer
    their own per-metric overrides on top without writing back into the map.
    """
    if not fmt or str(agg or "").lower() in COUNT_AGGS:
        return None
    out = dict(fmt)
    if str(agg or "").lower() in _WIDEN_AGGS:
        out["decimals"] = max(int(out.get("decimals") or 0), 2)
    return out
