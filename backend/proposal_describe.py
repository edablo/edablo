# SPDX-License-Identifier: AGPL-3.0-or-later
# backend/proposal_describe.py -- T2248: what a proposal DOES, in plain sentences,
# built by the server from the ops alone (no AI call).
#
# the maintainer 2026-11-20, on prp_1c7f563ddbea: the review page showed the JSON ops and he
# could not tell what was being proposed. The sentences used to be composed twice --
# a terse `will` list here for the chat, a richer one in the browser
# (utils/proposalSummary.js) -- and neither could say WHAT changes inside a page or a
# record card, because that needs the config as it was BEFORE, which only the server
# has, and only at propose time (after Apply the draft IS the proposal).
#
# So there are two moments:
#   gather()  at PROPOSE time: the facts a sentence needs and that cannot be read
#             later -- the before/after difference of a page, card or menu, the label
#             of a record, the options a field had -- plus a snapshot of every name.
#             Stored with the proposal (panel.ai_proposals.description).
#   render()  at READ time: the sentence, from the op + its stored facts, with names
#             read LIVE (a table renamed since still reads right) and the snapshot as
#             the fallback (a field deleted since still has its name). Never a bare id.
# The connector gets the same sentences (`will` of edablo_propose, `description` on
# the read of a proposal), so the chat and the review page cannot disagree.
#
# EVERY kind in proposal.KINDS has an entry in DESCRIBERS (pinned by
# test_proposal_describe.py); a kind that has none is said as "<kind> on <target>" --
# the description is never shorter than the proposal.
#
# Pure: names come through a small object (LiveNames here, a fake in the test).

from . import ai_backup, proposal_access, proposal_comments, proposal_field_access, proposal_row_many, proposal_row_move, proposal_visibility
from .builder_partial import parts_of   # T2570
from .select_options_plan import plan as option_plan   # T2302

MAX_DETAILS = 12
_TYPE_WORDS = {
    "text": "text", "long_text": "long text", "number": "number", "boolean": "checkbox",
    "date": "date", "single_select": "single select", "multiple_select": "multiple select",
    "link_row": "link", "file": "file", "formula": "formula", "lookup": "lookup",
    "rollup": "rollup", "count": "count", "email": "email", "url": "URL",
    "phone_number": "phone", "rating": "rating", "duration": "duration",
    "autonumber": "auto number", "created_on": "created on", "last_modified": "last modified",
}
_WIDGET_WORDS = {"data": "table", "linked": "linked list", "stat": "stat tile", "tabs": "tabs",
                 "history": "history", "comments": "comments", "signature": "signature",
                 "text": "text", "section_header": "header", "chart": "chart", "image": "image"}
GONE_TABLE = "a table that is no longer available"
GONE_FIELD = "a field that is no longer available"


def q(s):
    return '"%s"' % str(s)


def type_word(t):
    t = str(t or "")
    return _TYPE_WORDS.get(t, t.replace("_", " ") or "field")


def _tid(t):
    v = t.get("tableId", t.get("table_id"))
    return str(v) if v not in (None, "") else ""


def _fid(v):
    return str(v).replace("field_", "") if v not in (None, "") else ""


def _cut(s, n=80):
    s = str(s)
    return s if len(s) <= n else s[:n - 1] + "…"


def show_value(v):
    """A cell value as a person reads it."""
    if v is None or v == "" or v == []:
        return "(empty)"
    if isinstance(v, bool):
        return "yes" if v else "no"
    if isinstance(v, str) and v.startswith("$row:"):   # T2519: a record an earlier step creates
        return "the new record %s" % q(_cut(v[5:]))
    if isinstance(v, list):
        return ", ".join(show_value(x) for x in v[:8]) + (" …" if len(v) > 8 else "")
    if isinstance(v, dict):
        for k in ("value", "visible_name", "name", "label", "title"):   # a file's `name` is its stored name
            if v.get(k) not in (None, ""):
                return q(_cut(v[k]))
        return "(a value)"
    return q(_cut(v))


# ── menu (moved from router_ai_builder, T2247) ───────────────────────────────

def _menu_index(cfg):
    """{sections: [(id,label)], subs: {id: (label, section_id)}} of a stored menu.
    The STORED shape keeps entries under `subs`; `subsections` is what /api/menu
    serves -- read both. System sections are not the proposal's to change."""
    secs, subs, order = [], {}, {}
    for sec in (cfg or {}).get("sections") or []:
        if not isinstance(sec, dict) or sec.get("system"):
            continue
        sid = str(sec.get("id"))
        secs.append((sid, sec.get("label") or sid))
        kids = sec.get("subs") if isinstance(sec.get("subs"), list) else sec.get("subsections")
        order[sid] = []
        for sub in kids or []:
            if isinstance(sub, dict) and sub.get("id") is not None:
                subs[str(sub["id"])] = (sub.get("label") or str(sub["id"]), sid)
                order[sid].append(str(sub["id"]))
    return secs, subs, order


