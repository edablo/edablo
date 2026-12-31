# SPDX-License-Identifier: AGPL-3.0-or-later
# backend/recordlayout_schema.py
# Pure, dependency-free schema helpers for record-detail layouts AND record
# create-forms (E1 epic + F8 Slice B / F9). Both are designed, react-grid-layout
# canvases (COLS=24). A LAYOUT binds to an existing {tableId, rowId} for reading;
# a FORM binds to a NEW empty record being created. One table can hold several of
# each; exactly one is the default. Field references use Baserow field ids
# (field_XXXX, D3 field-ID keying) -- never titles.
#
# Layout envelope (schema v1):
#   {"_v": 1, "tableId": 865,
#    "layouts": [{"layoutId": "rl_xxxx", "name": "Default", "default": true,
#                 "grid": [...], "widgets": {...}}]}
# Form envelope is identical with "forms"/"formId" (fm_xxxx) in place of
# "layouts"/"layoutId". Per-field constraints (required, range) live inside the
# form widget config, so the envelope shape is shared.
#
# T44 S6 -- SECTIONS MODE (additive, per-item): a layout/form may instead carry a
# "sections" array (composer-only stack, mirrors the page envelope v3). Then the
# item body lives inside sections rather than top-level grid/widgets:
#   {"layoutId": "rl_xxxx", "name": "Default", "default": true,
#    "headerGrid": [...], "headerWidgets": {...},   # modal header-bar zone (kept SEPARATE)
#    "sections": [{"id": "sec_xxxx",
#                  "header": {"visible": false, "title": "", "frameStyle": "none",
#                             "bgColor": "none", "buttons": [], "print": true},
#                  "body": {"kind": "composer", "grid": [...], "widgets": {...}}}]}
# Record detail is ALWAYS composer (no full-bleed). "section_header" is ABSORBED
# into a section's header (forbidden as a body widget). The discriminator is the
# presence of "sections" on the item -- legacy grid/widgets items are untouched
# (zero migration; new sections-mode layouts are created by the designer). The
# section header name drives the top SectionNav chips (the same jump-to-section
# bar that section_header fed before), so naming a section == a nav chip.
#
# Reused by router_recordlayout.py + router_recordform.py: normalize on GET
# (idempotent via _v), validate on PUT. No FastAPI / no relative imports.

import re
import secrets

from .pageconfig_schema import GRID_RES, scale_grid_item, _norm_section_pdf, table_ref_errors  # T94 half vertical grid step; T741 S1 per-section PDF
from .recordlayout_views import inherit_view_ids, normalize_views   # T684
from .form_visibility import SECTION_VISIBILITY_OPS as _SECTION_VW_OPS, STAT_RULE_OPS as _STAT_RULE_OPS  # T1073 section target: + the date family; T1076 stat arm: numeric comparisons only
from .form_visibility import (is_exact_day_value as _vw_exact_day, VISIBILITY_OPS as _VW_TREE_OPS,  # T947 one operator table, shared with the evaluator
                              visible_when_field_ids as _vw_field_ids)

SCHEMA_VERSION = 1

# Record-bound widget types. Mirrors frontend widgets/recordWidgets/registry.js.
# T1032: `stat` joins (record-scoped aggregate tile); `comments` was in the FE
# body picker (T36) but missing here, so a saved layout carrying one failed the
# same "unknown type" gate — both added in one stroke.
RECORD_WIDGET_TYPES = {"field", "section_header", "text", "linked", "tabs", "buttons", "history", "comments", "stat", "signature",   # T1305: signature pad
                       "stages"}   # T1531: the stage path
# ⚠ THIS LIST IS THE SECOND HALF OF widgets/recordWidgets/registry.js AND THEY
# DISAGREE SILENTLY. Normalisation runs BEFORE validation on the PUT path, so a
# type this set does not know is STRIPPED before the validator can object: the
# designer saves a layout, gets {"ok":true}, and the widget is simply gone --
# measured 2026-09-12 with `stages`, twice, before the cause was found.
# test_record_widget_type_parity.py holds the two lists together.


def _norm_grid_item(g):
    """One react-grid-layout entry -> {i,x,y,w,h} with int coords. Keeps extras."""
    if not isinstance(g, dict):
        return None
    out = dict(g)
    out["i"] = str(g.get("i", ""))
    for k, dflt in (("x", 0), ("y", 0), ("w", 12), ("h", 2)):
        try:
            out[k] = int(g.get(k, dflt))
        except (TypeError, ValueError):
            out[k] = dflt
    return out


def _norm_record_section(sec):
    """T44 S6: one record-layout/form section -> normalized
    {id, header{...}, body{kind:'composer', grid[], widgets{}}}. ADDITIVE (unknown
    keys kept). Generates id if missing. Composer-only -- record detail has no
    full-bleed, so kind is always 'composer'."""
    if not isinstance(sec, dict):
        sec = {}
    sec = dict(sec)
    if not isinstance(sec.get("id"), str) or not sec.get("id"):
        sec["id"] = "sec_" + secrets.token_hex(4)
    hdr = dict(sec.get("header")) if isinstance(sec.get("header"), dict) else {}
    hdr["visible"] = bool(hdr.get("visible"))
    hdr["title"] = hdr.get("title") if isinstance(hdr.get("title"), str) else ""
    hdr["frameStyle"] = hdr.get("frameStyle") if isinstance(hdr.get("frameStyle"), str) else "none"
    hdr["bgColor"] = hdr.get("bgColor") if isinstance(hdr.get("bgColor"), str) else "none"
    if not isinstance(hdr.get("buttons"), list):
        hdr["buttons"] = []
    # T1073: conditional section visibility. `visibleTo` (T238) answers WHO may
    # see the section and is enforced server-side; this answers WHETHER there is
    # anything to say about THIS record, and is decoration -- the row is at the
    # client either way. The two multiply, they never substitute: a role that
    # fails visibleTo never sees the section whatever the condition says.
    #
    # Absent key == always visible, the same convention visibleTo/roleAccess use.
    _svw = _norm_visible_when(hdr.get("visibleWhen"), _SECTION_VW_OPS)
    if _svw:
        hdr["visibleWhen"] = _svw
    else:
        hdr.pop("visibleWhen", None)
    # The rule's OUTCOME. 'hide' (default, absent) removes the section; 'collapse'
    # keeps it, folded. Collapse exists because a vanished section generates
    # "where did my tab go" where a folded one generates a click -- and the
    # section already owns a collapsed state, so this costs a branch, not a
    # mechanism.
    hdr["visibleWhenMode"] = "collapse" if hdr.get("visibleWhenMode") == "collapse" else "hide"
    if hdr["visibleWhenMode"] == "hide":
        hdr.pop("visibleWhenMode", None)          # absent == hide
    hdr["print"] = bool(hdr.get("print", True))
    hdr["pdf"] = _norm_section_pdf(hdr.get("pdf"))   # T741 S1
    sec["header"] = hdr
    body = dict(sec.get("body")) if isinstance(sec.get("body"), dict) else {}
    body["kind"] = "composer"  # record detail is always composer (no full_bleed)
    grid = body.get("grid")
    body["grid"] = [g for g in (_norm_grid_item(x) for x in grid) if g is not None] if isinstance(grid, list) else []
    if not isinstance(body.get("widgets"), dict):
        body["widgets"] = {}
    sec["body"] = body
    return sec


