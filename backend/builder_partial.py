# SPDX-License-Identifier: AGPL-3.0-or-later
# backend/builder_partial.py -- T2224 (AI Builder): the parts of a config the AI may
# read and change ONE AT A TIME, and the parts it may not change at all.
#
# Two problems, one module, because both are about "the rest of the config":
#
# 1. PRESERVED ELEMENTS. builder_schema.project() hands the AI a stored config in the
#    contract's shape and reports in `blocking` what the contract cannot express (a
#    widget type it does not cover, a stored value outside an enum). Until T2224 one
#    such element made the WHOLE config unsavable through the AI path -- measured on
#    northwind card 859: one linked widget with a pivot view and record_layout.save of the
#    card was refused for every change, anywhere on it. Now the read freezes the
#    smallest element around each blocking error into an opaque marker
#        {"$preserved": "<hash>", "type": ..., "id"/"viewId"/"i": ...}
#    and the write puts the stored original back by that hash (restore()), the way
#    graft_internal() already puts back _rev / _fieldLabel. The AI keeps the element
#    by sending the marker unchanged and deletes it by leaving it out; it can never
#    edit it -- anything else written into a marker is ignored. A hash the stored
#    config no longer holds (the element was edited in the designer since the read)
#    is refused, never guessed.
#
# 2. PARTIAL OPS. record_layout.section.save, page.section.save, page.widget.save:
#    ONE element by id instead of the whole page / card (card 857 = 160k chars to read
#    and 57 KB to send back for one new section). They are an ISSUER'S SHORTHAND, not
#    new routes: at propose time expand() splices the element into the stored config
#    (as the read path serves it) and turns the op into the whole-config kind it
#    abbreviates, with the stored revision pinned. Everything downstream -- the
#    allowlist on both sides of the mirror, the executors in the panel and in the
#    connector, the 409 on a stale revision, the inverse and edablo_undo -- is the
#    page.save / record_layout.save machinery, unchanged. That is why this shape was
#    chosen over a generic JSON Patch (config.patch): a patch addresses by INDEX
#    ($.layouts[0].sections[6]) and an index silently means a different element after
#    the designer reorders sections; an id does not. And validation covers only the
#    changed element (`target.partial.path`): an untouched widget elsewhere on the card
#    is not this proposal's doing (T2164 / T2225 had the same complaint per error kind).

import copy
import hashlib
import json
import re

from fastapi import HTTPException

from . import builder_schema

MARK = "$preserved"
_MARK_KEYS = ("type", "id", "i", "viewId")
_TOK = re.compile(r"\.([^.\[\]:]+)|\[(\d+)\]")

# partial kind -> (whole-config kind it abbreviates, structure kind, method, endpoint)
PARTIAL_KINDS = {
    "record_layout.section.save": ("record_layout.save", "record_layout", "PUT",
                                   "/api/record-layouts/{table_id}"),
    "page.section.save": ("page.save", "page", "POST", "/api/page-config/{page_id}"),
    "page.widget.save": ("page.save", "page", "POST", "/api/page-config/{page_id}"),
    # T2228: ONE view of a page (views[], the ?view= tab) -- add, replace or remove.
    "page.view.save": ("page.save", "page", "POST", "/api/page-config/{page_id}"),
}


class PartialError(ValueError):
    """A partial op or a fragment read that cannot be resolved against the stored config."""


def _hash(node):
    raw = json.dumps(node, sort_keys=True, ensure_ascii=False, separators=(",", ":"))
    return hashlib.sha256(raw.encode("utf-8")).hexdigest()[:16]


def _err_path(err):
    """'$.a.b[0].c: message' -> '$.a.b[0].c' (None for a message with no path)."""
    p = str(err).split(": ", 1)[0].strip()
    return p if p.startswith("$") else None


def _tokens(path):
    """'$.a.b[0]' -> ['a', 'b', 0]; None when the path does not parse back exactly."""
    body, toks, pos = path[1:], [], 0
    for m in _TOK.finditer(body):
        if m.start() != pos:
            return None
        toks.append(m.group(1) if m.group(1) is not None else int(m.group(2)))
        pos = m.end()
    return toks if pos == len(body) else None


def _path_of(toks):
    return "$" + "".join("[%d]" % t if isinstance(t, int) else "." + t for t in toks)