def menu_changes(before, after):
    """The menu change against `before`, as a list of phrases (T2103): added /
    removed / renamed / moved entries and sections, else 'order changed' / 'no changes'."""
    bs, bsub, bord = _menu_index(before)
    as_, asub, aord = _menu_index(after)
    blab, alab = dict(bs), dict(as_)
    out = []
    for sid, lab in as_:
        if sid not in blab:
            out.append('new section "%s"' % lab)
        elif blab[sid] != lab:
            out.append('section "%s" renamed to "%s"' % (blab[sid], lab))
    for sid, lab in bs:
        if sid not in alab:
            out.append('section "%s" removed' % lab)
    for eid, (lab, sec) in asub.items():
        if eid not in bsub:
            out.append('entry "%s" added in section "%s"' % (lab, alab.get(sec, sec)))
            continue
        old, osec = bsub[eid]
        if old != lab:
            out.append('entry "%s" renamed to "%s"' % (old, lab))
        if osec != sec:
            out.append('entry "%s" moved from section "%s" to "%s"'
                       % (lab, blab.get(osec, osec), alab.get(sec, sec)))
    for eid, (lab, sec) in bsub.items():
        if eid not in asub:
            out.append('entry "%s" removed from section "%s"' % (lab, blab.get(sec, sec)))
    if not out:
        same_secs = [i for i, _ in bs] == [i for i, _ in as_]
        same_subs = all(bord.get(k) == aord.get(k) for k in bord)
        out.append("order changed" if not (same_secs and same_subs) else "no changes")
    return out


# ── the difference between two page / record-card configs ────────────────────

def _part(wid, w):
    cfg = w.get("config") if isinstance(w.get("config"), dict) else {}
    views = w.get("views") if isinstance(w.get("views"), list) else []
    v0 = views[0] if views and isinstance(views[0], dict) else {}
    shared = w.get("shared") if isinstance(w.get("shared"), dict) else {}
    stat = cfg.get("stat") if isinstance(cfg.get("stat"), dict) else {}
    out = {"id": str(wid), "type": str(w.get("type") or "widget"),
           "title": str(cfg.get("title") or cfg.get("label") or stat.get("title") or v0.get("name") or "").strip()}
    if cfg.get("fieldId") not in (None, ""):
        out["fieldId"] = _fid(cfg["fieldId"])
    if shared.get("tableId", cfg.get("tableId")) not in (None, ""):
        out["tableId"] = str(shared.get("tableId", cfg.get("tableId")))
    if v0.get("type"):
        out["view"] = str(v0["type"])
    return out


def _parts(sec):
    """{id: (part, raw)} of one section: a record card keeps its widgets in a map
    (body.widgets), a page in a list (body.layout) or as a single body.widget."""
    body = sec.get("body") if isinstance(sec.get("body"), dict) else {}
    out = {}
    if isinstance(body.get("widgets"), dict):
        items = list(body["widgets"].items())
    else:
        lst = body.get("layout") if isinstance(body.get("layout"), list) else ([body["widget"]] if isinstance(body.get("widget"), dict) else [])
        items = [(w.get("id") or w.get("i") or "w%d" % i, w) for i, w in enumerate(lst) if isinstance(w, dict)]
    for wid, w in items:
        if isinstance(w, dict):
            out[str(wid)] = (_part(wid, w), w)
    return out


def _sec_title(sec):
    head = sec.get("header") if isinstance(sec.get("header"), dict) else {}
    return str(head.get("title") or sec.get("title") or sec.get("label") or "").strip()


def _holders(skind, cfg):
    """[(holder_id, holder_label, [sections])]: the views of a page, the layouts of a card."""
    key, idk, labk = ("views", "id", "label") if skind == "page" else ("layouts", "layoutId", "name")
    out = []
    for h in (cfg or {}).get(key) or []:
        if isinstance(h, dict):
            out.append((str(h.get(idk) or ""), str(h.get(labk) or "").strip(),
                        [s for s in h.get("sections") or [] if isinstance(s, dict)]))
    return out