def _norm_item(item, id_key, id_prefix, default_name):
    """Single layout/form dict -> normalized (ADDITIVE). Generates id if missing."""
    if not isinstance(item, dict):
        item = {}
    item = dict(item)
    if not isinstance(item.get(id_key), str) or not item.get(id_key):
        item[id_key] = id_prefix + secrets.token_hex(4)
    if not isinstance(item.get("name"), str) or not item.get("name"):
        item["name"] = default_name
    item["default"] = bool(item.get("default"))
    # T44 S6: "sections mode" when the item carries a sections[] array (the body
    # then lives inside sections, composer-only). Legacy grid/widgets shape is
    # left untouched when no sections key is present (additive; zero migration).
    if isinstance(item.get("sections"), list):
        item["sections"] = [_norm_record_section(s) for s in item["sections"]]
        item.pop("grid", None)     # body lives inside sections now
        item.pop("widgets", None)
    else:
        grid = item.get("grid")
        if isinstance(grid, list):
            item["grid"] = [g for g in (_norm_grid_item(x) for x in grid) if g is not None]
        else:
            item["grid"] = []
        if not isinstance(item.get("widgets"), dict):
            item["widgets"] = {}
    # headerGrid / headerWidgets: mini react-grid-layout canvas embedded IN the modal
    # header bar (the bar with the X button). Same widget model as the body grid;
    # field widgets get full config (size, position, resize). Editable in the designer.
    hg = item.get("headerGrid")
    if not isinstance(hg, list):
        item["headerGrid"] = []
    else:
        item["headerGrid"] = [g for g in (_norm_grid_item(x) for x in hg) if g is not None]
    if not isinstance(item.get("headerWidgets"), dict):
        item["headerWidgets"] = {}
    # T900 (forms): label of the submit button, per form. The key is optional and
    # this normalizer is ADDITIVE, so nothing needs migrating -- coerce only when
    # present, and keep it a short plain string (empty = the client default).
    if "submitLabel" in item:
        _sl = item.get("submitLabel")
        item["submitLabel"] = _sl.strip()[:60] if isinstance(_sl, str) else ""
    # T1071 (forms): the UPSERT key -- one field the submit matches on instead of
    # always inserting. Stored per FORM, deliberately not inherited from
    # field_meta.unique: toggling `unique` on a field must not silently turn a
    # create form into an update form. Same additive shape as submitLabel; the
    # value is a canonical "field_XXXX" and anything else is dropped, so a
    # tampered client cannot steer the match onto an arbitrary column name.
    # Empty / absent = plain create, which is the pre-T1071 behaviour.
    if "upsertKeyFieldId" in item:
        _uk = item.get("upsertKeyFieldId")
        item["upsertKeyFieldId"] = (_uk.strip()
                                    if isinstance(_uk, str) and _FIELD_KEY_RE.match(_uk.strip())
                                    else "")
    item.pop("summaryFields", None)
    # T922: the per-item role allowlist is retired. It was authored in
    # RecordLayoutsPanel and faithfully stored, but no reader ever consulted it
    # (resolveLayout and RecordFormModal take pinned/default/first; neither
    # router knew the key), so the control gated nothing while looking alive.
    # Layouts and forms are ASSIGNED deliberately -- a pinned layoutId / formId
    # on a widget, button or action -- which is where the who-gets-what decision
    # belongs. Dropping the keys here retires the two surviving entries on their
    # next save and keeps the dead setting from creeping back.
    item.pop("visibleTo", None)
    item.pop("ownerOnly", None)
    return item


def _normalize_collection(cfg, table_id, coll_key, id_key, id_prefix, default_name):
    """Legacy/partial config -> v1 envelope (additive, idempotent via _v). Ensures
    exactly one default item. Returns a new dict."""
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
    items = cfg.get(coll_key)
    if not isinstance(items, list):
        items = []
    items = [_norm_item(it, id_key, id_prefix, default_name) for it in items]
    # Exactly one default: keep the first flagged; else first item.
    seen_default = False
    for it in items:
        if it["default"] and not seen_default:
            seen_default = True
        else:
            it["default"] = False
    if items and not seen_default:
        items[0]["default"] = True
    cfg[coll_key] = items
    return cfg