def _get(node, toks):
    for t in toks:
        if isinstance(t, int) and isinstance(node, list) and t < len(node):
            node = node[t]
        elif isinstance(t, str) and isinstance(node, dict) and t in node:
            node = node[t]
        else:
            return None
    return node


def _set(node, toks, value):
    parent = _get(node, toks[:-1])
    parent[toks[-1]] = value


def _element_toks(root, toks):
    """The deepest ELEMENT at or above `toks`: a dict that is a list item, or a dict
    with a `type` under an id-keyed map (record widgets). None when only the root
    encloses the error -- that stays blocking, there is nothing smaller to freeze."""
    best, node = None, root
    for n, t in enumerate(toks):
        parent, node = node, _get(node, [t])
        if node is None:
            break
        if isinstance(node, dict) and (isinstance(parent, list) or "type" in node):
            best = toks[:n + 1]
    return best


def under(err, path):
    """Does error `err` concern the node at `path` (or something inside it)?"""
    p = _err_path(err)
    return p is not None and (p == path or p.startswith(path + ".") or p.startswith(path + "["))


def marker_paths(value, path="$"):
    out = []
    if isinstance(value, dict):
        if MARK in value:
            return [path]
        for k, v in value.items():
            out.extend(marker_paths(v, "%s.%s" % (path, k)))
    elif isinstance(value, list):
        for i, v in enumerate(value):
            out.extend(marker_paths(v, "%s[%d]" % (path, i)))
    return out


def no_markers(op):
    """422 when an op with nothing stored behind it carries a $preserved marker: there
    is no element to put in its place."""
    paths = marker_paths(op.get("payload"))
    if paths:
        raise HTTPException(422, {"error": "proposal_rejected", "applied": 0, "reasons": [
            "%s: %s is a $preserved marker, but there is no stored config it could come from -- "
            "write the element out" % (op["kind"], p) for p in paths[:10]]})


def validate_strict(kind, value, catalog=None):
    """builder_schema.validate_strict, minus what lies inside a $preserved marker --
    the marker stands for a stored element the write restores whole."""
    res = builder_schema.validate_strict(kind, value, catalog)
    marks = marker_paths(value)
    if not marks:
        return res
    errs = [e for e in res.get("errors") or [] if not any(under(e, m) for m in marks)]
    return {"ok": not errs, "errors": errs}


def project(kind, stored):
    """builder_schema.project() plus preserved markers: {config, removed, blocking,
    preserved: [{path, hash, type, reason}]}. `blocking` is what is left after
    freezing -- an error no element encloses (it sits on the config's root)."""
    out = builder_schema.project(kind, stored)
    cfg, preserved, frozen = out["config"], [], set()
    for err in out["blocking"]:
        p = _err_path(err)
        toks = _tokens(p) if p else None
        el = _element_toks(cfg, toks) if toks else None
        if not el:
            continue
        ep = _path_of(el)
        if any(under(ep, f) for f in frozen):
            continue   # already inside a frozen element
        orig = _get(stored, el)
        if not isinstance(orig, dict):
            continue
        h = _hash(orig)
        mark = {MARK: h}
        mark.update({k: orig[k] for k in _MARK_KEYS if isinstance(orig.get(k), (str, int))})
        _set(cfg, el, mark)
        frozen.add(ep)
        preserved.append({"path": ep, "hash": h, "type": orig.get("type"),
                          "reason": err[len(p) + 2:] if p else err})
    if preserved:
        out["blocking"] = validate_strict(kind, cfg).get("errors") or []
        out["config"] = cfg
    out["preserved"] = preserved
    return out


# a marker may repeat the element it names this often beyond the times the config holds it
_SPARE_COPIES = 2


def _index(stored, times=None):
    """{hash: node} for every dict in the stored config (a marker may name any);
    `times` (a dict) receives how often each one occurs."""
    idx = {}

    def walk(v):
        if isinstance(v, dict):
            h = _hash(v)
            idx.setdefault(h, v)
            if times is not None:
                times[h] = times.get(h, 0) + 1
            for c in v.values():
                walk(c)
        elif isinstance(v, list):
            for c in v:
                walk(c)
    walk(stored)
    return idx