def config_diff(skind, before, after, partial=()):
    """What differs between two configs of a page ('page') or a record card
    ('record_layout'), section by section:
      {"multi": bool, "holders": [{id, label, state}],
       "sections": [{id, title, holder, state: added|removed|changed, was?, added: [part],
                     removed: [part], changed: [part], other: bool}]}
    part = {id, type, title, fieldId?, tableId?, view?}. `partial` (the elements of
    a partial op, builder_partial.parts_of) narrows the answer to them: whatever else
    differs between the two is not this op's doing."""
    b_h, a_h = _holders(skind, before), _holders(skind, after)
    out = {"multi": len(a_h) > 1, "holders": [], "sections": [],
           "holderWord": "view" if skind == "page" else "layout"}
    b_ids, a_ids = {h[0] for h in b_h}, {h[0] for h in a_h}
    for hid, lab, _ in a_h:
        if hid not in b_ids and before is not None:
            out["holders"].append({"id": hid, "label": lab, "state": "added"})
    for hid, lab, _ in b_h:
        if hid not in a_ids:
            out["holders"].append({"id": hid, "label": lab, "state": "removed"})
    b_secs = {(hid, str(s.get("id"))): (lab, s) for hid, lab, secs in b_h for s in secs}
    a_secs = {(hid, str(s.get("id"))): (lab, s) for hid, lab, secs in a_h for s in secs}
    for key, (lab, sec) in a_secs.items():
        new = {i: p for i, p in _parts(sec).items()}
        entry = {"id": key[1], "holderId": key[0], "holder": lab, "title": _sec_title(sec),
                 "added": [], "removed": [], "changed": [], "other": False}
        if key not in b_secs:
            entry.update(state="added", added=[p for p, _ in new.values()])
        else:
            old_sec = b_secs[key][1]
            old = _parts(old_sec)
            entry["added"] = [p for i, (p, _) in new.items() if i not in old]
            entry["removed"] = [p for i, (p, _) in old.items() if i not in new]
            entry["changed"] = [p for i, (p, raw) in new.items() if i in old and old[i][1] != raw]
            if _sec_title(old_sec) != entry["title"]:
                entry["was"] = _sec_title(old_sec)
            rest = lambda s: {k: v for k, v in s.items() if k != "body"}   # noqa: E731
            entry["other"] = rest(old_sec) != rest(sec) and "was" not in entry
            if not (entry["added"] or entry["removed"] or entry["changed"] or entry["other"] or "was" in entry):
                continue
            entry["state"] = "changed"
        out["sections"].append(entry)
    for key, (lab, sec) in b_secs.items():
        if key not in a_secs:
            out["sections"].append({"id": key[1], "holderId": key[0], "holder": lab, "title": _sec_title(sec),
                                    "state": "removed", "added": [], "changed": [], "other": False,
                                    "removed": [p for p, _ in _parts(sec).values()]})
    return _narrow_all(out, partial) if partial else out


def _narrow_all(diff, parts):
    """T2570: the union of what each element of one write changes, in page order."""
    cuts = [_narrow(dict(diff), p) for p in parts]
    out = dict(diff, holders=[h for h in diff["holders"] if any(h in c["holders"] for c in cuts)], sections=[])
    for sec in diff["sections"]:
        mine = [s for c in cuts for s in c["sections"] if (s["holderId"], s["id"]) == (sec["holderId"], sec["id"])]
        if not mine:
            continue
        if sec in mine:                      # the section itself was sent: all of it
            out["sections"].append(sec)
            continue
        out["sections"].append(dict(mine[0], **{k: [p for p in sec[k] if any(p in m[k] for m in mine)]
                                                for k in ("added", "removed", "changed")}))
    return out


def _narrow(diff, partial):
    kind, pid = str(partial.get("kind") or ""), str(partial.get("id") or "")
    if kind.endswith("section.save"):
        diff["sections"] = [s for s in diff["sections"] if s["id"] == pid]
        diff["holders"] = []
    elif kind.endswith("widget.save"):
        keep = []
        for s in diff["sections"]:
            hit = {k: [p for p in s[k] if p["id"] == pid] for k in ("added", "removed", "changed")}
            if any(hit.values()):
                keep.append(dict(s, state="changed" if s["state"] != "removed" else "removed", other=False, **hit))
        diff["sections"], diff["holders"] = keep, []
    elif kind.endswith("view.save"):
        diff["holders"] = [h for h in diff["holders"] if h["id"] == pid]
        diff["sections"] = [s for s in diff["sections"] if s["holderId"] == pid]
    return diff


# ── names ───────────────────────────────────────────────────────────────────

class LiveNames:
    """Names read NOW, for the caller: a table or field the caller may not see has
    no name here (the sentence then uses the snapshot taken at propose time)."""

    def __init__(self, current):
        from .proposal import LiveContext
        self.current = current
        self.ctx = LiveContext(current)
        self._menu = None

    def table(self, tid):
        from .ai_common import _fetch_schema
        try:
            if self.ctx.visible_fields(int(tid)) is None:
                return None
            name = _fetch_schema(int(tid))[0]
        except Exception:
            from .observability.swallow import swallowed
            return swallowed("proposal_describe.table", None, table=tid)
        return None if not name or str(name).startswith("table ") else str(name)

    def table_access(self, op):   # T2562
        return proposal_access.facts(self.current.get("tenant_id"), op)

    def role_labels(self):
        from .roles_pool import active_slots
        from .tenant_settings import load_tenant_roles
        cfg = load_tenant_roles(self.current.get("tenant_id"))
        return {r: (cfg.get(r) or {}).get("label") or r for r in active_slots(cfg)}

    def field_access(self, op):
        return proposal_field_access.facts(self.current.get("tenant_id"), op)

    def field(self, tid, fid):
        """{"name", "type"} of a field, or None."""
        try:
            f = (self.ctx.visible_fields(int(tid)) or {}).get(int(_fid(fid)))
        except Exception:
            from .observability.swallow import swallowed
            return swallowed("proposal_describe.field", None, table=tid, field=fid)
        if not f:
            return None
        return {"name": str(f.get("title") or f.get("name") or ""), "type": f.get("br_type") or f.get("type") or f.get("uidt")}

    def options(self, tid, fid):
        """The select options a field has NOW (values), or None."""
        d = self.ctx.field_def(int(tid), _fid(fid)) or {}
        opts = d.get("select_options")
        return [str(o.get("value")) for o in opts if isinstance(o, dict)] if isinstance(opts, list) else None

    def option_list(self, tid, fid):
        """T2302: the same options with their ids, or None."""
        opts = (self.ctx.field_def(int(tid), _fid(fid)) or {}).get("select_options")
        return opts if isinstance(opts, list) else None

    def field_type(self, tid, fid):
        return (self.ctx.field_def(int(tid), _fid(fid)) or {}).get("type")

    def page(self, page_id):
        """The page's label: its DRAFT menu entry, else the first view of its config."""
        if self._menu is None:
            import os
            from .atomic_json import read_json_or_empty
            from .tenant_paths import NS_DRAFT, sidebar_config_dir
            path = os.path.join(sidebar_config_dir(self.current.get("tenant_id"), NS_DRAFT), "full_config.json")
            self._menu = _menu_index(read_json_or_empty(path) if os.path.exists(path) else {})[1]
        hit = self._menu.get(str(page_id))
        if hit:
            return hit[0]
        # T2260: a page that exists but has no menu entry is UNLISTED (""), not
        # "View 1" -- its first view's label names a tab, not the page (the maintainer, Q2
        # of T2248). None = no such page at all; then the snapshot may know it.
        return "" if self.ctx.stored_page(page_id) else None