def merge_items_onto_stored(cfg, stored, coll_key, id_key):
    """Layer an incoming collection envelope ON TOP of the STORED one, item by
    item, keyed by id_key (T1025). Returns a new dict; neither argument is
    mutated.

    A whole-collection PUT carries the client's model of every item, and no
    client models every key: RecordLayoutsPanel builds an item from
    id / name / sections / headerGrid / headerWidgets, so any other per-item key
    -- submitLabel (T900) today, whatever the schema grows tomorrow -- is simply
    not in the payload. Overwriting the file with that payload reads "absent" as
    "deleted" and drops the key from every OTHER item too, on a save the user
    made somewhere else. That is the T882 class (a key omitted from a request
    body vanishing silently) at collection scale, and guarding one key at a time
    inside one client leaves the trap armed for the next key and the next client.

    So an incoming item wins key by key and only keys it never mentioned survive
    from storage. The merge is deliberately SHALLOW -- one level, the item's own
    keys:
      * a value the client DID send wins outright, including an empty one, so
        clearing submitLabel by sending "" still clears it;
      * nested bodies (sections[], widgets{}, headerGrid[]) are replaced whole,
        never element by element -- a designer deleting a section or a widget
        sends a shorter array, and a deep merge would resurrect it.

    ITEMS are not merged either: membership and order come from the payload, so
    deleting an item still deletes it. That is also the limit of this fix -- a
    stale client PUTting a snapshot minutes old still wins on the items it
    carries, and no key-level merge can tell that apart from a deliberate
    delete. Closing that one needs a version/etag check on the collection: a
    different mechanism, tracked separately in T1025.

    MUST run BEFORE normalize_record_*. The normalizer is what RETIRES dead keys
    (visibleTo / ownerOnly, T922; default, T930) and it can only retire what it
    sees. Merging first hands it the stored copy and it drops them as designed;
    normalizing first would drop them from the payload only, and then this merge
    would restore them from storage -- quietly undoing both tickets.
    """
    if not isinstance(cfg, dict):
        return cfg
    incoming = cfg.get(coll_key)
    stored_items = stored.get(coll_key) if isinstance(stored, dict) else None
    if not isinstance(incoming, list) or not isinstance(stored_items, list) or not stored_items:
        return cfg
    by_id = {}
    for it in stored_items:
        if not isinstance(it, dict):
            continue                      # junk on disk is stepped over, not merged
        iid = it.get(id_key)
        if isinstance(iid, str) and iid and iid not in by_id:
            by_id[iid] = it               # first wins; duplicates are validate's job
    merged = []
    for it in incoming:
        prev = None
        if isinstance(it, dict):
            iid = it.get(id_key)
            # isinstance before the lookup: an id arriving as a list or a dict is
            # unhashable, and dict.get would raise on it rather than miss.
            if isinstance(iid, str) and iid:
                prev = by_id.get(iid)
        # A fresh dict every time: the stored item stays as it was read and the
        # caller's payload is not written through.
        merged.append({**prev, **it} if prev is not None else it)
    out = dict(cfg)
    out[coll_key] = merged
    return out


# ── T1025 S1: a revision on the collection, so a stale save can be REFUSED ──
# The merge above protects the KEYS inside an item. It cannot protect the
# MEMBERSHIP of the list, because "my list has no fm_3" reads identically whether
# the user just deleted it or simply never learned that someone else did. Observed
# 2026-08-13: a form deleted in one tab came back when an older designer tab, still
# holding the pre-delete collection in state, autosaved on close.
#
# So the envelope carries `_rev`, bumped on every write, and each item carries the
# `_rev` at which its CONTENT last changed. A client that read rev 7 says so when
# it writes; if storage has moved on, the write is refused rather than applied
# blind. The per-item stamp is what S2 will use to prove two concurrent saves
# touched different forms and let those through silently -- it is recorded now so
# the history exists by the time the prover needs it.

REV_KEY = "_rev"


def _as_rev(v):
    """A revision is a non-negative int or nothing. Anything else on disk (a
    string, a float, a hand-edit) counts as MISSING rather than as a number to
    compare against -- a wrong comparison would refuse legitimate writes."""
    if isinstance(v, bool) or not isinstance(v, int):
        return None
    return v if v >= 0 else None


def collection_rev(cfg):
    """The stored revision of an envelope, or None when it has none (a file
    written before this feature, or no file at all)."""
    return _as_rev(cfg.get(REV_KEY)) if isinstance(cfg, dict) else None


def _same_content(a, b):
    """Two items are the same for revision purposes when they agree on every key
    except the revision stamp itself (which is the thing being decided)."""
    return {k: v for k, v in a.items() if k != REV_KEY} == \
           {k: v for k, v in b.items() if k != REV_KEY}


def stamp_revision(cfg, stored, coll_key, id_key):
    """Bump the envelope revision and stamp each item with the revision at which
    its content last changed. Returns a new dict; neither argument is mutated.

    An item whose content is byte-identical to the stored one KEEPS its old
    stamp: a save that rewrites the whole collection to rename one form must not
    make every other form look freshly touched, or the disjointness proof in S2
    would never find two saves that do not collide.

    Runs LAST, after merge and normalize -- it compares what is about to be
    written, so it has to see the final shape.
    """
    if not isinstance(cfg, dict):
        return cfg
    prev_rev = collection_rev(stored)
    new_rev = (prev_rev + 1) if prev_rev is not None else 1
    by_id = {}
    if isinstance(stored, dict):
        for it in (stored.get(coll_key) or []):
            if isinstance(it, dict) and isinstance(it.get(id_key), str) and it[id_key]:
                by_id.setdefault(it[id_key], it)
    items = []
    for it in (cfg.get(coll_key) or []):
        if not isinstance(it, dict):
            items.append(it)
            continue
        it = dict(it)
        iid = it.get(id_key)
        prev = by_id.get(iid) if isinstance(iid, str) and iid else None
        prev_stamp = _as_rev(prev.get(REV_KEY)) if isinstance(prev, dict) else None
        if prev is not None and prev_stamp is not None and _same_content(prev, it):
            it[REV_KEY] = prev_stamp        # unchanged -> keep the old stamp
        else:
            it[REV_KEY] = new_rev           # new, changed, or never stamped
        items.append(it)
    out = dict(cfg)
    out[coll_key] = items
    out[REV_KEY] = new_rev
    return out


def is_stale_write(stored, base_rev):
    """True when the caller based its payload on a revision that storage has
    since moved past -- i.e. somebody saved in between and this write would
    silently undo them.

    Answers False (let it through) in every case where staleness cannot be
    PROVEN: no revision on disk yet (a file from before this feature, or a first
    save), or a client that sent no base. Refusing on a maybe would block real
    work to guard against a hypothetical, and the merge already limits the damage
    to list membership.
    """
    stored_rev = collection_rev(stored)
    base = _as_rev(base_rev)
    if stored_rev is None or base is None:
        return False
    return base != stored_rev


