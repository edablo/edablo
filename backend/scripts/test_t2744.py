#!/usr/bin/env python3
# SPDX-License-Identifier: AGPL-3.0-or-later
"""T2744: "Show on public form" for the fields a public page cannot edit. Off = neither the
name nor the value is in the answer of an update link. Forms saved before keep showing them,
through every way a form is written back; new forms start with them off.

Real here: get_public_form, _project_form, the GET and the PUT of /api/record-forms (on files in
a temporary folder), the undo's reader, the template builder's marker. Replaced: Baserow, the link.

  python3 backend/scripts/test_t2744.py
"""
import copy
import json
import os
import sys
import tempfile

ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), "..", ".."))
sys.path.insert(0, ROOT)

from backend import proposal_inverse, tenant_paths as tp                          # noqa: E402
from backend import router_public_form as R, router_recordform as F               # noqa: E402
from backend.public_form_free import OPT_IN                                       # noqa: E402

FAILS = []


def check(name, cond, extra=None):
    print(("PASS " if cond else "FAIL ") + name + ("" if cond else "  -> %r" % (extra,)))
    if not cond:
        FAILS.append(name)


TMP = tempfile.mkdtemp(prefix="t2744-")
folder = lambda tenant=None, ns=tp.NS_LIVE: os.path.join(TMP, ns)     # noqa: E731
for ns in (tp.NS_LIVE, tp.NS_DRAFT):
    os.makedirs(folder(None, ns))
F.record_forms_dir = tp.record_forms_dir = folder
F.require_table_in_tenant = F.require_table_reachable = lambda *a, **k: None
F.can_design = lambda user: True
F.interface_namespace = lambda user, draft: tp.NS_DRAFT if draft else tp.NS_LIVE
from backend import pat_inverse_guard                                             # noqa: E402
pat_inverse_guard.guard_record_form_put = lambda *a, **k: None
USER = {"tenant_id": "t"}


def put(*forms, draft=None):
    out = json.loads(F.put_record_forms("7", {"forms": copy.deepcopy(list(forms))}, allowEmpty=1, baseRev=None, user=USER).body)
    return {f["formId"]: f for f in out["forms"]}


def read():
    return {f["formId"]: f for f in json.loads(F.get_record_forms("7", draft=1, user=USER).body)["forms"]}


def on_disk(ns=tp.NS_DRAFT):
    with open(os.path.join(folder(None, ns), "7.json"), encoding="utf-8") as f:
        return {f["formId"]: f for f in json.load(f)["forms"]}


def write(ns, *forms):
    with open(os.path.join(folder(None, ns), "7.json"), "w", encoding="utf-8") as f:
        json.dump({"_v": 1, "tableId": 7, "forms": list(forms)}, f)


# ── the update link ──────────────────────────────────────────────────────────
TYPES = {"Phone": "text", "Customer": "link_row", "Owner": "multiple_collaborators", "Total": "formula", "Code": "link_row"}
FIELDS = [{"id": i + 1, "name": n, "type": t, "read_only": t == "formula"} for i, (n, t) in enumerate(TYPES.items())]
ROW = {"Phone": "555", "Customer": [{"id": 1, "value": "SECRET-ACME"}], "Owner": [{"id": 2, "name": "x", "value": "SECRET-OWNER"}],
       "Total": "SECRET-42", "Code": []}
LINK = {"id": 1, "tenant_id": "t", "table_id": 7, "row_id": 5, "mode": "update", "created_by": "a@x", "form_id": "f",
        "editable_fields": ["Phone"], "context_fields": ["Customer"], "prefill": {}}
R._rate_limit = R._guard_public = R._login_gate = R.update_author_wall = lambda *a, **k: None
R._load_link = lambda token: LINK
R._fields_for = lambda tid: FIELDS
R._row_for = lambda tid, rid: ROW
R._field_meta_for = lambda tid, tenant: {}
R._uses.is_full = lambda link: False
R._guard.issue = lambda link: {}