def _safe(fn, *a):
    try:
        return fn(*a)
    except Exception:
        from .observability.swallow import swallowed
        return swallowed("proposal_describe.names", None)


class _N:
    """Live names first, the propose-time snapshot second, a plain phrase last."""

    def __init__(self, names, facts):
        self.names, self.snap = names, (facts.get("names") or {})

    def table(self, tid):
        n = (_safe(self.names.table, tid) if self.names and tid else None) or self.snap.get("t:%s" % tid)
        return q(n) if n else GONE_TABLE

    def field_name(self, tid, fid):
        f = _safe(self.names.field, tid, fid) if self.names and tid and fid else None
        return (f or {}).get("name") or self.snap.get("f:%s:%s" % (tid, _fid(fid)))

    def field(self, tid, fid):
        n = self.field_name(tid, fid)
        return q(n) if n else GONE_FIELD

    def page_title(self, pid, payload=None):
        """The page's menu name, or None for a page without one (T2260). A live
        "" (the page exists, nothing in the menu) beats an older snapshot."""
        live = _safe(self.names.page, pid) if self.names and pid else None
        n = live or self.snap.get("pm:%s" % pid) or (None if live == "" else self.snap.get("p:%s" % pid))
        if not n and isinstance(payload, dict):
            n = payload.get("title")
        return str(n) if n else None

    def page(self, pid, payload=None):
        """'page "X"', or 'an unlisted page' (the maintainer's wording, T2260)."""
        n = self.page_title(pid, payload)
        return 'page %s' % q(n) if n else UNLISTED


UNLISTED = "an unlisted page"


def _cap(text):
    return text[:1].upper() + text[1:]


def _new_page(n, pid, payload):
    title = n.page_title(pid, payload)
    return "New page %s" % q(title) if title else "New unlisted page"


# ── sentences ────────────────────────────────────────────────────────────────

def _part_text(part, n, tid):
    """One widget of a section, as words. ('field', '"Voltage"') for a plain field."""
    t = part.get("type")
    if t == "field" and part.get("fieldId"):
        return "field", n.field(tid, part["fieldId"])
    word = _WIDGET_WORDS.get(t, str(t or "widget").replace("_", " "))
    if t == "data":
        word = str(part.get("view") or "table").replace("_", " ")
    text = word + (" " + q(part["title"]) if part.get("title") else "")
    if part.get("fieldId") and tid:
        text += " on " + n.field(tid, part["fieldId"])
    elif part.get("tableId"):
        text += " of " + n.table(part["tableId"])
    return "other", text


def _parts_text(parts, n, tid):
    fields = [x for kind, x in (_part_text(p, n, tid) for p in parts) if kind == "field"]
    others = [x for kind, x in (_part_text(p, n, tid) for p in parts) if kind != "field"]
    bits = []
    if fields:
        bits.append(("field " if len(fields) == 1 else "fields ") + ", ".join(fields))
    bits.extend(others)
    return ", ".join(bits)


def _section_phrases(diff, n, tid):
    out = []
    for h in diff.get("holders") or []:
        what = diff.get("holderWord") or "view"
        out.append(("new %s %s" if h["state"] == "added" else "removes %s %s") % (what, q(h["label"] or "(untitled)")))
    for s in diff.get("sections") or []:
        name = q(s["title"]) if s.get("title") else "(untitled)"
        where = " in %s" % q(s["holder"]) if diff.get("multi") and s.get("holder") else ""
        if s["state"] == "added":
            got = _parts_text(s["added"], n, tid)
            out.append("new section %s%s%s" % (name, where, " with " + got if got else " (empty)"))
        elif s["state"] == "removed":
            got = _parts_text(s["removed"], n, tid)
            out.append("removes section %s%s%s" % (name, where, " (with " + got + ")" if got else ""))
        else:
            bits = []
            if s.get("was") is not None:
                bits.append("renamed from %s" % (q(s["was"]) if s["was"] else "(untitled)"))
            for key, verb in (("added", "adds"), ("removed", "removes"), ("changed", "changes")):
                got = _parts_text(s.get(key) or [], n, tid)
                if got:
                    bits.append("%s %s" % (verb, got))
            if not bits:
                bits.append("its settings change")
            out.append("section %s%s: %s" % (name, where, "; ".join(bits)))
    return out