def _validate_record_sections(sections, prefix, errs):
    """T44 S6: validate an item's sections[] (composer-only; section_header is
    absorbed into the header, never a body widget; root always >= 1 section)."""
    if not sections:
        errs.append(f"{prefix}.sections must have at least one section")
        return
    sec_ids = set()
    for si, sec in enumerate(sections):
        if not isinstance(sec, dict):
            errs.append(f"{prefix}.sections[{si}] must be an object")
            continue
        sid = sec.get("id")
        if not isinstance(sid, str) or not sid:
            errs.append(f"{prefix}.sections[{si}] missing string 'id'")
        elif sid in sec_ids:
            errs.append(f"{prefix}.sections[{si}] duplicate id '{sid}'")
        else:
            sec_ids.add(sid)
        body = sec.get("body", {})
        if not isinstance(body, dict):
            errs.append(f"{prefix}.sections[{si}].body must be an object")
            continue
        if body.get("kind") != "composer":
            errs.append(f"{prefix}.sections[{si}].body.kind must be 'composer' (record detail has no full-bleed)")
        if not isinstance(body.get("grid", []), list):
            errs.append(f"{prefix}.sections[{si}].body.grid must be a list")
        widgets = body.get("widgets", {})
        if not isinstance(widgets, dict):
            errs.append(f"{prefix}.sections[{si}].body.widgets must be an object")
            continue
        for wid, w in widgets.items():
            if not isinstance(w, dict):
                errs.append(f"{prefix}.sections[{si}].body.widgets['{wid}'] must be an object")
                continue
            wtype = w.get("type")
            if not isinstance(wtype, str) or not wtype:
                errs.append(f"{prefix}.sections[{si}].body.widgets['{wid}'] missing string 'type'")
            elif wtype == "section_header":
                errs.append(f"{prefix}.sections[{si}].body.widgets['{wid}'] 'section_header' is absorbed into the section header, not a body widget")
            elif wtype not in RECORD_WIDGET_TYPES:
                errs.append(f"{prefix}.sections[{si}].body.widgets['{wid}'] unknown type '{wtype}'")


def _validate_collection(cfg, coll_key, id_key, label):
    """Lenient structural validation for the PUT write path. Returns list of
    error strings (empty = ok)."""
    errs = []
    if not isinstance(cfg, dict):
        return [label + " config must be a JSON object"]
    items = cfg.get(coll_key, [])
    if not isinstance(items, list):
        return ["'" + coll_key + "' must be a list"]
    ids = set()
    for li, it in enumerate(items):
        if not isinstance(it, dict):
            errs.append(f"{coll_key}[{li}] must be an object")
            continue
        iid = it.get(id_key)
        if not isinstance(iid, str) or not iid:
            errs.append(f"{coll_key}[{li}] missing string '{id_key}'")
        elif iid in ids:
            errs.append(f"{coll_key}[{li}] duplicate {id_key} '{iid}'")
        else:
            ids.add(iid)
        # T44 S6: sections-mode item -> validate sections; else legacy grid/widgets.
        if isinstance(it.get("sections"), list):
            _validate_record_sections(it["sections"], f"{coll_key}[{li}]", errs)
            continue
        if not isinstance(it.get("grid", []), list):
            errs.append(f"{coll_key}[{li}].grid must be a list")
        widgets = it.get("widgets", {})
        if not isinstance(widgets, dict):
            errs.append(f"{coll_key}[{li}].widgets must be an object")
            continue
        for wid, w in widgets.items():
            if not isinstance(w, dict):
                errs.append(f"{coll_key}[{li}].widgets['{wid}'] must be an object")
                continue
            wtype = w.get("type")
            if not isinstance(wtype, str) or not wtype:
                errs.append(f"{coll_key}[{li}].widgets['{wid}'] missing string 'type'")
            elif wtype not in RECORD_WIDGET_TYPES:
                errs.append(f"{coll_key}[{li}].widgets['{wid}'] unknown type '{wtype}'")
    return errs


def _iter_record_grid_items(cfg):
    """Yield every react-grid-layout item in a record-layout OR record-form cfg.

    Walks BOTH the "layouts" and "forms" collections (only one is present in a
    given cfg; the other is skipped). For each item, three grid zones are
    descended -- mirroring _norm_item: legacy item["grid"][], every
    item["sections"][].body["grid"][] (sections mode), and the modal-header
    item["headerGrid"][]. Single source of truth for the T94 vertical scaler.
    """
    if not isinstance(cfg, dict):
        return
    for coll_key in ("layouts", "forms"):
        coll = cfg.get(coll_key)
        if not isinstance(coll, list):
            continue
        for item in coll:
            if not isinstance(item, dict):
                continue
            grid = item.get("grid")
            if isinstance(grid, list):
                for g in grid:
                    if isinstance(g, dict):
                        yield g
            secs = item.get("sections")
            if isinstance(secs, list):
                for sec in secs:
                    if not isinstance(sec, dict):
                        continue
                    body = sec.get("body")
                    if isinstance(body, dict) and isinstance(body.get("grid"), list):
                        for g in body["grid"]:
                            if isinstance(g, dict):
                                yield g
            hg = item.get("headerGrid")
            if isinstance(hg, list):
                for g in hg:
                    if isinstance(g, dict):
                        yield g


def scale_grid_vertical_records(cfg):
    """Normalize a record-layout/form cfg to grid resolution 2 (T94). Idempotent.

    Same contract as pageconfig_schema.scale_grid_vertical but for the record
    envelope's separate grid arrays. No-op when cfg["_gridRes"] == GRID_RES;
    otherwise doubles y/h of every grid item (all three zones) once and stamps
    _gridRes. MUST run AFTER normalize_record_* so res-1 defaults are scaled too.
    """
    if not isinstance(cfg, dict):
        return cfg
    if cfg.get("_gridRes") == GRID_RES:
        return cfg
    for g in _iter_record_grid_items(cfg):
        scale_grid_item(g)
    cfg["_gridRes"] = GRID_RES
    return cfg


# ── T1009 S1: the per-table ROW-CLICK pin ────────────────────────────────
# `clickLayoutId` at the ENVELOPE ROOT names the layout that opens when a record
# is opened with NO widget behind it -- a Raw Data row click, a global-search
# hit, a notification deep-link, a linked-record chip. Those opens carry no
# layoutId, so before this they resolved to `unset` and every click produced the
# T927 "No record layout selected" panel.
#
# Three properties, all load-bearing:
#   * NULL BY DEFAULT, NEVER AUTO-FILLED. The per-item `default` flag is not
#     reused for this: _normalize_collection FORCES that flag onto the first
#     item, so pinning row-click to it would resurrect exactly the implicit
#     fallback T927 removed.
#   * THE PIN IS THE SWITCH. No separate "record click on/off" setting exists --
#     pin set means the affordance is offered, pin absent means it is gone. A
#     toggle that can sit ON with nothing picked is today's nagging modal.
#   * A DANGLING PIN IS NOT AUTO-CLEARED. Deleting the pinned layout leaves the
#     pin pointing at a dead id on purpose: auto-clearing turns "missing" into
#     "never set" and silently kills the click, which is the failure T913
#     removed. The runtime reports it instead (T1009 S5/S6).
CLICK_LAYOUT_KEY = "clickLayoutId"

