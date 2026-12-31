# SPDX-License-Identifier: AGPL-3.0-or-later
"""T2176: the value a create-mode public form input starts from.

Split out of router_public_form (file-size cap). `_lock_value` moved with it:
the lock value and the default share one resolution of today/now, so they live
in one place and router_public_form imports both.
"""
from datetime import datetime, timedelta
from decimal import Decimal, InvalidOperation

from .observability.swallow import swallowed


def _lock_value(cfg: dict):
    """Server-computed value of a locked widget for CREATE mode: (apply, value).
    currentUser / parentRecord -> (False, None) on the public channel."""
    if cfg.get("defaultMode") == "dynamic":
        src = cfg.get("dynamicSource")
        if src == "today":
            return True, datetime.now().strftime("%Y-%m-%d")
        if src == "tomorrow":   # T2747
            return True, (datetime.now() + timedelta(days=1)).strftime("%Y-%m-%d")
        if src == "now":
            return True, datetime.now().strftime("%Y-%m-%dT%H:%M")
        return False, None
    return True, cfg.get("defaultValue")


def _show_locked(cfg: dict, value) -> bool:
    """T2479: does a create-mode page list this locked field to the visitor?
    A locked field with a value (Source, Status, Received on) is the office's
    bookkeeping: it is still written on submit, but shown only when the designer
    asks (`showLocked`). One without a value is listed as before."""
    return bool(cfg.get("showLocked")) or value in (None, "", [])



# ── T2176: create-mode defaults ──────────────────────────────────
# A create link used to hand every editable input over EMPTY, and the visitor's
# submit then sent those empties back as explicit nulls -- so neither the form's
# own default nor the field's default (Baserow native or panel field_meta) ever
# reached the row. The fix seeds the input with the default the OWNER set, the
# same precedence the panel form uses (utils/formDefaults.js): the form widget's
# own default first, the field's default under it. Nothing new becomes visible:
# a default is configuration the owner chose for exactly this input, and no row
# is read. currentUser / parentRecord resolve to nothing here, as for locks.

def _native_default(f: dict):
    """Baserow's own default of a field, in the shape the public input reads."""
    t = f.get("type")
    if t == "text":
        return f.get("text_default") or None
    if t == "number":
        # Baserow returns the default at full precision ("7.000...00"); the
        # input should read it at the field's own decimal places.
        nd = f.get("number_default")
        if nd is None or nd == "":
            return None
        try:
            dp = int(f.get("number_decimal_places") or 0)
            return str(Decimal(str(nd)).quantize(Decimal(1).scaleb(-dp)))
        except (InvalidOperation, TypeError, ValueError):
            return nd
    if t == "boolean":
        return True if f.get("boolean_default") else None
    opts = {o.get("id"): o.get("value") for o in (f.get("select_options") or [])}
    if t == "single_select":
        d = f.get("single_select_default")
        d = d.get("id") if isinstance(d, dict) else d
        return opts.get(d)
    if t == "multiple_select":
        ids = [x.get("id") if isinstance(x, dict) else x
               for x in (f.get("multiple_select_default") or [])]
        vals = [opts[i] for i in ids if i in opts]
        return vals or None
    return None


def _field_default(f: dict, fm: dict):
    """Field-level default: panel field_meta (T52) first, then Baserow native."""
    entry = fm.get(f"field_{f.get('id')}")
    dv = entry.get("defaultValue") if isinstance(entry, dict) else None
    if isinstance(dv, dict) and f.get("type") != "file":
        from .router_baserow_write import _br_default_for_create
        try:
            val = _br_default_for_create(dv.get("kind"), dv.get("value"))
        except (TypeError, ValueError):
            val = None
        if val is not None and val != []:
            return val
    return _native_default(f)


def _create_default(f: dict, cfg, fm: dict):
    """The value a create-mode input starts from, or None."""
    cfg = cfg or {}
    mode = cfg.get("defaultMode")
    if mode == "none":                 # the designer's explicit "leave empty"
        return None
    if mode == "dynamic":
        ok, val = _lock_value(cfg)
        if ok:
            return val
    else:
        dv = cfg.get("defaultValue")
        if dv is not None and dv != "" and dv != []:
            return dv
    return _field_default(f, fm)


def _field_meta_for(tid: int, tenant_id: str) -> dict:
    from .permissions import _field_meta_fields
    try:
        return _field_meta_fields(tid, tenant_id) or {}
    except Exception:   # the inputs then start empty, as before T2176
        return swallowed("router_public_form._field_meta_for", {}, table_id=tid)
