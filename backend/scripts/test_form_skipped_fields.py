#!/usr/bin/env python3
# SPDX-License-Identifier: AGPL-3.0-or-later
# backend/scripts/test_form_skipped_fields.py -- T1590.
#
# The record-form route drops a value the submitting role may not EDIT
# (field_meta.editRoles, pass 1c of _enforce_form) and then saves the rest. That
# decision is correct and stays: this suite must never be read as loosening it.
# What T1590 changes is only that the answer SAYS SO -- the direct create route
# refuses the whole write and names the reason (403 "No access to one or more
# fields"), while this route answered 200 with one value quietly missing.
#
# Every assertion below is therefore a PAIR or a COUNT, never "a message
# appeared". A check that only asks whether `skippedFields` exists would stay
# green if the list were always empty, or always full: the interesting cases are
# the role that MAY edit (nothing reported, value kept) against the role that may
# not (reported, value gone), on the same form and the same field.
#
# Runs the real function, not its source: pass 1c is four `continue`s deep, and
# an AST assertion cannot tell which of them a given input takes. The two reads
# it makes (the field list, the blocked set) are FORCED here rather than assumed
# absent -- T1203: a suite whose verdict depends on whether the runner has a
# database is green in CI and red for a human, forever.
#   python3 backend/scripts/test_form_skipped_fields.py
import contextlib, os, re, sys

ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), "..", ".."))
sys.path.insert(0, ROOT)

PASS, FAIL = 0, []


def check(label, cond, detail=None):
    global PASS
    if cond:
        PASS += 1
    else:
        FAIL.append(label + ("" if detail is None else f"  [{detail}]"))


@contextlib.contextmanager
def _patched(obj, name, value):
    old = getattr(obj, name)
    setattr(obj, name, value)
    try:
        yield
    finally:
        setattr(obj, name, old)


from backend import router_baserow as _brw
from backend import permissions as _perms
from backend.router_recordform import _enforce_form, _tag_created, _note_skipped, _is_blank

# One table, three fields. `Budget` is the one the role may not edit.
FIELDS = [
    {"id": 1, "name": "Name", "type": "text"},
    {"id": 2, "name": "Budget", "type": "number"},
    {"id": 3, "name": "Notes", "type": "long_text"},
]
USER = {"tenant_id": "t", "email": "someone@example.com"}


def _form(*widget_cfgs):
    """A sections-mode form carrying one field widget per config given."""
    widgets = {f"w{i}": {"type": "field", "config": cfg} for i, cfg in enumerate(widget_cfgs)}
    return {"formId": "f1", "sections": [{"body": {"widgets": widgets}}]}


PLAIN = _form({"fieldId": "field_1"}, {"fieldId": "field_2"}, {"fieldId": "field_3"})


def run(form, data, blocked, press=None):
    """_enforce_form with both of its reads forced. Returns (errs, data, dropped)."""
    dropped = set()
    with _patched(_brw, "_br_read", lambda path: list(FIELDS)), \
         _patched(_perms, "edit_blocked_cols_for_request", lambda user, tid: set(blocked)):
        errs = _enforce_form(938, "t", form, data, {}, USER, None, dropped_titles=dropped, press=press)
    return errs, data, dropped


# ── the control pair: same form, same field, same value, two roles ──
_, data_no, drop_no = run(PLAIN, {"Name": "x", "Budget": 98765}, blocked={"field_2"})
check("role that may NOT edit: the value is dropped (the T1269 decision stands)",
      "Budget" not in data_no, data_no)
check("role that may NOT edit: the dropped field is NAMED",
      drop_no == {"Budget"}, drop_no)

_, data_yes, drop_yes = run(PLAIN, {"Name": "x", "Budget": 98765}, blocked=set())
check("role that MAY edit: the value is kept", data_yes.get("Budget") == 98765, data_yes)
check("role that MAY edit: NOTHING is reported (the message is not glued on)",
      drop_yes == set(), drop_yes)

# The pair must come out DIFFERENT. Asserting each half separately would still
# pass if a refactor made both answer the same thing.
check("the two roles answer differently on the same form and field",
      drop_no != drop_yes and ("Budget" in data_yes) != ("Budget" in data_no),
      f"{drop_no} vs {drop_yes}")

# ── T2700: the form was opened by a button -- its fields may be filled, no other ──
class _Press:
    columns = {"field_1", "field_2"}


_, data_btn, drop_btn = run(PLAIN, {"Name": "x", "Budget": 98765, "Notes": "n"}, blocked={"field_2", "field_3"}, press=_Press)
check("opened by a button: its locked field is kept", data_btn.get("Budget") == 98765, data_btn)
check("...and a locked field the button does not cover is still dropped and named",
      "Notes" not in data_btn and drop_btn == {"Notes"}, (data_btn, drop_btn))

# ── count and identity, over three blocked fields, one of them not submitted ──
_, data3, drop3 = run(PLAIN, {"Name": "x", "Budget": 1, "Notes": "n"},
                      blocked={"field_1", "field_2", "field_3"})