# Shape only. A pin is a layout id, but referential integrity is NOT checked
# here: the same PUT that deletes the pinned layout carries the pin, and
# rejecting it would make the delete impossible.
_CLICK_LAYOUT_RE = re.compile(r"^[A-Za-z0-9_-]{1,64}$")


def _norm_click_layout(cfg):
    """Coerce the root row-click pin. ABSENT and null both mean "no pin", and
    the key is dropped in that case so an unpinned envelope is byte-identical to
    one written before this feature. A non-empty string is kept verbatim (junk
    is caught by validate, not silently discarded -- a pin that vanishes on save
    is worse than a 422 that says why)."""
    if CLICK_LAYOUT_KEY not in cfg:
        return cfg
    v = cfg.get(CLICK_LAYOUT_KEY)
    if v is None or (isinstance(v, str) and not v.strip()):
        cfg.pop(CLICK_LAYOUT_KEY, None)     # null / "" == no pin
    elif isinstance(v, str):
        cfg[CLICK_LAYOUT_KEY] = v.strip()
    # Anything else is left ALONE for validate to reject by shape. Dropping it
    # here would answer a client bug with silence, and the client would go on
    # believing it had pinned something.
    return cfg


def normalize_record_layouts(cfg, table_id=None):
    return normalize_views(_norm_click_layout(       # T684: tabs -- layouts only, a form has steps
        _normalize_collection(cfg, table_id, "layouts", "layoutId", "rl_", "Layout")))


def merge_record_layouts(cfg, stored):
    """T1025: layer an incoming layouts envelope onto the stored one, keyed by
    layoutId. Call BEFORE normalize_record_layouts -- see merge_items_onto_stored
    for why the order is load-bearing.

    T1009 S1: the ROOT pin gets the same treatment as an item key. Every client
    that writes this envelope today sends {layouts: [...]} and nothing else, so
    taking the payload's root verbatim would read "absent" as "cleared" and drop
    the pin on every rename, duplicate or designer autosave -- the T882 class one
    level up from the one merge_items_onto_stored closes. Absent inherits;
    PRESENT WINS, including an explicit null, which is how the pin is cleared."""
    out = inherit_view_ids(merge_items_onto_stored(cfg, stored, "layouts", "layoutId"), stored)   # T684
    if isinstance(out, dict) and isinstance(stored, dict) \
            and CLICK_LAYOUT_KEY not in out and CLICK_LAYOUT_KEY in stored:
        out = dict(out)
        out[CLICK_LAYOUT_KEY] = stored[CLICK_LAYOUT_KEY]
    return out


def stamp_record_layouts_rev(cfg, stored):
    """T1025 S1: bump the layouts envelope revision. Call LAST, after normalize."""
    return stamp_revision(cfg, stored, "layouts", "layoutId")


def default_record_layouts(table_id=None):
    """T44 S10: default record-layout collection for a table with NO saved
    layout -- ONE sections-mode layout with a single empty root section (mirrors
    default_v3_page for pages). Replaces the old flat auto-fields drawer
    fallback: the designer opens straight into a section to build, and record
    detail is sections-only too. layoutId / section id are FIXED so repeated
    GETs are stable until the first save."""
    layout = {
        "layoutId": "rl_default", "name": "Default", "default": True,
        "sections": [{
            "id": "sec_root",
            "header": {"visible": False, "title": "", "frameStyle": "none",
                       "bgColor": "none", "buttons": [], "print": True},
            "body": {"kind": "composer", "grid": [], "widgets": {}},
        }],
        "headerGrid": [], "headerWidgets": {},
    }
    out = _normalize_collection({"layouts": [layout]}, table_id,
                                "layouts", "layoutId", "rl_", "Layout")
    out["_gridRes"] = GRID_RES
    return out


def malformed_widget_buckets(cfg):
    """Every place in a RAW body where `widgets` is present but is NOT an object.

    T1666, and the example in the first version of that ticket was WRONG -- worth
    saying, because the wrong example points at the wrong repair. Measured against
    the live server 2026-09-12:

      widgets = {"w1": {"type": "zzz"}}   (unknown TYPE)   -> HTTP 422, named. LOUD.
      widgets = [ {"type": "field"} ]     (malformed SHAPE) -> {"ok": true}. SILENT.

    So the mechanism is exactly as described -- normalisation runs before
    validation and the validator goes blind -- but it bites on SHAPE, not on type.
    An unknown type SURVIVES normalisation, so the validator still sees it and
    refuses. A `widgets` that is a list, a string or null is REPLACED with `{}`,
    which then validates perfectly clean: the write succeeds and the widgets are
    gone. That is how a real layout was lost here, once, in silence.

    ⚠ Narrow on purpose. It reads the SHAPE of one key and nothing else, so it
    cannot reject anything normalisation would have legitimately fixed -- unlike
    running the whole validator first, which was measured to reject a layout
    created without a layoutId (normalisation is what assigns one).
    """
    out = []
    if not isinstance(cfg, dict):
        return out
    for li, it in enumerate(cfg.get("layouts") or []):
        if not isinstance(it, dict):
            continue
        lid = it.get("layoutId") or ("layouts[%d]" % li)
        if isinstance(it.get("sections"), list):
            for si, sec in enumerate(it["sections"]):
                body = sec.get("body") if isinstance(sec, dict) else None
                if isinstance(body, dict) and "widgets" in body and not isinstance(body["widgets"], dict):
                    out.append(("%s.sections[%d]" % (lid, si), type(body["widgets"]).__name__))
        elif "widgets" in it and not isinstance(it["widgets"], dict):
            out.append((lid, type(it["widgets"]).__name__))
    return out


def dropped_widgets(before, after):
    """Widget ids present in `before` and gone from `after` -- what normalisation
    removed, whatever the reason.

    T1666 (c). Even with the unknown-type case refused above, normalisation may
    legitimately drop things, and today it says NOTHING when it does. A caller
    that is told `{"ok": true}` has no way to learn its layout came back smaller.
    Silence about a legal removal is the same class as silence about an illegal
    one -- harder to notice, because nobody is looking.
    """
    def ids(cfg):
        seen = {}
        if not isinstance(cfg, dict):
            return seen
        for it in cfg.get("layouts") or []:
            if not isinstance(it, dict):
                continue
            lid = it.get("layoutId") or "?"
            pots = []
            if isinstance(it.get("sections"), list):
                pots = [s.get("body", {}).get("widgets") for s in it["sections"] if isinstance(s, dict)]
            elif isinstance(it.get("widgets"), dict):
                pots = [it["widgets"]]
            for w in pots:
                if isinstance(w, dict):
                    for wid, cfgw in w.items():
                        seen[(lid, wid)] = (cfgw or {}).get("type") if isinstance(cfgw, dict) else None
        return seen
    a, b = ids(before), ids(after)
    return [{"layoutId": k[0], "widgetId": k[1], "type": a[k]} for k in a if k not in b]