def _marks(diff):
    m = {"added": [], "removed": [], "changed": []}
    for s in (diff or {}).get("sections") or []:
        if s["state"] in ("added", "removed"):
            m[s["state"]].append(s["id"])
            continue
        m["changed"].append(s["id"])
        for key in m:
            m[key].extend(p["id"] for p in s.get(key) or [])
    return m


def _config_item(op, facts, n, subject, legacy, icon):
    diff = facts.get("change")
    if not isinstance(diff, dict):
        return {"icon": icon, "text": "%s %s" % (subject, legacy)}
    phrases = _section_phrases(diff, n, _tid(op.get("target") or {}))
    item = {"icon": icon, "marks": _marks(diff)}
    if not phrases:
        item["text"] = "%s is saved again with no visible change" % subject
    elif len(phrases) == 1:
        item["text"] = "%s → %s" % (subject, phrases[0])
    else:
        item["text"] = "%s → %d changes" % (subject, len(phrases))
        item["details"] = phrases
    return item


# T2561: a new table is born closed (T2060) and only a person in the panel opens it.
NEW_TABLE_CLOSED = ("Only the owner will see this table. The owner opens it for roles in "
                    "Workspace > Databases: the table's menu, Who can see this table")


def _d_table_create(op, f, n):
    p = op.get("payload") or {}
    text = "New table %s" % q(p.get("name") or "(unnamed)")
    names = [str(x) for x in p.get("fields") or []] if isinstance(p.get("fields"), list) else []
    if names:   # T2517: born with these text fields and no rows
        text += " with the %s %s" % ("fields" if len(names) > 1 else "field", ", ".join(q(x) for x in names))
    return {"icon": "table", "text": text, "details": [] if f.get("opened") else [NEW_TABLE_CLOSED]}


def _d_field_create(op, f, n):
    t, p = op.get("target") or {}, op.get("payload") or {}
    kind = type_word(p.get("type"))
    opts = [str(o.get("value")) for o in p.get("select_options") or [] if isinstance(o, dict) and o.get("value") not in (None, "")]
    if opts:
        kind += ": " + ", ".join(opts[:12]) + (" …" if len(opts) > 12 else "")
    elif p.get("type") == "link_row" and p.get("link_row_table_id"):
        kind = "link to " + n.table(str(p["link_row_table_id"]))
    return {"icon": "field", "fieldType": p.get("type"),
            "text": "Table %s → new field %s (%s)" % (n.table(_tid(t)), q(p.get("name") or "(unnamed)"), kind)}


def _d_field_update(op, f, n):
    t, p = op.get("target") or {}, op.get("payload") or {}
    bits = []
    if p.get("name") and p.get("name") != f.get("oldName"):
        bits.append("renamed to %s" % q(p["name"]))
    if "description" in p:
        bits.append("description changes")
    if "select_options" in p:
        add, rem = f.get("optAdd"), f.get("optDel")
        if add:
            bits.append("adds option%s %s" % ("" if len(add) == 1 else "s", ", ".join(q(x) for x in add)))
        if rem:
            bits.append("removes option%s %s" % ("" if len(rem) == 1 else "s", ", ".join(q(x) for x in rem)))
        ren = f.get("optRen")
        if ren:
            bits.append("renames option%s %s" % ("" if len(ren) == 1 else "s", ", ".join(q(x) for x in ren)))
        if not add and not rem and not ren:
            bits.append("options change (order or colour)")
    if "formula" in p:
        bits.append("formula changes")
    rest = sorted(k for k in p if k not in ("name", "description", "select_options", "formula", "id"))
    if rest:
        bits.append("changes " + ", ".join(k.replace("_", " ") for k in rest))
    name = q(f["oldName"]) if f.get("oldName") else n.field(_tid(t), t.get("fieldId", t.get("field_id")))
    return {"icon": "field", "text": "Table %s → field %s: %s" % (n.table(_tid(t)), name, "; ".join(bits) or "no change")}


def _d_field_meta(op, f, n):
    if proposal_field_access.is_access(op):   # T2562
        return proposal_field_access.describe(op, f, n)
    t, p = op.get("target") or {}, op.get("payload") or {}
    parts = ["%s off" % k if v is None or v is False else (k if v is True else "%s = %s" % (k, show_value(v)))
             for k, v in sorted(p.items())]
    return {"icon": "field", "text": "Table %s → field %s: settings %s"
            % (n.table(_tid(t)), n.field(_tid(t), t.get("fieldId", t.get("field_id"))), ", ".join(parts) or "unchanged")}


def _d_type_change(op, f, n):
    t, p = op.get("target") or {}, op.get("payload") or {}
    to = p.get("type") or p.get("target_type")
    src = " from %s" % type_word(f["fromType"]) if f.get("fromType") else ""
    return {"icon": "field", "fieldType": to, "highRisk": True,
            "text": "Table %s → field %s changes TYPE%s to %s — every cell is rewritten; values that do not fit are lost"
            % (n.table(_tid(t)), n.field(_tid(t), t.get("fieldId", t.get("field_id"))), src, type_word(to))}


