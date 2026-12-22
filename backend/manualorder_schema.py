# SPDX-License-Identifier: AGPL-3.0-or-later
# backend/manualorder_schema.py
# Pure, dependency-free schema for T195 manual-row-order definitions.
# A "manual order" is a per-table managed object (mirrors record_layouts):
#   {"_v": 1, "tableId": 866,
#    "orders": [{"orderId": "mo_xxxx", "name": "Default", "default": true,
#                "fieldId": "field_1234"}]}
# The per-row ORDER VALUES live in the referenced Baserow number field
# (field_XXXX, decimal) on the table's rows -- NOT here. This envelope is only
# the registry of named orders + which field each binds to. field-ID keying is
# STRING (never Number()). Reused by router_manualorder.py: normalize on GET,
# validate on PUT. No FastAPI / no relative imports.

import re
import secrets

SCHEMA_VERSION = 1
_FIELD_RE = re.compile(r"^field_[0-9]+$")


def _norm_order(item):
    """One order entry -> normalized (ADDITIVE). Generates orderId if missing."""
    if not isinstance(item, dict):
        item = {}
    item = dict(item)
    oid = item.get("orderId")
    if not isinstance(oid, str) or not oid:
        item["orderId"] = "mo_" + secrets.token_hex(4)
    nm = item.get("name")
    item["name"] = nm if isinstance(nm, str) and nm.strip() else "Manual order"
    item["default"] = bool(item.get("default"))
    fid = item.get("fieldId")
    item["fieldId"] = fid if isinstance(fid, str) and _FIELD_RE.match(fid) else None
    # T195 v2: kind of carrier. "field" = decimal position field on THIS table
    # (plain table widgets, one shared order). "list" = long-text field on THIS
    # table holding comma-separated CHILD row ids for one of its link fields
    # (linked-records widgets, per-parent order). Legacy entries -> "field".
    item["kind"] = "list" if item.get("kind") == "list" else "field"
    lfid = item.get("linkFieldId")
    item["linkFieldId"] = lfid if isinstance(lfid, str) and _FIELD_RE.match(lfid) else None
    if item["kind"] != "list":
        item["linkFieldId"] = None
    return item


def normalize_manual_orders(cfg, table_id=None):
    """Legacy/partial config -> v1 envelope (additive, idempotent via _v).
    Ensures exactly one default entry. Returns a new dict."""
    if not isinstance(cfg, dict):
        cfg = {}
    cfg = dict(cfg)
    cfg["_v"] = SCHEMA_VERSION
    if table_id is not None:
        try:
            cfg["tableId"] = int(table_id)
        except (TypeError, ValueError):
            pass
    elif "tableId" in cfg:
        try:
            cfg["tableId"] = int(cfg["tableId"])
        except (TypeError, ValueError):
            pass
    orders = cfg.get("orders")
    if not isinstance(orders, list):
        orders = []
    orders = [_norm_order(o) for o in orders]
    # Default is unique PER GROUP (kind + linkFieldId): the "field" orders of a
    # table and the "list" orders of each of its link fields are independent
    # families, each with its own default.
    seen = set()
    for o in orders:
        g = (o["kind"], o["linkFieldId"])
        if o["default"] and g not in seen:
            seen.add(g)
        else:
            o["default"] = False
    groups = {}
    for o in orders:
        groups.setdefault((o["kind"], o["linkFieldId"]), []).append(o)
    for g, members in groups.items():
        if g not in seen and members:
            members[0]["default"] = True
    cfg["orders"] = orders
    return cfg


def default_manual_orders(table_id):
    return {"_v": SCHEMA_VERSION, "tableId": int(table_id), "orders": []}


def validate_manual_orders(cfg):
    """Return a list of human-readable errors (empty = valid)."""
    errs = []
    if not isinstance(cfg, dict):
        return ["config must be an object"]
    orders = cfg.get("orders")
    if not isinstance(orders, list):
        return ["orders must be a list"]
    seen_ids = set()
    defaults = 0
    for i, o in enumerate(orders):
        if not isinstance(o, dict):
            errs.append(f"orders[{i}] must be an object")
            continue
        oid = o.get("orderId")
        if not isinstance(oid, str) or not oid:
            errs.append(f"orders[{i}] missing orderId")
        elif oid in seen_ids:
            errs.append(f"orders[{i}] duplicate orderId {oid}")
        else:
            seen_ids.add(oid)
        nm = o.get("name")
        if not isinstance(nm, str) or not nm.strip():
            errs.append(f"orders[{i}] missing name")
        if o.get("default"):
            defaults += 1  # counted per group below via _dg
        fid = o.get("fieldId")
        if fid is not None and not (isinstance(fid, str) and _FIELD_RE.match(fid)):
            errs.append(f"orders[{i}] fieldId must be field_<n> or null")
        if o.get("kind") == "list":
            lfid = o.get("linkFieldId")
            if not (isinstance(lfid, str) and _FIELD_RE.match(lfid)):
                errs.append(f"orders[{i}] kind=list requires linkFieldId (field_<n>)")
    _dg = {}
    for o in orders:
        if isinstance(o, dict):
            g = (o.get("kind") or "field", o.get("linkFieldId"))
            _dg.setdefault(g, 0)
            if o.get("default"):
                _dg[g] += 1
    for g, n in _dg.items():
        if n != 1:
            errs.append(f"group {g} must have exactly one default order")
    return errs
