# SPDX-License-Identifier: AGPL-3.0-or-later
# backend/row_sort.py -- T1841: server-side ORDER BY for GET /tables/{id}/data.
#
# The data endpoint always ordered by the row's manual "order" column, which is
# what a grid wants and what an API caller cannot work around: with LIMIT/OFFSET
# windows, "the newest 3 orders" cannot be assembled client-side without reading
# the whole table. `sort` = comma list of field ids, "-" prefix = descending,
# e.g. "-field_7012,id". Empty -> the table's own order.
#
# Only PHYSICAL scalar columns sort: link rows, multi-selects, collaborators and
# files live in junction tables or jsonb arrays where an ORDER BY would be either
# impossible or meaningless. A field the caller's role may not see is refused
# (403), not silently ignored -- sorting by a hidden column would leak its order.
# A single select sorts by option id (its stored value), not by label.
import re

from fastapi import HTTPException

from .schema_lookup import SECRET_MODELS

_UNSORTABLE = {"linkrowfield", "multipleselectfield", "multiplecollaboratorsfield", "filefield"}
_TOKEN = re.compile(r"(-?)(id|field_\d+)\Z")
DEFAULT = ' ORDER BY t."order" ASC, t.id ASC'   # T2584: Baserow's own order; records added at one moment share `order`


def order_by_sql(sort: str, field_rows, blocked) -> str:
    """field_rows = [(fid, fname, fmodel), ...] of the table; blocked = set of
    'field_<id>' the role may not see. Returns ' ORDER BY ...' (never empty)."""
    s = (sort or "").strip()
    if not s:
        return DEFAULT
    models = {f"field_{fid}": fmodel for fid, _n, fmodel in field_rows}
    parts = []
    for tok in [x.strip() for x in s.split(",") if x.strip()][:3]:
        m = _TOKEN.match(tok)
        if not m:
            raise HTTPException(400, f"Invalid sort token: {tok!r}")
        desc, col = m.group(1) == "-", m.group(2)
        if col != "id":
            if col not in models:
                raise HTTPException(400, f"Unknown sort field: {col}")
            if col in (blocked or set()):
                raise HTTPException(403, "No access to this field")
            if models[col] in SECRET_MODELS:   # T2693: skipped, a saved sort keeps working
                continue
            if models[col] in _UNSORTABLE:
                raise HTTPException(400, f"Field {col} cannot be sorted")
        d = "DESC" if desc else "ASC"
        parts.append(f't."{col}" {d} NULLS LAST' if col != "id" else f"t.id {d}")
    if not any(p.startswith("t.id") for p in parts):
        parts.append("t.id ASC")   # stable windows: ties never reshuffle between pages
    return " ORDER BY " + ", ".join(parts)