def validate_record_layouts(cfg):
    errs = _validate_collection(cfg, "layouts", "layoutId", "record layouts") + table_ref_errors(cfg)   # T2693
    # T1009 S1: shape of the root row-click pin. Deliberately NOT a reference
    # check -- see CLICK_LAYOUT_KEY.
    if isinstance(cfg, dict) and CLICK_LAYOUT_KEY in cfg:
        v = cfg.get(CLICK_LAYOUT_KEY)
        if not (isinstance(v, str) and _CLICK_LAYOUT_RE.match(v)):
            errs.append(f"'{CLICK_LAYOUT_KEY}' must be a layout id string or null")
    return errs


# ---- T51 S0: per-form, per-field config (default mode / locked / dynamic) ----
# A FORM's field widget config (widget.config) may carry, beyond the static
# `defaultValue` + `required` that already existed:
#   locked        -- bool; field renders read-only (no input frame) but its value
#                     is still sent on submit. Kept only when True.
#   defaultMode   -- 'static' (== absent) | 'dynamic' | 'none'. 'dynamic' kept ONLY
#                     with a recognized dynamicSource, else collapses to static; 'none'
#                     (T915 "leave empty", T1933) is kept, minus any source. Back-compat:
#                     an existing defaultValue with no defaultMode == a static default.
#   dynamicSource -- one of today / tomorrow / now / currentUser / parentRecord / parentField. Resolved at
#                     form-open (S3) and re-applied server-side on submit (S4).
# These are FORM-only -- record-detail layouts read existing rows, so default /
# locked / dynamic are meaningless there -- hence normalized + validated in the
# form helpers below, NOT in the shared _norm_item / _validate_collection.
# INVARIANT (validate, the maintainer 2026-06-15): locked === True requires a resolvable
# source -- a static defaultValue present OR a dynamicSource set -- "locked with
# nothing to send" is rejected (422) rather than silently unlocked.

_FORM_DYNAMIC_SOURCES = {"today", "tomorrow", "now", "currentUser", "parentRecord", "parentField"}   # T2742: parentField + parentFieldId

# T152: conditional visibility of a FORM field widget -- config.visibleWhen
# {logic: 'and'|'or' (optional, default and), conditions: [{fieldId, op, value?}]}.
# Evaluated live against the form DRAFT on the client and re-evaluated on submit
# (router_recordform): a hidden field's submitted value is stripped and its
# `required` is skipped. Absent key == always visible (full back-compat).
_VW_OPS = {"eq", "neq", "contains", "not_contains", "gt", "gte", "lt", "lte",
           "empty", "not_empty", "has_any", "has_none"}
_VW_VALUELESS = {"empty", "not_empty"}


def _norm_vw_legacy_leaf(c):
    """The pre-T947 leaf: {fieldId, op, value?}. Kept as-is on disk until the
    designer edits the rule; form_visibility upgrades it on READ."""
    fid, op = c.get("fieldId"), c.get("op")
    if not (isinstance(fid, str) and _FIELD_KEY_RE.match(fid.strip())):
        return None
    if op not in _VW_OPS:
        return None
    item = {"fieldId": fid.strip(), "op": op}
    if op not in _VW_VALUELESS:
        v = c.get("value")
        ok = ((isinstance(v, str) and v.strip() != "")
              or _is_number(v) or isinstance(v, bool)
              or (isinstance(v, list) and len(v) > 0
                  and op in ("has_any", "has_none", "eq", "neq")))
        if not ok:
            return None
        item["value"] = v
    return item


def _norm_vw_node(node, depth=0, ops=None):
    """The T947 leaf/group: the same condition tree FilterControl builds for a
    view filter. Operators are checked against an operator TABLE -- the one the
    twin evaluators implement for this target -- so a token this build cannot
    execute never reaches storage (T874: an unknown operator compiles to silence,
    not noise).

    T1073: `ops` selects the target's vocabulary. Default (None) is the FORM
    field table; a record SECTION passes SECTION_VISIBILITY_OPS, which adds the
    relative dates. A FORM rule compares a date with an exact day only (T953):
    a relative one would ask the browser's clock and the server's."""
    if not isinstance(node, dict) or depth > 5:
        return None
    ops = ops if ops is not None else _VW_TREE_OPS
    conds = []
    raw = node.get("conditions")
    for c in (raw if isinstance(raw, list) else []):
        if not isinstance(c, dict):
            continue
        if c.get("type") == "group":
            g = _norm_vw_node(c, depth + 1, ops)
            if g:
                item = {"type": "group"}
                if isinstance(c.get("id"), str):
                    item["id"] = c["id"]
                item.update(g)
                conds.append(item)
            continue
        # A legacy leaf pasted next to tree leaves stays legal: dropping it here
        # would take a condition away without a word (Key learning T924).
        if c.get("field") is None and c.get("fieldId") is not None:
            leg = _norm_vw_legacy_leaf(c)
            if leg:
                conds.append(leg)
            continue
        fid, op = c.get("field"), c.get("operator")
        if not (isinstance(fid, str) and _FIELD_KEY_RE.match(fid.strip())):
            continue
        if op not in ops or (ops is _VW_TREE_OPS and not _vw_exact_day(op, c.get("value"))):   # T953
            continue
        item = {"field": fid.strip(), "operator": op}
        if isinstance(c.get("id"), str):
            item["id"] = c["id"]
        if isinstance(c.get("fieldUidt"), str) and c["fieldUidt"]:
            item["fieldUidt"] = c["fieldUidt"]
        if op not in _VW_VALUELESS:
            v = c.get("value")
            if isinstance(v, str) and v.strip() != "":
                item["value"] = v
            elif _is_number(v) or isinstance(v, bool):
                item["value"] = v
            else:
                continue
        conds.append(item)
    if not conds:
        return None
    return {"logicalOperator": "or" if str(node.get("logicalOperator") or "and").lower() == "or" else "and",
            "conditions": conds}


