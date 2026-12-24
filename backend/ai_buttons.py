# SPDX-License-Identifier: AGPL-3.0-or-later
# backend/ai_buttons.py -- T2579: the data assistant shows a button of a record in the chat
# (an automation, a form, a link, set values). THE PERSON PRESSES IT: this module only finds
# the button; nothing here or in the chat runs one. The press is the panel's own
# POST /api/actions/run, with its own confirmation and its own checks.
#
# RIGHTS: a button is offered only when the person could press it on the record card itself:
# the record is one they can read the way the assistant reads, the block (widget or section)
# is open for their role, the button is for their role and not hidden, and its condition for
# THIS record holds (section_rules, the verdicts the card gets). Read from the LIVE cards.
#
# A "delete" button is left out: the assistant proposes a deletion on a card with Undo.
#
# What the model and the chat get is the public half of a button (label, icon, colour,
# confirmation): never its address, webhook or values. The conversation stores only WHERE
# the button is; it is looked up again, with the same questions, each time it is opened.
from fastapi import HTTPException

from . import ai_data_tools as dt
from . import ai_file_ops
from .ai_tool_base import ToolError
from .observability.swallow import swallow

TOOL_NAME = "edablo_buttons"
KINDS = {"n8n": "starts an automation", "form": "opens a form for a new record",
         "url": "opens a link", "setValues": "sets values in this record"}
_REF = ("tableId", "rowId", "layoutId", "widgetId", "buttonId")

TOOL = {
    "name": TOOL_NAME,
    "description": (
        "The buttons on ONE record's card that the signed-in person may press there: an automation (send, generate a "
        "document, start something), a form, a link, set values. Without `button`: their names and what each does. With "
        "`button` (a name from that list): the button itself appears in the chat under your answer, and the PERSON "
        "presses it. Two different buttons may have one name: the list gives the `place` of each, and showing that name shows "
        "all of them -- tell the person which is where. You never press one and never say that it ran. Use it when the person asks for something a button "
        "of the record does."),
    "input_schema": {
        "type": "object",
        "properties": {"table": {"type": "string", "description": "Table id or name."},
                       "id": {"type": "integer", "description": "Record id (from edablo_search)."},
                       "button": {"type": "string", "description": "The name of the button to show in the chat."}},
        "required": ["table", "id"], "additionalProperties": False},
}


def _layouts(tenant_id, tid):
    """The layouts of the LIVE record card of a table (the caller has checked the table)."""
    import os
    from .atomic_json import read_json_or_empty
    from .recordlayout_schema import normalize_record_layouts
    from .tenant_paths import NS_LIVE, record_layouts_dir
    path = os.path.join(record_layouts_dir(tenant_id, NS_LIVE), "%d.json" % tid)
    if not os.path.exists(path):
        return []
    return normalize_record_layouts(read_json_or_empty(path), tid).get("layouts") or []


def _places(layouts):
    """(layoutId, section id or None, block id, button) for every button of a card."""
    def of(holder):
        return [b for b in (holder or {}).get("buttons") or [] if isinstance(b, dict)]
    for lay in layouts:
        if not isinstance(lay, dict):
            continue
        lid = lay.get("layoutId")
        for wid, w in (lay.get("widgets") or {}).items():
            for b in of((w or {}).get("config")):
                yield lid, None, str(wid), b
        for sec in lay.get("sections") or []:
            if not isinstance(sec, dict):
                continue
            sid = str(sec.get("id") or "")
            for b in of(sec.get("header")):
                yield lid, sec, sid, b
            for wid, w in ((sec.get("body") or {}).get("widgets") or {}).items():
                for b in of((w or {}).get("config")):
                    yield lid, sec, str(wid), b


def _on_card(sec, bid, rules):
    """Does the card show it for this record? A folded section still does."""
    if rules.get("btn:" + bid) is False:
        return False
    return not (sec and rules.get(str(sec.get("id") or "")) is False
                and (sec.get("header") or {}).get("visibleWhenMode") != "collapse")


def _place(layouts, lid, sec, wid):
    """Where on the card a button stands: the layout (when there are several), the section,
    the title of its block. '' when the card gives none of them a name."""
    lay = next((x for x in layouts if isinstance(x, dict) and x.get("layoutId") == lid), {})
    block = (((sec or {}).get("body") or {}).get("widgets") or lay.get("widgets") or {}).get(wid) or {}
    parts = [lay.get("name") if len(layouts) > 1 else None, ((sec or {}).get("header") or {}).get("title"),
             block.get("title") or (block.get("config") or {}).get("title")]
    return " · ".join(dict.fromkeys(p.strip() for p in parts if isinstance(p, str) and p.strip()))


def _does(b):
    """What makes two buttons ONE: the same name, action and question. A hash, for the action
    holds addresses that never leave this module."""
    import hashlib
    import json
    what = [str(b.get("label") or "").strip().casefold(), b.get("action"), b.get("confirm")]
    return hashlib.sha256(json.dumps(what, sort_keys=True, default=str).encode()).hexdigest()