def form(fid="f", own=None, **top):
    widgets = {"w%d_%s" % (f["id"], fid): {"type": "field", "config": {"fieldId": "field_%d" % f["id"], **((own or {}).get(f["name"], {}))}} for f in FIELDS}
    return {"formId": fid, "name": "F", "sections": [{"id": "sec_" + fid, "header": {}, "body": {"kind": "composer", "grid": [], "widgets": widgets}}], **top}


def visit(f):
    write(tp.NS_LIVE, f)
    out = R.get_public_form("tok", None)
    return {c["name"] for c in out["context"]}, json.dumps(out)


FREE = {"Customer", "Owner", "Total", "Code"}
seen, _ = visit(form())
check("a form saved before the switch: every such field is shown, as before", seen == FREE, seen)
seen, raw = visit(form(own={n: {"showLocked": False} for n in FREE}))
check("switched off: no name", not seen and not any(n in raw for n in FREE), raw)
check("...and no value", "SECRET" not in raw, raw)
check("...the field to edit is still there", '"555"' in raw, raw)
seen, raw = visit(form(own={"Customer": {"showLocked": False}}))
check("one switched off: only that one is gone", seen == FREE - {"Customer"} and "ACME" not in raw, raw)
seen, raw = visit(form(**{OPT_IN: True}))
check("a new form: none of them", not seen and "SECRET" not in raw, raw)
seen, raw = visit(form(own={"Customer": {"showLocked": True}}, **{OPT_IN: True}))
check("a new form with one switched on: that one, with its value", seen == {"Customer"} and "SECRET-ACME" in raw and "OWNER" not in raw, raw)
lock = {"locked": True, "defaultValue": [1]}
seen, _ = visit(form(own={"Customer": lock}))
check("a locked one follows T2740 in an older form too", "Customer" not in seen, seen)
proj = R._project_form("t", 7, "f")
check("the author's wall still asks about all of them", set(proj["unsupported_free"]) == FREE - {"Customer"}, proj["unsupported_free"])

# ── saving ───────────────────────────────────────────────────────────────────
write(tp.NS_DRAFT, form("old"))
check("the reader is told which rule an older form follows", read()["old"][OPT_IN] is False, read())
got = put(read()["old"], form("new"))
check("a saved older form stays as it was", OPT_IN not in on_disk()["old"] and got["old"][OPT_IN] is False, on_disk()["old"].keys())
check("a new form is marked", on_disk()["new"][OPT_IN] is True and got["new"][OPT_IN] is True, got["new"].keys())
put(form("old"), form("new"))
check("a client that says nothing changes neither", OPT_IN not in on_disk()["old"] and on_disk()["new"][OPT_IN] is True)
old = read()["old"]
put(old, {**form("copy"), OPT_IN: old[OPT_IN]}, form("new"))
check("a copy of an older form is like the older form", OPT_IN not in on_disk()["copy"])
before = proposal_inverse._read_before("t", "coll:record-forms:7")
put(form("new"))
put(*before["forms"])
check("undo of a deletion brings the older form back as it was", OPT_IN not in on_disk()["old"] and on_disk()["new"][OPT_IN] is True)
put({**read()["new"], OPT_IN: False}, read()["old"])
check("a new form cannot be turned into an older one", on_disk()["new"][OPT_IN] is True)
rev = on_disk()["old"].get("_rev")
put(*read().values())
check("saving an untouched older form is not a change", on_disk()["old"].get("_rev") == rev, rev)
os.remove(os.path.join(folder(None, tp.NS_DRAFT), "7.json"))
write(tp.NS_LIVE, form("live"))
put(form("live"), form("n2"))
check("no draft yet: a published form is not a new one", OPT_IN not in on_disk()["live"] and on_disk()["n2"][OPT_IN] is True)

# ── what the assistant may write ─────────────────────────────────────────────
with open(os.path.join(ROOT, "backend/schemas/fragments/record_widget.json"), encoding="utf-8") as f:
    check("the schema knows the key", "showLocked" in json.load(f)["properties"]["config"]["properties"])

print("%d FAILED" % len(FAILS) if FAILS else "all passed")
sys.exit(1 if FAILS else 0)