def _d_field_delete(op, f, n):
    t = op.get("target") or {}
    return {"icon": "field", "highRisk": True, "text": "Table %s → DELETES field %s with every value in it"
            % (n.table(_tid(t)), n.field(_tid(t), t.get("fieldId", t.get("field_id"))))}


def _d_table_delete(op, f, n):
    return {"icon": "table", "highRisk": True,
            "text": "DELETES table %s with all its fields and records" % n.table(_tid(op.get("target") or {}))}


def _d_page_delete(op, f, n):
    t = op.get("target") or {}
    return {"icon": "page", "highRisk": True, "pageId": t.get("pageId"),
            "text": "DELETES %s — it leaves the menu now and is deleted at the next Publish (a copy is kept)"
            % n.page(t.get("pageId"))}


def _d_page(op, f, n):
    t, p = op.get("target") or {}, op.get("payload") if isinstance(op.get("payload"), dict) else {}
    pid = t.get("pageId") or t.get("page_id")
    count = sum(len(_parts(s)) for _, _, secs in _holders("page", p) for s in secs)
    if op.get("kind") == "page.create":
        diff = config_diff("page", None, p)
        phrases = _section_phrases(diff, n, "")
        item = {"icon": "page", "pageId": pid, "marks": _marks(diff),
                "text": "%s — %d widget%s" % (_new_page(n, pid, p), count, "" if count == 1 else "s")}
        if phrases:
            item["details"] = phrases
        return item
    item = _config_item(op, f, n, _cap(n.page(pid, p)),
                        "is rewritten — %d widget%s" % (count, "" if count == 1 else "s"), "page")
    return dict(item, pageId=pid, pageTitle=n.page_title(pid, p))


def _d_sidebar(op, f, n):
    parts = f.get("menu")
    return {"icon": "menu", "text": "Menu: " + ("; ".join(parts) if parts else "is rewritten")}


def _d_layout(op, f, n):
    t = op.get("target") or {}
    return dict(_config_item(op, f, n, "Record card of %s" % n.table(_tid(t)), "is rewritten", "layout"),
                tableId=_tid(t))


def _d_form(op, f, n):
    return {"icon": "form", "text": "Record forms of %s are rewritten" % n.table(_tid(op.get("target") or {}))}


def _cells(op, f, n, arrow):
    t, p = op.get("target") or {}, op.get("payload")
    if not isinstance(p, dict) or not p:   # T2575: every field that is written gets its line
        return None
    before = t.get("before") if isinstance(t.get("before"), dict) else {}
    out = []
    for k, v in p.items():
        key = str(k)
        label = (n.field_name(_tid(t), key) if key.startswith("field_") else key) or GONE_FIELD
        name = q(label) if label != GONE_FIELD else label
        files = [s for s in t.get("files") or [] if isinstance(s, dict) and s.get("field") == k]
        if files:   # T2575: which files come and go, not the two whole lists
            old = {x.get("name"): x.get("visible_name") for x in before.get(k) or [] if isinstance(x, dict)}
            for s in files:
                if s.get("add"):
                    out.append("%s: adds %s" % (name, ", ".join(q(_cut(x.get("visible_name") or "a file")) for x in s["add"])))
                if s.get("remove"):
                    out.append("%s: removes %s" % (name, ", ".join(q(_cut(old.get(x) or "a file")) for x in s["remove"])))
                for x in s.get("rename") or []:   # T2577
                    out.append("%s: renames %s to %s" % (name, q(_cut(old.get(x["name"]) or "a file")), q(_cut(x["visible_name"]))))
                if s.get("order"):
                    out.append("%s: new order %s" % (name, ", ".join(
                        q(_cut(x.get("visible_name") or "a file")) for x in v if isinstance(x, dict))))
        elif arrow and k in before:
            out.append("%s: %s → %s" % (name, show_value(before[k]), show_value(v)))
        else:
            out.append("%s: %s" % (name, show_value(v)))
    return out


def _d_row_update(op, f, n):
    t = op.get("target") or {}
    who = "record %s" % q(f["label"]) if f.get("label") else "one record"
    cells = _cells(op, f, n, True)
    head = "%s → %s" % (n.table(_tid(t)), who)
    if cells is None:
        return {"icon": "row", "text": "%s changes" % head}
    if len(cells) <= 2:
        return {"icon": "row", "text": "%s → %s" % (head, "; ".join(cells))}
    return {"icon": "row", "text": "%s → %d values change" % (head, len(cells)), "details": cells}


def _d_row_many(op, f, n):   # T2579
    return proposal_row_many.describe(op, n.table(_tid(op.get("target") or {})), _cells(op, f, n, False))


def _d_row_create(op, f, n):
    t = op.get("target") or {}
    head = "%s → new record" % n.table(_tid(t)) + (" (%s)" % proposal_row_move.words(t["place"]) if t.get("place") else "")   # T2580
    cells = _cells(op, f, n, False)
    if not cells:
        return {"icon": "row", "text": head}
    if len(cells) <= 3:
        return {"icon": "row", "text": "%s: %s" % (head, "; ".join(cells))}
    return {"icon": "row", "text": "%s with %d values" % (head, len(cells)), "details": cells}