def restore(payload, stored):
    """Replace every $preserved marker in `payload` with the stored element it names.
    Returns (new payload, [hash, ...] not found). Neither argument is modified.
    A marker repeated far more often than its element occurs counts as not found."""
    idx, missing, times = None, [], {}

    def walk(v):
        nonlocal idx
        if isinstance(v, dict):
            if MARK in v:
                if idx is None:
                    idx = _index(stored if isinstance(stored, (dict, list)) else {}, times)
                    for k in times:
                        times[k] += _SPARE_COPIES
                h = str(v.get(MARK))
                if times.get(h, 0) <= 0:
                    missing.append(h)
                    return v
                times[h] -= 1
                return copy.deepcopy(idx[h])
            return {k: walk(c) for k, c in v.items()}
        if isinstance(v, list):
            return [walk(c) for c in v]
        return v
    return walk(payload), missing


# ---- one element of a page / record card ---------------------------------------

def _items(node, key):
    """node[key] when it is a list, else [] -- a payload is walked here before validation."""
    v = node.get(key) if isinstance(node, dict) else None
    return v if isinstance(v, list) else []


def _not_lists(skind, cfg):
    """Paths in `cfg` that must hold a list and hold something else (T2570). Such a config
    cannot take a partial op; it is refused with these paths instead of failing (500)."""
    outer, out = "views" if skind == "page" else "layouts", []

    def look(node, key, path):
        if node.get(key) is not None and not isinstance(node[key], list):
            out.append("%s.%s" % (path, key))
    if not isinstance(cfg, dict):
        return ["$"]
    look(cfg, outer, "$")
    for i, holder in enumerate(_items(cfg, outer)):
        if not isinstance(holder, dict):
            continue
        look(holder, "sections", "$.%s[%d]" % (outer, i))
        for j, sec in enumerate(_items(holder, "sections")):
            if skind == "page" and isinstance(sec, dict) and isinstance(sec.get("body"), dict):
                look(sec["body"], "layout", "$.%s[%d].sections[%d].body" % (outer, i, j))
    return out


def _sections(skind, cfg):
    """[(toks, section)] of a page (views[].sections[]) or a card (layouts[].sections[])."""
    outer = "views" if skind == "page" else "layouts"
    out = []
    for i, holder in enumerate(_items(cfg, outer)):
        for j, sec in enumerate(_items(holder, "sections")):
            if isinstance(sec, dict):
                out.append(([outer, i, "sections", j], sec))
    return out


def _widgets(cfg):
    """[(toks, widget)] of a page's composer layouts."""
    out = []
    for toks, sec in _sections("page", cfg):
        for k, w in enumerate(_items(sec.get("body"), "layout")):
            if isinstance(w, dict):
                out.append((toks + ["body", "layout", k], w))
    return out


def _wid(w):
    return str(w.get("id") or w.get("i") or "")


def _views(cfg):
    """T2228: [(toks, view)] of a page's views[]."""
    return [(["views", i], v) for i, v in enumerate(_items(cfg, "views")) if isinstance(v, dict)]


def find(skind, cfg, section=None, widget=None, view=None):
    """(path, element) of one section / page widget / page view by id, or raises PartialError."""
    if view:
        if skind != "page":
            raise PartialError("view= names a view of a page")
        hits = [(t, v) for t, v in _views(cfg) if str(v.get("id") or "") == str(view)]
        what = "view %r" % view
    elif widget:
        if skind != "page":
            raise PartialError("widget= reads a page widget; on a record card read its section")
        hits = [(t, w) for t, w in _widgets(cfg) if _wid(w) == str(widget)]
        what = "widget %r" % widget
    else:
        hits = [(t, s) for t, s in _sections(skind, cfg) if str(s.get("id") or "") == str(section)]
        what = "section %r" % section
    if not hits:
        raise PartialError("%s is not in this config" % what)
    if len(hits) > 1:
        raise PartialError("%s occurs %d times in this config -- read the whole config" % (what, len(hits)))
    return _path_of(hits[0][0]), hits[0][1]


def _own_list(node, key):
    if node.get(key) is None:
        node[key] = []
    return node[key]