def _open(current, tid, wid, seen):
    from .tenant_paths import NS_LIVE
    from .widget_context import require_record_block_open
    if wid not in seen:
        try:
            require_record_block_open(current, tid, wid, NS_LIVE)
            seen[wid] = True
        except HTTPException as e:
            if e.status_code >= 500:
                raise
            seen[wid] = False
    return seen[wid]


def offered(current, table, id, cache=None):   # noqa: A002 -- the tool's own argument name
    """(record head, [{ref, kind, button, place, same}]) of the buttons this person may press, or a ToolError.
    `cache` = a dict of ONE request: the card of a table and its open blocks are read once."""
    from .permissions import button_pressable
    from .router_actions import _public_button
    tid, title = dt._table(current, table)
    dt._widget_gate(current, tid, title)
    reasons = []
    rec = ai_file_ops._record(current, {"table": tid, "id": id}, "record", reasons)
    if rec is None:
        raise ToolError("; ".join(reasons))
    rules = rec[3].get("_sectionRules")
    rules, out = rules if isinstance(rules, dict) else {}, []
    cache = {} if cache is None else cache
    if tid not in cache:
        cache[tid] = _layouts(current["tenant_id"], tid), {}
    layouts, seen = cache[tid]
    for lid, sec, wid, b in _places(layouts):
        bid, kind = str(b.get("buttonId") or b.get("id") or ""), (b.get("action") or {}).get("kind")
        if not bid or not wid or kind not in KINDS or not str(b.get("label") or "").strip():
            continue
        if not button_pressable(b, current) or not _on_card(sec, bid, rules) or not _open(current, tid, wid, seen):
            continue
        out.append({"ref": dict(zip(_REF, (tid, rec[4], lid, wid, bid))), "kind": kind,
                    "place": _place(layouts, lid, sec, wid), "same": _does(b),
                    "button": dict(_public_button(b), color=b.get("color"))})
    head = {"table": title, "record": rec[5], "link": dt.record_link(current, tid, rec[4])}
    return head, out


def _label(b):
    return str(b["button"]["label"]).strip()


def _shown(head, b):
    return dict(head, ref=b["ref"], kind=b["kind"], button=b["button"], place=b["place"])


def read(current, table, id, button=None):   # noqa: A002
    """edablo_buttons."""
    head, have = offered(current, table, id)
    one = {}
    for b in have:   # one button copied onto two layouts of the card is one; two that do different things are two
        one.setdefault(b["same"], b)
    have, names = list(one.values()), [_label(b).casefold() for b in one.values()]
    listed = [dict({"button": _label(b), "does": KINDS[b["kind"]]},
                   **({"place": b["place"] or "no section name"} if names.count(_label(b).casefold()) > 1 else {})) for b in have]
    if not str(button or "").strip():
        return dict(head, buttons=listed) if listed else dict(
            head, buttons=[], note="This record has no button this person may press.")
    hits = [b for b in have if _label(b).casefold() == str(button).strip().casefold()]
    if not hits:
        raise ToolError("there is no button called '%s' on this record that this person may press. Buttons: %s" % (
            button, ", ".join(dict.fromkeys(x["button"] for x in listed)) or "none"))
    if len(hits) == 1:
        say = "The button is now in the chat under your answer. Say what it does and that the person presses it. It has NOT run."
    else:
        say = ("%d DIFFERENT buttons have this name; all are now in the chat under your answer, each with its place. Say so, "
               "and that the person chooses and presses the right one. None has run." % len(hits))
    return dict(head, shown=[_shown(head, b) for b in hits], next=say)


def events(result):
    """What the chat gets of an answer that shows buttons, one entry per button."""
    s = result.get("shown") if isinstance(result, dict) else None
    return [dict(x, id="/".join(str(x["ref"][k]) for k in _REF)) for x in s or []]


def _have(current, ref, cache):
    """offered() of the record of a stored button, asked once per request."""
    key = "record", str(ref.get("tableId")), str(ref.get("rowId"))
    if key not in cache:
        try:
            cache[key] = offered(current, ref.get("tableId"), ref.get("rowId"), cache)
        except ToolError:
            cache[key] = None, []   # deny-ok: the record or the table is no longer theirs, so no button
        except HTTPException:
            swallow("ai_buttons.again", table=ref.get("tableId"))
            cache[key] = None, []   # deny-ok: rules that cannot be read show no button; the conversation still opens
    return cache[key]


def again(current, refs, cache=None):
    """The buttons of a stored answer as this person may press them NOW; one that is gone,
    or not for them any more, is left out. `cache`: one dict for all answers of a conversation."""
    out, cache = [], {} if cache is None else cache
    for ref in refs or []:
        if not isinstance(ref, dict):
            continue
        head, have = _have(current, ref, cache)
        hit = next((b for b in have if b["ref"] == ref), None)
        if hit:
            out.extend(events({"shown": [_shown(head, hit)]}))
    return out