def _d_row_move(op, f, n):   # T2580
    return proposal_row_move.describe(op, n.table(_tid(op.get("target") or {})))


def _d_row_duplicate(op, f, n):   # T2577
    who = "record %s" % q(f["label"]) if f.get("label") else "one record"
    return {"icon": "row", "text": "%s → a copy of %s" % (n.table(_tid(op.get("target") or {})), who)}


def _d_comment(op, f, n):   # T2578
    return {"icon": "row", "text": "%s: %s" % (n.table(_tid(op.get("target") or {})), proposal_comments.describe(op))}


def _d_row_trash(op, f, n):
    t = op.get("target") or {}
    return {"icon": "row", "text": "Deletes record %s from %s — it goes to the trash" % (q(t.get("record")), n.table(_tid(t)))}


def _d_template(op, f, n):
    t, p = op.get("target") or {}, op.get("payload") if isinstance(op.get("payload"), dict) else {}
    as_page = " as %s" % n.page(p.get("pageId"), {"title": p.get("label") or p.get("title")}) if p.get("pageId") else ""
    return {"icon": "template", "pageId": p.get("pageId"),
            "text": "Applies template %s%s" % (q(t.get("templateId") or t.get("template_id") or "(unnamed)"), as_page)}


def _d_automation(op, f, n):
    p = op.get("payload") if isinstance(op.get("payload"), dict) else {}
    label = p.get("name") or p.get("label") or p.get("type")
    new = str(op.get("method") or "").upper() == "POST"
    what = "automation" if op.get("kind") == "automation.create" else "automation step"
    return {"icon": "automation", "text": "%s %s%s — stays a draft, it is not published"
            % ("New" if new else "Changes", what, " " + q(label) if label else "")}


DESCRIBERS = {
    "table_access.save": proposal_access.describe,   # T2562
    "table.create": _d_table_create, "field.create": _d_field_create, "field.update": _d_field_update,
    "field_meta.save": _d_field_meta, "field.type_change": _d_type_change, "field.delete": _d_field_delete,
    "table.delete": _d_table_delete, "page.delete": _d_page_delete, "page.create": _d_page,
    "page.save": _d_page, "sidebar.save": _d_sidebar, "record_layout.save": _d_layout,
    "record_form.save": _d_form, "row.update": _d_row_update, "row.create": _d_row_create,
    "row.update_many": _d_row_many, "row.shift": _d_row_many, "row.move": _d_row_move, "row.duplicate": _d_row_duplicate, "row.trash": _d_row_trash, "comment.create": _d_comment, "comment.resolve": _d_comment,
    "template.apply": _d_template, "automation.create": _d_automation, "automation.node": _d_automation,
}


def _fallback(op, f, n):
    t = op.get("target") if isinstance(op.get("target"), dict) else {}
    if _tid(t):
        where = "table %s" % n.table(_tid(t))
    elif t.get("pageId") or t.get("page_id"):
        where = n.page(t.get("pageId") or t.get("page_id"))
    else:
        where = "this workspace"
    return {"icon": "other", "text": "%s on %s" % (op.get("kind") or "(no kind)", where)}


def render(op, facts, names):
    """One op -> {kind, icon, text, details?, fieldType?, highRisk?, pageId?, marks?}."""
    facts = facts if isinstance(facts, dict) else {}
    n = _N(names, facts)
    fn = DESCRIBERS.get((op or {}).get("kind"), _fallback)
    item = dict(proposal_visibility.add(fn(op or {}, facts, n), facts.get("visibility")), kind=(op or {}).get("kind"))
    if item.get("details"):
        more = len(item["details"]) - MAX_DETAILS
        if more > 0:
            item["details"] = item["details"][:MAX_DETAILS] + ["… and %d more" % more]
    return {k: v for k, v in item.items() if v not in (None, [], "")}


# ── facts: gathered once, when the proposal is made ──────────────────────────

_SKIND = {"page.save": "page", "record_layout.save": "record_layout"}
_VISIBLE = ("page.create", "page.save", "sidebar.save", "record_layout.save", "record_form.save")