def _norm_stat_visible_when(vw):
    """T1076: the STAT arm of a section rule -- {source:'stat', stat{...},
    rule{operator, value?}}.

    The `stat` subobject is the badge's, key for key (T1047 SectionBadges), and
    for the same reason the badge locks it at config time: the thing asking the
    question renders long before -- and often instead of -- the thing it is
    asking about, so it may not depend on the host schema to know what it counts.

    `filters` rides through UNNORMALIZED, exactly as the badge's does. That is a
    conscious asymmetry with the record arm, whose operators ARE checked here:
    a filter tree is compiled to a WHERE by the aggregate endpoint, which already
    validates it, while a visibility CONDITION is executed by two hand-written
    evaluators that must agree on a token list. Two different jobs, two different
    amounts of suspicion.

    Returns the canonical dict, or None when the rule cannot answer anything --
    no table or no usable operator means there is no question, and a rule that is
    no question must not reach storage looking like one.
    """
    stat = vw.get("stat")
    rule = vw.get("rule")
    if not isinstance(stat, dict) or not isinstance(rule, dict):
        return None
    tid = stat.get("tableId")
    try:
        tid = int(tid)
    except (TypeError, ValueError):
        return None
    op = rule.get("operator")
    if op not in _STAT_RULE_OPS:
        return None
    out_stat = {"tableId": tid,
                "aggregation": (stat.get("aggregation") if isinstance(stat.get("aggregation"), str)
                                and stat.get("aggregation") else "count_records")}
    if isinstance(stat.get("field"), str) and stat["field"]:
        out_stat["field"] = stat["field"]
    if isinstance(stat.get("filters"), dict):
        out_stat["filters"] = stat["filters"]
    # linkField scopes the aggregate to the mounted record ("this employee's
    # entries"), the same key SectionBadges uses -- and, as there, it is the RAW
    # numeric Baserow field id, not a 'field_XXXX' token. get_stat takes it that
    # way, so storing the token would mean stripping it again on every send, in
    # two places, forever. Meaningless on a page section, where nothing is
    # mounted -- kept anyway rather than stripped, because the SAME layout can be
    # opened as a record detail, and silently dropping the scope there would
    # widen the question without saying so.
    try:
        out_stat["linkField"] = int(stat["linkField"])
    except (KeyError, TypeError, ValueError):
        pass
    out_rule = {"operator": op}
    if op not in ("empty", "not_empty"):
        v = rule.get("value")
        if not (_is_number(v) or (isinstance(v, str) and v.strip() != "")):
            return None
        out_rule["value"] = v
    return {"source": "stat", "stat": out_stat, "rule": out_rule}


def _norm_visible_when(vw, ops=None):
    """Normalize a visibleWhen dict -> canonical shape or None when nothing
    valid remains. Accepts BOTH dialects: the T947 condition tree and the flat
    T152 rule (rules on disk are only rewritten when the designer edits them).
    Lenient: malformed conditions are dropped one by one (shape errors only --
    the self-reference invariant is validate's job, so a designer bug yields a
    clear 422 instead of a silently vanishing rule).

    `ops` is the target's operator table (T1073) -- see _norm_vw_node. It reaches
    the TREE dialect only: the flat T152 leaf is frozen at its own vocabulary
    because nothing writes it any more.

    T1076: `source` picks the ARM. Absent or 'record' is the condition tree above
    -- and absent is what every rule written before T1076 looks like, so the
    default is not a default, it is back-compatibility with a shape already on
    disk. 'stat' is the aggregate arm and has no `conditions` at all, which is
    why it must be answered BEFORE the conditions check below."""
    if not isinstance(vw, dict):
        return None
    if vw.get("source") == "stat":
        return _norm_stat_visible_when(vw)
    raw = vw.get("conditions")
    if not isinstance(raw, list) or not raw:
        return None
    is_tree = ("logicalOperator" in vw) or any(
        isinstance(c, dict) and (c.get("field") is not None or c.get("type") == "group")
        for c in raw)
    if is_tree:
        return _norm_vw_node(vw, 0, ops)
    conds = []
    for c in raw:
        if not isinstance(c, dict):
            continue
        item = _norm_vw_legacy_leaf(c)
        if item:
            conds.append(item)
    if not conds:
        return None
    out = {"conditions": conds}
    if vw.get("logic") == "or":
        out["logic"] = "or"
    return out


def _form_field_has_static_default(cfg):
    """True when config.defaultValue is a non-empty literal. 0 and False ARE valid
    defaults (number -> 0, checkbox -> unchecked-but-sent); only None / '' / [] /
    {} / missing count as absent."""
    if "defaultValue" not in cfg:
        return False
    dv = cfg["defaultValue"]
    if dv is None:
        return False
    if isinstance(dv, str) and not dv.strip():
        return False
    if isinstance(dv, (list, dict)) and len(dv) == 0:
        return False
    return True


def _norm_form_field_cfg(cfg):
    """Shape the T51 form-field keys on ONE field widget's config, in place
    (additive -- defaultValue / required / fieldId and any unknown keys are left
    untouched). Lenient: does NOT enforce the locked-needs-source invariant (that
    is validate's job, so a bad config yields a clear 422 instead of a silently
    dropped lock)."""
    if cfg.get("locked") is True:
        cfg["locked"] = True
    else:
        cfg.pop("locked", None)
    if not (cfg.get("defaultMode") == "dynamic" and cfg.get("dynamicSource") in _FORM_DYNAMIC_SOURCES):
        if cfg.get("defaultMode") != "none":           # T1933: keep the explicit "leave empty"
            cfg.pop("defaultMode", None)               # absent == static
        cfg.pop("dynamicSource", None)                 # source meaningless w/o dynamic
    # T152: conditional visibility -- canonical shape or key dropped entirely.
    _vw = _norm_visible_when(cfg.get("visibleWhen"))
    if _vw:
        cfg["visibleWhen"] = _vw
    else:
        cfg.pop("visibleWhen", None)
    return cfg


def _iter_form_field_widgets(item):
    """Yield every type=='field' widget config dict in a form item, across all
    widget zones: top-level widgets (legacy grid mode), each section's body.widgets
    (T44 S6 sections mode), and the modal header-bar widgets. Mutating a yielded
    dict mutates the item in place."""
    if not isinstance(item, dict):
        return
    zones = []
    for key in ("widgets", "headerWidgets"):
        z = item.get(key)
        if isinstance(z, dict):
            zones.append(z)
    secs = item.get("sections")
    if isinstance(secs, list):
        for s in secs:
            body = s.get("body") if isinstance(s, dict) else None
            if isinstance(body, dict) and isinstance(body.get("widgets"), dict):
                zones.append(body["widgets"])
    for zone in zones:
        for w in zone.values():
            if isinstance(w, dict) and w.get("type") == "field" and isinstance(w.get("config"), dict):
                yield w["config"]


