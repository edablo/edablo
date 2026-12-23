# SPDX-License-Identifier: AGPL-3.0-or-later
"""T2561: the tables a widget SHOWS -- its sources, not every table it names.

table_reach._ids_in answers a wider question ("what may this page read": link
columns, pickers, buttons). Here a table counts only when the widget is empty
without it, because two sentences hang on the answer: "you do not have access to
this table" in place of the widget, and "these roles will not see it" for the
designer. A link column into a closed table is neither -- it stays and reads
"No access" (T2139)."""


def _int(v):
    try:
        return int(v)
    except (TypeError, ValueError):
        return None                      # deny-ok: no table named -- nothing to mark, the data gate still refuses


def widget_tables(w):
    """Set of table ids (int) the widget shows; empty when it has no table."""
    if not isinstance(w, dict):
        return set()
    cfg = w.get("config") if isinstance(w.get("config"), dict) else {}
    many = cfg.get("multiAgg")
    if isinstance(many, dict) and isinstance(many.get("sources"), dict):   # a tile over several tables
        found = [s.get("tableId") for s in many["sources"].values() if isinstance(s, dict)]
    elif isinstance(cfg.get("rules"), list) and w.get("type") == "alerts":
        found = [r.get("tableId") for r in cfg["rules"] if isinstance(r, dict)]
    elif isinstance(cfg.get("tableIds"), list) and w.get("type") == "activity":
        found = cfg["tableIds"]
    else:
        env = cfg.get("envelope") if isinstance(cfg.get("envelope"), dict) else {}
        found = [next((v for v in (
            (w.get("shared") or {}).get("tableId") if isinstance(w.get("shared"), dict) else None,
            (env.get("shared") or {}).get("tableId") if isinstance(env.get("shared"), dict) else None,
            cfg.get("tableId"), cfg.get("sourceTableId")) if v), None)]
    return {t for t in map(_int, found) if t}


def all_closed(w, closed):
    """True when the widget shows tables and every one of them is in `closed`."""
    mine = widget_tables(w)
    return bool(mine) and mine <= set(closed)