def _holder_list(skind, cfg, target, kind):
    """Where a NEW element goes: the sections[] (or composer layout[]) it is added to."""
    if kind == "page.widget.save":
        sid = target.get("sectionId")
        if not sid:
            raise PartialError("a new widget needs target.sectionId (the section it goes into)")
        _p, sec = find("page", cfg, section=sid)
        if sec.get("body") is None:
            sec["body"] = {"kind": "composer"}
        if not isinstance(sec["body"], dict):
            raise PartialError("section %r has a body that is not an object" % sid)
        return _own_list(sec["body"], "layout")
    outer = "views" if skind == "page" else "layouts"
    holders = [h for h in _items(cfg, outer) if isinstance(h, dict)]
    want = target.get("layoutId" if skind == "record_layout" else "viewId")
    if want:
        holders = [h for h in holders if str(h.get("layoutId" if skind == "record_layout" else "id")) == str(want)]
    if not holders:
        raise PartialError("no %s to add the section to%s" % (outer[:-1], " (%r)" % want if want else ""))
    return _own_list(holders[0], "sections")


def splice(kind, cfg, target, payload):
    """Put ONE element into `cfg` (projected, a copy is made): replace the element with
    the same id, or -- when there is none -- insert it after target.after (an id of a
    sibling) or at the end. target.remove = true removes it instead. Returns
    (new config, path of the element or of where it was, the element id)."""
    _whole, skind, _m, _e = PARTIAL_KINDS[kind]
    bad = _not_lists(skind, cfg)
    if bad:
        raise PartialError("%s must be a list" % ", ".join(bad[:5]))
    cfg = copy.deepcopy(cfg)
    if kind == "page.view.save":   # T2228
        return _splice_view(cfg, target, payload)
    is_widget = kind == "page.widget.save"
    key = "widgetId" if is_widget else "sectionId"
    own = (payload.get("id") or payload.get("i")) if isinstance(payload, dict) else None
    eid = str(target.get(key) or own or "").strip()
    if not eid:
        raise PartialError("target.%s is missing" % key)
    remove = bool(target.get("remove"))
    if not remove:
        if not isinstance(payload, dict):
            raise PartialError("payload must be the %s object" % ("widget" if is_widget else "section"))
        if str(payload.get("id") or payload.get("i") or eid) != eid:
            raise PartialError("payload.id %r differs from target.%s %r"
                               % (payload.get("id") or payload.get("i"), key, eid))
        payload = dict(payload)
        if not (is_widget and "i" in payload):
            payload.setdefault("id", eid)
    try:
        path, _old = find(skind, cfg, widget=eid) if is_widget else find(skind, cfg, section=eid)
    except PartialError as e:
        if "occurs" in str(e):
            raise
        path = None
    if path:
        toks = _tokens(path)
        if remove:
            parent = _get(cfg, toks[:-1])
            del parent[toks[-1]]
            return cfg, None, eid   # nothing left to validate
        _set(cfg, toks, payload)
        return cfg, path, eid
    if remove:
        raise PartialError("%s %r is not in this config -- nothing to remove"
                           % ("widget" if is_widget else "section", eid))
    lst = _holder_list(skind, cfg, target, kind)
    at = len(lst)
    after = str(target.get("after") or "").strip()
    if after:
        ids = [(_wid(x) if is_widget else str(x.get("id") or "")) if isinstance(x, dict) else "" for x in lst]
        if after not in ids:
            raise PartialError("target.after %r is not a %s here" % (after, "widget" if is_widget else "section"))
        at = ids.index(after) + 1
    lst.insert(at, payload)
    path, _el = find(skind, cfg, widget=eid) if is_widget else find(skind, cfg, section=eid)
    return cfg, path, eid


# ---- several elements of ONE page / card in one proposal (T2570) ----------------

def locate(kind, cfg, eid):
    """(path, element) of the element a partial op of `kind` names, or (None, None)."""
    skind = PARTIAL_KINDS[kind][1]
    arg = {"page.widget.save": "widget", "page.view.save": "view"}.get(kind, "section")
    try:
        return find(skind, cfg or {}, **{arg: eid})
    except PartialError as e:
        if "occurs" in str(e):
            raise
        return None, None


def parts_of(target):
    """The elements an expanded op changes: [{kind, id, path, remove}], [] for a whole one.
    One element is stored as target.partial, several as target.partials."""
    if not isinstance(target, dict):
        return []
    if isinstance(target.get("partial"), dict):
        return [target["partial"]]
    many = target.get("partials")
    return [p for p in many if isinstance(p, dict)] if isinstance(many, list) else []