# ---- record create-forms (F8 Slice B / F9) ----
def normalize_record_forms(cfg, table_id=None):
    out = _normalize_collection(cfg, table_id, "forms", "formId", "fm_", "Form")
    # T51 S0: shape the per-form, per-field config keys on every field widget.
    for it in out.get("forms", []):
        # T930: a form has no default. _normalize_collection stamps the flag on the
        # first item for the shared layout path; for forms nothing reads it now that
        # the submit fallback is gone, so drop it here instead of letting it persist
        # into the store and resurface as a "(default)" label.
        it.pop("default", None)
        for wcfg in _iter_form_field_widgets(it):
            _norm_form_field_cfg(wcfg)
    return out


def merge_record_forms(cfg, stored):
    """T1025: layer an incoming forms envelope onto the stored one, keyed by
    formId. Call BEFORE normalize_record_forms -- see merge_items_onto_stored for
    why the order is load-bearing."""
    return merge_items_onto_stored(cfg, stored, "forms", "formId")


def stamp_record_forms_rev(cfg, stored):
    """T1025 S1: bump the forms envelope revision. Call LAST, after normalize."""
    return stamp_revision(cfg, stored, "forms", "formId")


def validate_record_forms(cfg):
    from .also_set import form_problems   # T2602
    errs = _validate_collection(cfg, "forms", "formId", "record forms") + form_problems(cfg) + table_ref_errors(cfg)
    # T51 S0 invariant: a locked field widget needs a resolvable source -- a static
    # defaultValue present OR a dynamicSource set (validate runs on the normalized
    # cfg, so dynamicSource is already vetted). Otherwise reject the PUT (422).
    forms = cfg.get("forms") if isinstance(cfg, dict) else None
    if isinstance(forms, list):
        for fi, it in enumerate(forms):
            if not isinstance(it, dict):
                continue
            fid = it.get("formId") or f"forms[{fi}]"
            for wcfg in _iter_form_field_widgets(it):
                # T948: linkFilter -- the per-instance link-picker filter for THIS
                # form field. Normalization leaves unknown keys alone, so a wrong
                # SHAPE would persist and then be silently ignored by
                # permissions._link_filter_local (which requires a dict carrying
                # `conditions`). Reject the PUT instead: a filter that does not
                # narrow anything is exactly the failure the designer cannot see.
                _lfv = wcfg.get("linkFilter")
                if _lfv is not None and not isinstance(_lfv, dict):
                    _lff = wcfg.get("fieldId") or "?"
                    errs.append(f"form '{fid}' field {_lff}: linkFilter must be an object")
                elif isinstance(_lfv, dict) and not isinstance(_lfv.get("conditions"), list):
                    _lff = wcfg.get("fieldId") or "?"
                    errs.append(f"form '{fid}' field {_lff}: linkFilter.conditions must be a list")
                # T152: visibleWhen may not reference the widget's own field --
                # a field controlling its own visibility can never re-appear.
                _vw = wcfg.get("visibleWhen")
                _own = wcfg.get("fieldId")
                if isinstance(_vw, dict) and isinstance(_own, str):
                    # T947: the walk reads both dialects and descends into
                    # groups -- a self-reference nested one level down is the
                    # same broken rule as one at the root.
                    if _own in _vw_field_ids(_vw):
                        errs.append(f"form '{fid}' field {_own}: visibleWhen may not reference the field itself")
                if wcfg.get("locked") is not True:
                    continue
                src = wcfg.get("defaultMode") == "dynamic" and wcfg.get("dynamicSource")   # T2742: parentField is read by the browser, a suggestion: nothing to lock
                has_src = _form_field_has_static_default(wcfg) or (src in _FORM_DYNAMIC_SOURCES and src != "parentField")
                if not has_src:
                    fld = wcfg.get("fieldId") or "?"
                    errs.append(f"form '{fid}' field {fld}: locked requires a default value or a dynamic source")
    return errs


# ---- field meta (E18 S0) -- panel-side field property overlay ----
# {"_v": 1, "tableId": 865,
#  "fields": {"field_8473": {"displayLabel": "Cena netto",
#                            "linkReplacementText": "Otworz oferte",
#                            "roleAccess": ["manager", "owner"],
#                            "range": {"min": 0, "max": 100},
#                            "unique": true, "required": true,
#                            "checkboxStyle": {"icon": "heart", "color": "red"},
#                            "ratingStyle": {"icon": "star", "color": "orange"}}}}
# Holds ONLY panel-side additions Baserow has no column for (display label,
# link replacement text, role-access, numeric range, the unique / required
# constraints, and the checkbox / rating icon style -- E18-S9: the checkbox glyph
# has no native Baserow column and the panel's rating style is richer than native,
# so both live here as GLOBAL field properties rendered everywhere incl. Raw Data). Verified E18-S4: this Baserow build (migration 0208) exposes NO
# field-level unique/required column on database_field, so the panel owns those
# two constraints here and enforces them at write time (validate.py). Native
# Baserow props (name, type, format options, negative-allowed) stay in Baserow
# and are never duplicated here. ALL field keys are STRING "field_XXXX" (D3 keying;
# never ints -- Miniatures S9 lesson: Number() coercion lost the prefix).
# Every key and every property is optional; a missing entry means default
# behaviour (label = field.name, link cell shows the URL, roleAccess =
# everyone, no range). Unlike layouts/forms this is a keyed dict, not a
# named-item collection, so _normalize_collection does not apply -- the
# helpers below follow the same additive / idempotent-via-_v conventions.


# T1483: the field_meta half of this module now lives in field_meta_schema.py.
# Imported back (not re-implemented) so that every existing
# `from .recordlayout_schema import normalize_field_meta` keeps working, and so
# the layout code below can go on calling _FIELD_KEY_RE / _is_number the way it
# always has.
from .field_meta_schema import (                                   # noqa: E402,F401
    FIELD_META_VERSION, _FIELD_KEY_RE, _DIGIT_KEY_RE, _is_number,
    _norm_field_meta_entry, normalize_field_meta, validate_field_meta)