check("every dropped value is reported: 3 blocked, 3 submitted, 3 named",
      drop3 == {"Name", "Budget", "Notes"} and len(drop3) == 3, drop3)
check("...and each one really is gone from the draft",
      not (set(data3) & {"Name", "Budget", "Notes"}), data3)

# ── noise control: a blocked field the client never sent, or sent empty ──
_, _, drop_absent = run(PLAIN, {"Name": "x"}, blocked={"field_2"})
check("a blocked field the client never sent is NOT reported (nothing vanished)",
      drop_absent == set(), drop_absent)

for empty in (None, "", []):
    _, _, drop_empty = run(PLAIN, {"Name": "x", "Budget": empty}, blocked={"field_2"})
    check(f"a blocked field sent empty ({empty!r}) is NOT reported", drop_empty == set(), drop_empty)

# False and 0 are values, not emptiness -- a checkbox unticked on purpose, or a
# budget of zero, disappearing silently is exactly the complaint of this ticket.
for falsy in (False, 0):
    _, _, drop_falsy = run(PLAIN, {"Name": "x", "Budget": falsy}, blocked={"field_2"})
    check(f"a blocked field sent as {falsy!r} IS reported (falsy is not blank)",
          drop_falsy == {"Budget"}, drop_falsy)
check("_is_blank agrees: False and 0 are values",
      not _is_blank(False) and not _is_blank(0) and _is_blank(None) and _is_blank("") and _is_blank([]))

# ── server-owned values keep their existing exemption and stay unreported ──
LOCKED = _form({"fieldId": "field_1"},
               {"fieldId": "field_2", "locked": True, "defaultValue": 42})
_, data_lock, drop_lock = run(LOCKED, {"Name": "x", "Budget": 98765}, blocked={"field_2"})
check("a LOCKED field is server-owned: value written, not dropped",
      data_lock.get("Budget") == 42, data_lock)
check("...and therefore not reported as skipped (nothing of the user's was lost)",
      drop_lock == set(), drop_lock)

# ── the out-param is opt-in: the old call shape still works ──
try:
    d = {"Name": "x", "Budget": 5}
    with _patched(_brw, "_br_read", lambda path: list(FIELDS)), \
         _patched(_perms, "edit_blocked_cols_for_request", lambda user, tid: {"field_2"}):
        _enforce_form(938, "t", PLAIN, d, {}, USER)
    check("caller that passes no set still gets the drop (behaviour unchanged)",
          "Budget" not in d, d)
except Exception as e:
    check("caller that passes no set still gets the drop (behaviour unchanged)", False, repr(e))

# ── T2414 p.1: a blocked field that is NOT on the form must not be saved ──
ONLY_NAME = _form({"fieldId": "field_1"})
_, d_off, drop_off = run(ONLY_NAME, {"Name": "x", "Budget": 98765, "Notes": "n"}, blocked={"field_2"})
check("T2414: read-only field absent from the form is dropped", "Budget" not in d_off, d_off)
check("T2414: its neighbours survive", d_off.get("Name") == "x" and d_off.get("Notes") == "n", d_off)
check("T2414: the drop is named", drop_off == {"Budget"}, drop_off)
_, d_ok, _ = run(ONLY_NAME, {"Name": "x", "Budget": 5}, blocked=set())
check("T2414: role that may edit keeps an off-form value", d_ok.get("Budget") == 5, d_ok)
LOCKED = _form({"fieldId": "field_1"}, {"fieldId": "field_2", "locked": True, "defaultValue": 7})
_, d_lk, _ = run(LOCKED, {"Name": "x", "Budget": 99}, blocked={"field_2"})
check("T2414: server-owned locked value stays authoritative", d_lk.get("Budget") == 7, d_lk)

# ── the wire shape: presence, not an empty list ──
check("nothing skipped -> the key is ABSENT (so a client can tell a silent server "
      "from a clean save)", "skippedFields" not in _note_skipped({"id": 7}, set()))
check("something skipped -> sorted names on the wire",
      _note_skipped({"id": 7}, {"Notes", "Budget"}).get("skippedFields") == ["Budget", "Notes"])
check("create tagger carries them through",
      _tag_created({"id": 7}, {"Budget"}).body.decode().count('"skippedFields"') == 1)
check("create tagger without them adds no key",
      b"skippedFields" not in _tag_created({"id": 7}).body)

# ── the upsert UPDATE branch owes the same answer as the insert ──
# It returns its own JSONResponse instead of going through _tag_created, so it is
# the one place where the report can be forgotten without any test noticing.
SRC = open(os.path.join(ROOT, "backend/router_recordform.py"), encoding="utf-8").read()
upd = re.search(r"row = update_row_core\(.*?\n(.*?)\n\s*res = create_row_core", SRC, re.S)
check("upsert update branch exists where expected", upd is not None)
check("the upsert UPDATE branch reports skipped fields too",
      bool(upd) and "_note_skipped(" in upd.group(1), upd.group(1) if upd else None)

print(f"{PASS} passed, {len(FAIL)} failed")
for f in FAIL:
    print("FAIL: " + f)
sys.exit(1 if FAIL else 0)