def _keeps_earlier(prev, before, after, kind, eid):
    """Is what the earlier step `prev` made still there once the element (kind, eid) was
    spliced in? A step INSIDE the earlier element may change it further (a section,
    then a widget of that section); anything else must leave it exactly as it was."""
    _path, now = locate(prev["kind"], after, prev["id"])
    if prev["remove"]:
        return now is None
    if now is None:
        return False
    if now == prev["el"]:
        return True
    for cfg in (after, before):          # `before`: where a removed element was
        inner, outer = locate(kind, cfg, eid)[0], locate(prev["kind"], cfg, prev["id"])[0]
        if inner and outer and inner != outer and under(inner, outer):
            prev["el"] = now
            return True
    return False


def splice_all(cfg, steps):
    """T2570: every step ([(kind, target, payload, where)]) put into `cfg` one after
    another, so the elements of one page / card become ONE write. Each step is spliced
    into the result of the ones before it. A step that would erase an earlier one is
    refused, never resolved silently. Returns (cfg, parts for the target, reasons)."""
    done, reasons = [], []
    for kind, target, payload, where in steps:
        try:
            new, _path, eid = splice(kind, cfg, target, payload)
            remove = bool(target.get("remove"))
            twin = next((d for d in done if (d["kind"], d["id"]) == (kind, eid)), None)
            if twin and not (twin["remove"] and not remove):   # remove + put back = a move
                raise PartialError("%r is already changed by an earlier step (%s) -- send each element "
                                   "once, with all its changes" % (eid, twin["where"]))
            rest = [d for d in done if d is not twin]
            lost = next((d for d in rest if not _keeps_earlier(d, cfg, new, kind, eid)), None)
            if lost:
                raise PartialError("this would erase what %s changes (%r) -- put both changes into one "
                                   "element" % (lost["where"], lost["id"]))
            done = rest + [{"kind": kind, "id": eid, "remove": remove, "where": where,
                            "el": None if remove else copy.deepcopy(locate(kind, new, eid)[1])}]
            cfg = new
        except PartialError as e:
            reasons.append("%s: %s" % (where, e))
    # Paths last: a later step may have moved an element.
    parts = [{"kind": d["kind"], "id": d["id"], "remove": d["remove"],
              "path": None if d["remove"] else locate(d["kind"], cfg, d["id"])[0]} for d in done]
    return cfg, parts, reasons


def _splice_view(cfg, target, payload):
    """T2228: page.view.save -- the same contract as splice() for ONE entry of views[]
    (target.viewId; after = a sibling view id; remove = true). The last view is not
    removed: a page with no view renders nothing -- that is page.delete."""
    own = payload.get("id") if isinstance(payload, dict) else None
    vid = str(target.get("viewId") or own or "").strip()
    if not vid:
        raise PartialError("target.viewId is missing")
    views = _own_list(cfg, "views")
    try:
        path, _old = find("page", cfg, view=vid)
    except PartialError as e:
        if "occurs" in str(e):
            raise
        path = None
    if target.get("remove"):
        if not path:
            raise PartialError("view %r is not in this config -- nothing to remove" % vid)
        if len(_views(cfg)) <= 1:
            raise PartialError("view %r is the page's only view -- delete the page instead (page.delete)" % vid)
        del views[_tokens(path)[-1]]
        return cfg, None, vid
    if not isinstance(payload, dict):
        raise PartialError("payload must be the view object")
    if str(payload.get("id") or vid) != vid:
        raise PartialError("payload.id %r differs from target.viewId %r" % (payload.get("id"), vid))
    payload = dict(payload, id=vid)
    if path:
        _set(cfg, _tokens(path), payload)
        return cfg, path, vid
    at, after = len(views), str(target.get("after") or "").strip()
    if after:
        ids = [str(v.get("id") or "") if isinstance(v, dict) else "" for v in views]
        if after not in ids:
            raise PartialError("target.after %r is not a view here" % after)
        at = ids.index(after) + 1
    views.insert(at, payload)
    path, _el = find("page", cfg, view=vid)
    return cfg, path, vid