def gather(op, names, before=None, label=None):
    """The facts of one op that render() cannot read later (module header)."""
    kind = op.get("kind")
    t = op.get("target") if isinstance(op.get("target"), dict) else {}
    p = op.get("payload") if isinstance(op.get("payload"), dict) else {}
    tid, fid = _tid(t), _fid(t.get("fieldId", t.get("field_id")))
    pid = t.get("pageId") or t.get("page_id")
    facts, snap = {}, {}

    def note_table(x):
        nm = _safe(names.table, x) if x else None
        if nm:
            snap["t:%s" % x] = nm

    def note_field(tb, f):
        got = _safe(names.field, tb, f) if tb and f else None
        if got and got.get("name"):
            snap["f:%s:%s" % (tb, _fid(f))] = got["name"]
        return got

    note_table(tid)
    cur = note_field(tid, fid)
    if pid:
        nm = _safe(names.page, pid)
        if nm:
            snap["p:%s" % pid] = nm
    if kind == "field.create" and p.get("link_row_table_id"):
        note_table(str(p["link_row_table_id"]))
    if kind == "field.update":
        if cur and cur.get("name"):
            facts["oldName"] = cur["name"]
        if isinstance(p.get("select_options"), list):
            had = _safe(names.option_list, tid, fid)
            if had is not None:     # T2302: matched as the write matches them, not by text alone
                plan = option_plan(had, p["select_options"])
                facts["optAdd"] = plan["added"]
                facts["optDel"] = [str(o.get("value")) for o in plan["removed"]]
                facts["optRen"] = ["%s → %s" % pair for pair in plan["renamed"]]
    if kind == "field.type_change":
        ft = _safe(names.field_type, tid, fid)
        if ft:
            facts["fromType"] = ft
    if kind in ("row.update", "row.create", "row.duplicate"):
        for k in p:
            if str(k).startswith("field_"):
                note_field(tid, k)
        if label:
            facts["label"] = str(label)[:120]
    if kind in _SKIND and isinstance(before, dict):
        diff = config_diff(_SKIND[kind], before, p, parts_of(t))
        for s in diff["sections"]:
            for key in ("added", "removed", "changed"):
                for part in s[key]:
                    if part.get("fieldId"):
                        note_field(tid, part["fieldId"])
                    if part.get("tableId"):
                        note_table(part["tableId"])
        facts["change"] = diff
    if kind == proposal_access.KIND:   # T2562
        facts["access"] = _safe(names.table_access, op)
    if proposal_field_access.is_access(op):
        facts["access"] = _safe(names.field_access, op)
    if kind in _VISIBLE:   # T2562
        roles = _safe(names.role_labels)
        lines = proposal_visibility.changes(kind, before if isinstance(before, dict) else None, p, roles) if roles else []
        if lines:
            facts["visibility"] = lines
    if kind == "sidebar.save":
        facts["menu"] = menu_changes(before if isinstance(before, dict) else None, p)
    if snap:
        facts["names"] = snap
    return facts


def gather_all(proposal, names, befores=None, labels=None):
    """facts of every op, by op index -- what is stored with the proposal."""
    befores, labels = befores or {}, labels or {}
    ops = (proposal or {}).get("ops") or []
    out = [gather(op, names, befores.get(i), labels.get(i)) for i, op in enumerate(ops)]
    opened = proposal_access.opened_tables(ops)   # T2562: a new table the same proposal opens
    for op, f in zip(ops, out):
        if isinstance(op, dict) and op.get("kind") == "table.create" and op.get("as") in opened:
            f["opened"] = True
    # T2260: a page this proposal ALSO puts in the menu is named by that entry,
    # not called unlisted because the draft menu does not have it yet.
    menu = {}
    for op in ops:
        if isinstance(op, dict) and op.get("kind") == "sidebar.save" and isinstance(op.get("payload"), dict):
            menu.update(_menu_index(op["payload"])[1])
    if menu:
        for op, f in zip(ops, out):
            t = (op or {}).get("target") if isinstance((op or {}).get("target"), dict) else {}
            pid = str(t.get("pageId") or t.get("page_id") or "")
            if pid in menu and isinstance(f, dict):
                f.setdefault("names", {})["pm:%s" % pid] = menu[pid][0]
    return out


def describe(proposal, facts_list, names, impact=None):
    """The whole proposal -> [item] in op order. `impact` (ai_backup.impact, live)
    adds the numbers of a high-risk op as its details."""
    facts_list = facts_list if isinstance(facts_list, list) else []
    out = []
    for i, op in enumerate((proposal or {}).get("ops") or []):
        item = render(op, facts_list[i] if i < len(facts_list) else {}, names)
        if item.get("highRisk") and impact:
            lines = ai_backup.impact_lines(impact)
            if lines:
                item["details"] = lines
        out.append(item)
    return out


def lines(items):
    """The description as plain lines for a chat (`will` of edablo_propose)."""
    out = []
    for it in items or []:
        out.append(it.get("text") or "")
        out.extend("  - %s" % d for d in it.get("details") or [])
    return out


# ── the two entry points the routes use ──────────────────────────────────────

def facts_or_none(norm, names, befores, labels):
    try:
        return gather_all(norm, names, befores, labels)
    except Exception:
        from .observability.swallow import swallowed
        return swallowed("proposal_describe.facts", None)


_PUBLIC_KEYS = ("kind", "icon", "text", "details", "fieldType", "highRisk", "pageId", "pageTitle", "tableId", "marks")


def public(items):
    return [{k: it[k] for k in _PUBLIC_KEYS if k in it} for it in items or []]


def described(row, current, impact=None):
    """T2248: the sentences of a stored proposal, names read now. A description that
    cannot be built must not take the proposal down with it: [] and the page falls
    back to its own summary."""
    try:
        names, prop = LiveNames(current), row.get("proposal") or {}
        from . import proposal_package   # T2519: steps that name what earlier steps make
        if proposal_package.is_package(prop):
            names = proposal_package.PackageNames(names, prop.get("ops") or [])
        return describe(prop, row.get("description"), names, impact)
    except Exception:
        from .observability.swallow import swallowed
        return swallowed("proposal_describe.described", [], proposal=row.get("id"))
