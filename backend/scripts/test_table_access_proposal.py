#!/usr/bin/env python3
# SPDX-License-Identifier: AGPL-3.0-or-later
"""T2562: a proposal may change who sees a table, and an assistant cannot open one by itself.
Real access file, real gates (propose, status, approval, the route, the token guard) and the
real connector executor (mcp/builder.py); only the proposal store and the catalogue are fakes.

  python3 backend/scripts/test_table_access_proposal.py
"""
import copy
import datetime
import os
import sys
import tempfile

TMP = tempfile.mkdtemp()
os.makedirs(os.path.join(TMP, "sb"))
os.environ["PANEL_DATA_DIR"] = TMP
os.environ.pop("PANEL_LIVE_DATA_DIR", None)
ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), "..", ".."))
sys.path[:0] = [ROOT, os.path.join(ROOT, "mcp")]
from fastapi import HTTPException                                                      # noqa: E402
from backend import (access_audit, access_report, ai_proposals as aip, ai_settings,    # noqa: E402
                     permissions, personal_tokens, proposal, proposal_access as pa,
                     proposal_describe, proposal_freshness as pf, proposal_inverse as pi,
                     proposal_package as pkg, provenance, router_ai_builder as rb,
                     router_table_access as rta, table_access as ta, tenant_settings)
import builder                                                                         # noqa: E402

T, OPEN, SHUT, NEW = "sb", 10, 11, 90
fails = []


def check(label, cond, detail=""):
    print(("  OK   " if cond else "  FAIL ") + label + ((" -- %s" % (detail,)) if not cond else ""))
    if not cond:
        fails.append(label)


def call(fn):
    try:
        return 200, fn()
    except HTTPException as e:
        return e.status_code, e.detail


def refused(fn):
    try:
        fn()
    except proposal.OpError as e:
        return str(e)
    return ""


# ── the workspace ────────────────────────────────────────────────────────────
ROLES = {"owner": {"label": "Owner", "active": True}, "role1": {"label": "Office", "active": True, "order": 1},
         "role2": {"label": "Driver", "active": True, "order": 2}, "role3": {"label": "Gone", "active": False}}
for m in (tenant_settings, rta):
    m.load_tenant_roles = lambda t: ROLES
SWITCH = {"access_connector": True, "high_risk_ops": False, "high_risk_connector": False}
ai_settings.load = lambda t: SWITCH
AUDIT = []
access_audit.log_change = lambda kind, *a, **k: AUDIT.append((kind, a[2]))
rta.require_table_in_tenant = lambda tid, t: None
permissions.effective_role = lambda c: c["role"]
rta.require_owner = lambda c: None if c["role"] == "owner" else (_ for _ in ()).throw(HTTPException(403, "owner only"))
rb._require = lambda c: c
rb._count_usage = rb._audit = lambda *a, **k: None
rb.proposal_freshness.safe_sweep = lambda *a, **k: None
rb.sse_manager.push_tenant_event = lambda *a, **k: None


def who(role, pat=None):
    return {"tenant_id": T, "role": role, "roles": [role], "designer": True, "user": {"role": role, "roles": [role]},
            "session": dict({"login": role + "@x"}, **({"pat": pat, "pat_scope": "designer"} if pat else {}))}


OWNER, DESIGNER, TOKEN, TOKEN2 = who("owner"), who("role1"), who("owner", "tok1"), who("owner", "tok2")
DTOKEN = who("role1", "tok1")


class Ctx:
    """LiveContext without Baserow."""
    def __init__(self, current):
        self.current = current

    def visible_fields(self, tid):
        return {} if tid in (OPEN, SHUT) else None

    def table_name_taken(self, name):
        return None

    def record_limit_reason(self, n):
        return None

    def high_risk_enabled(self):
        return SWITCH["high_risk_ops"]

    def high_risk_connector_enabled(self):
        return SWITCH["high_risk_ops"] and SWITCH["high_risk_connector"]


rb.LiveContext = Ctx
import backend.router_ai_package as rap                                                # noqa: E402
rap.LiveContext = Ctx

# ── the store ────────────────────────────────────────────────────────────────
ROWS, USES, PROV, CLOCK = {}, [], {"pid": None}, {"n": 0, "now": datetime.datetime(2026, 12, 23, 12, 0)}
provenance.get_provenance = lambda: {"origin": "ai", "proposalId": PROV["pid"]} if PROV["pid"] else None
aip.get = lambda t, pid: copy.deepcopy(ROWS.get(pid))
aip.use_count = lambda t, pid, at, pre: sum(1 for u in USES if u[:2] == (pid, str(at)) and u[2].startswith(pre))


def consume_use(t, pid, at, key, limit):
    if sum(1 for u in USES if u == (pid, str(at), key)) >= limit:
        return False
    USES.append((pid, str(at), key))
    return True


aip.consume_use = consume_use


class Probe(pi.BaserowProbe):
    def table_in_tenant(self, tid):
        return True


def transition(t, pid, to, **kw):
    row = ROWS[pid]
    if to == "applying":
        row["floor"] = {"values": pi.snapshot_values(row["proposal"], Probe(t, None))}
    if kw.get("inverse_ops") is not None:
        row["inverse_ops"] = pi.check_against(kw["inverse_ops"], row["proposal"], Probe(t, None), row.get("floor"), pid)
    CLOCK["n"] += 1
    row.update(status=to, status_at=str(CLOCK["n"]))
    return copy.deepcopy(row)


def approve(t, pid, *, by, name, minutes):
    ROWS[pid]["approval"] = {"by": by, "name": name, "until": CLOCK["now"] + datetime.timedelta(minutes=minutes)}
    return copy.deepcopy(ROWS[pid])


def consume(t, pid):
    a = ROWS[pid].pop("approval", None)
    return a if a and a["until"] > CLOCK["now"] else None


aip.transition, aip.approve, aip.consume_approval = transition, approve, consume


def op(tid, roles, **target):
    return {"kind": pa.KIND, "method": "PUT", "endpoint": "/api/table-access/{table_id}",
            "target": dict({"tableId": tid}, **target), "payload": {"roles": roles}}


def norm_of(ops, current=TOKEN, risk="low"):
    body = pkg.fill_routes({"summary": "s", "risk": risk, "ops": ops})
    norm = pkg.check(body, Ctx(current)) if pkg.is_package(body) else proposal.validate_proposal_semantic(body, Ctx(current))
    pa.stamp(norm, current)
    return norm


def propose(ops, current=TOKEN, **k):
    norm = norm_of(ops, current, **k)
    pid = "prp_%012x" % (len(ROWS) + 1)
    ROWS[pid] = {"id": pid, "tenant_id": T, "status": "proposed", "status_at": "0", "risk": norm["risk"],
                 "token_id": (current["session"]).get("pat"), "source": "mcp", "created_by": current["session"]["login"],
                 "proposal": dict(norm, id=pid), "inverse_ops": None}
    PROV["pid"] = pid
    return pid


FULL = {"to": "applying", "confirm": True, "confirm_destructive": True}


def lock(pid, current=TOKEN, body=FULL):
    return call(lambda: rb.set_status(pid, dict(body), current))


def put(tid, roles, current=TOKEN):
    return call(lambda: rta.put_table_access(str(tid), {"roles": roles}, current))


def api_as(current):
    def api(method, path, body=None, params=None, headers=None):
        assert personal_tokens.path_allowed(method, path, "designer"), path
        fn = {"GET": lambda: rta.get_table_access(current)}.get(
            method, lambda: rta.put_table_access(path.rsplit("/", 1)[1], body, current))
        return fn()
    return api


def access(tid):
    return ta.load(T).get(tid, [])


def reset(shut=("owner",)):
    ta.set_table_roles(T, SHUT, list(shut))
    ta.set_table_roles(T, OPEN, [])
    SWITCH.update(access_connector=True, high_risk_ops=False, high_risk_connector=False)
    AUDIT.clear()


print("[1] the proposal")
reset()
for name, payload in (("no list", {}), ("a string", {"roles": "role1"}), ("a second key", {"roles": [], "x": 1}),
                      ("an invented role", {"roles": ["office"]})):
    why = refused(lambda p=payload: norm_of([dict(op(SHUT, []), payload=p)]))
    check("refused: " + name, why, why)
check("a role that is switched off is refused", "role3" in refused(lambda: norm_of([op(SHUT, ["role3"])])))
check("a table of another workspace is refused", "does not exist" in refused(lambda: norm_of([op(77, [])])))
check("the same access again is refused", "already" in refused(lambda: norm_of([op(SHUT, ["owner"])])))
check("one table twice is refused", "twice" in refused(lambda: norm_of([op(SHUT, []), op(SHUT, ["role1"])])))
check("a designer who is not the owner is refused, token or not",
      all("owner" in refused(lambda c=c: norm_of([op(SHUT, [])], c)) for c in (DESIGNER, DTOKEN)))
for before, after, want in ((["owner"], [], True), (["owner"], ["role1"], True), (["role1"], ["role2"], True),
                            (["role1"], ["role1", "role2"], True), ([], ["role1"], False), ([], ["owner"], False),
                            (["role1", "role2"], ["role1"], False), (["role1"], ["owner"], False)):
    check("%s -> %s opens: %s" % (before, after, want), pa.opens(before, after) is want)
n = norm_of([op(SHUT, ["role1"], before=[])], risk="low")
check("opening is high whatever the author wrote", n["risk"] == "high")
check("`before` is the server's, a claimed one is dropped", n["ops"][0]["target"]["before"] == ["owner"], n["ops"])
check("closing keeps the author's risk", norm_of([op(OPEN, ["owner"])])["risk"] == "low")

print("[2] opening waits for a person")
pid = propose([op(SHUT, []), op(OPEN, ["role1"])])
check("a yes in the chat is not enough: 400 then 403",
      lock(pid, body={"to": "applying", "confirm": True})[0] == 400 and lock(pid)[0] == 403)
check("no lock, no write", put(SHUT, [])[0] == 403 and access(SHUT) == ["owner"])
check("a token cannot approve", call(lambda: rb.approve_proposal(pid, {}, TOKEN))[0] == 403)
check("a designer cannot approve", call(lambda: rb.approve_proposal(pid, {}, DESIGNER))[0] == 403)
SWITCH["access_connector"] = False
st, d = call(lambda: rb.approve_proposal(pid, {}, OWNER))
check("switch off: refused, with the place named", st == 403 and "Workspace > AI" in str(d), d)
SWITCH.update(high_risk_ops=True, high_risk_connector=True)
check("the high-risk switches do not stand in for it", lock(pid)[0] == 403)
SWITCH.update(access_connector=True, high_risk_ops=False, high_risk_connector=False)
check("the owner approves without typing a name", call(lambda: rb.approve_proposal(pid, {}, OWNER))[0] == 200)
check("one approval, then the lock", lock(pid)[0] == 200)
check("under the lock another list is refused", put(SHUT, ["role2"])[0] == 403 and access(SHUT) == ["owner"])
check("under the lock another table is refused", put(12, [])[0] == 403)
check("another token is refused", put(SHUT, [], TOKEN2)[0] == 403)
res = builder.apply_ops(api_as(TOKEN), ROWS[pid]["proposal"])
check("the connector applies both tables", res["ok"] and access(SHUT) == [] and access(OPEN) == ["role1"], res)
check("a role sees the opened table", SHUT not in ta.hidden_tables({"role2"}, T))
check("each change is in the audit log, before and after",
      [a[1]["roles"] for a in AUDIT] == [{"from": ["owner"], "to": []}, {"from": [], "to": ["role1"]}], AUDIT)
st, d = call(lambda: rb.set_status(pid, {"to": "applied", "inverse_ops": res["inverse_ops"]}, TOKEN))
check("applied; the stored way back is what the server read",
      st == 200 and [i["restore"]["roles"] for i in d["inverse_ops"]] == [["owner"], []], d)
check("the approved write cannot be repeated later", put(SHUT, [])[0] == 403)

print("[3] undo")
back, why = builder.undo_all_or_nothing(api_as(TOKEN), d["inverse_ops"], {})
check("undo that would open a table: the connector changes nothing and says who does it",
      back == 0 and any("page" in w["reason"] for w in why) and access(SHUT) == [], why)
st, m = put(OPEN, [])
check("...and the server refuses it too", st == 403 and access(OPEN) == ["role1"], m)
PROV["pid"] = pid
check("a person undoes it on the page", put(OPEN, [], OWNER)[0] == 200 and put(SHUT, ["owner"], OWNER)[0] == 200)
reset()
pid = propose([op(SHUT, ["role1"])])
call(lambda: rb.approve_proposal(pid, {}, OWNER)), lock(pid)
res = builder.apply_ops(api_as(TOKEN), ROWS[pid]["proposal"])
inv = rb.set_status(pid, {"to": "applied", "inverse_ops": res["inverse_ops"]}, TOKEN)["inverse_ops"]
back, why = builder.undo_all_or_nothing(api_as(TOKEN), inv, {})
check("undo of an opening closes the table again", back == 1 and access(SHUT) == ["owner"], why)
ta.set_table_roles(T, SHUT, ["role2"])
back, why = builder.undo_all_or_nothing(api_as(TOKEN), inv, {})
check("changed by hand since: nothing is undone", back == 0 and "changed" in why[0]["reason"], why)
forged = [dict(kind=pa.INVERSE, tableId=SHUT, restore={"roles": []}, applied={"roles": ["owner"]})]
pid = propose([op(OPEN, ["owner"])])
lock(pid, body={"to": "applying", "confirm": True})
check("an inverse for another table is refused",
      call(lambda: rb.set_status(pid, {"to": "applied", "inverse_ops": forged}, TOKEN))[0] == 400)

print("[4] closing needs no click, only the switch")
reset()
pid = propose([op(OPEN, ["role1"])])
SWITCH["access_connector"] = False
check("switch off: a connector does not close either", lock(pid, body={"to": "applying", "confirm": True})[0] == 403)
SWITCH["access_connector"] = True
check("a plain yes locks it", lock(pid, body={"to": "applying", "confirm": True})[0] == 200)
check("...and it is applied", builder.apply_ops(api_as(TOKEN), ROWS[pid]["proposal"])["ok"] and access(OPEN) == ["role1"])
check("a rollback inside the apply goes back to what was there", put(OPEN, [])[0] == 200 and access(OPEN) == [])

print("[5] the access changed in between")
reset(shut=["role1", "role2"])
pid = propose([op(SHUT, ["role1"])])                        # a closing...
ta.set_table_roles(T, SHUT, ["owner"])                      # ...that would now be an opening
st, d = lock(pid, body={"to": "applying", "confirm": True})
check("refused before the lock, nothing changed", st == 409 and access(SHUT) == ["owner"], d)
check("the same for a person on the page", lock(pid, OWNER)[0] == 409)
reset(shut=["role1", "role2"])
lock(pid, body={"to": "applying", "confirm": True})
ta.set_table_roles(T, SHUT, ["owner"])
check("...and between the lock and the write", put(SHUT, ["role1"])[0] == 409 and access(SHUT) == ["owner"])
reset()
pid = propose([op(SHUT, [])])
call(lambda: rb.approve_proposal(pid, {}, OWNER))
ta.set_table_roles(T, SHUT, ["role1"])
check("an approval is not used up by such a refusal", lock(pid)[0] == 409 and ROWS[pid].get("approval"))


class S:
    def table(self, tid):
        return "live"

    def table_access(self, tid):
        return pa.roles_now(T, tid)


check("the waiting proposal is marked as out of date", pf.assess(ROWS[pid]["proposal"], S())["state"] == pf.CONFLICT)
ta.set_table_roles(T, SHUT, [])
check("...and as done once the access is there", pf.assess(ROWS[pid]["proposal"], S())["state"] == pf.DONE)

print("[6] a new table with its access in one proposal")
reset()
NEWOPS = [{"kind": "table.create", "as": "tools", "target": {"databaseId": 1}, "payload": {"name": "Tools"}},
          op("$table:tools", ["role1"])]
pid = propose(NEWOPS)
row = ROWS[pid]
check("it is an opening: high, from owner-only",
      row["risk"] == "high" and row["proposal"]["ops"][1]["target"]["before"] == ["owner"], row["proposal"]["ops"])
row["proposal"] = dict(row["proposal"], template=row["proposal"]["ops"],
                       ops=pkg.resolve_ops(row["proposal"]["ops"], {"tools": NEW}, None)[0])
row.update(status="applying", status_at="9")
ta.born_owner_only(T, NEW, lambda: None)
check("the token writes the approved list on the new table", put(NEW, ["role1"])[0] == 200 and access(NEW) == ["role1"])
check("a table is still born for the owner only", pa.opened_tables([NEWOPS[0]]) == set())

print("[6b] who sees and edits a field")
from backend import proposal_field_access as pfa, table_access as ta   # noqa: E402
import json                                                                            # noqa: E402
from backend import permissions_fields as pfl, router_recordform as rf   # noqa: E402
reset()
Ctx.visible_fields = lambda self, tid: {71: {"name": "Price"}, 72: {"name": "Sum"}} if tid in (OPEN, SHUT) else None
Ctx.field_def = lambda self, tid, fid: {"type": "number"}
Ctx.field_meta_entry = lambda self, tid, fid: fields(tid).get("field_%d" % fid, {})
rf.require_table_in_tenant = rf.require_table_reachable = lambda *a, **k: None
rf.effective_role = lambda c: c["role"]
pfl._dependency_graph = lambda: ({72: {71}}, {71: OPEN, 72: OPEN}, {OPEN: [71, 72]})
pi.BaserowProbe.field_def = lambda self, tid, fid: {"id": fid}
REAL_COLS, pfl._table_access_cols = pfl._table_access_cols, lambda t, hidden: set()     # SHUT is another table


def fields(tid):
    p = rf._fm_path(int(tid), T)
    return (json.load(open(p, encoding="utf-8")).get("fields") or {}) if os.path.exists(p) else {}


def setf(f):
    p = rf._fm_path(OPEN, T)
    os.makedirs(os.path.dirname(p), exist_ok=True)
    with open(p, "w", encoding="utf-8") as fh:
        json.dump({"_v": 1, "tableId": OPEN, "fields": f}, fh)


def fop(fid, **lists):
    return {"kind": "field_meta.save", "method": "PUT", "endpoint": "/api/field-meta/{table_id}",
            "target": {"tableId": OPEN, "fieldId": fid}, "payload": lists}


def fapi(method, path, body=None, params=None, headers=None):
    assert personal_tokens.path_allowed(method, path, "designer"), path
    if path.startswith("/api/table-access"):
        return api_as(TOKEN)(method, path, body)
    return {"_v": 1, "fields": fields(OPEN)} if method == "GET" else rf.put_field_meta(str(OPEN), body, user=TOKEN)


setf({"field_71": {"roleAccess": ["role1"], "displayLabel": "P"}})
check("mixed with another setting: refused", "op of its own" in refused(lambda: norm_of([fop(71, roleAccess=[], unique=True)])))
check("an invented role: refused", "role ids" in refused(lambda: norm_of([fop(71, editRoles=["boss"])])))
check("a designer: refused", "owner" in refused(lambda: norm_of([fop(71, roleAccess=[])], DESIGNER)))
check("no change: refused", "already" in refused(lambda: norm_of([fop(71, roleAccess=["role1"])])))
check("twice: refused", "twice" in refused(lambda: norm_of([fop(71, roleAccess=[]), fop(71, roleAccess=["role2"])])))
for label, o, want in (("showing it to everyone", fop(71, roleAccess=[]), "high"),
                       ("showing it to another role", fop(71, roleAccess=["role2"]), "high"),
                       ("hiding it from everybody but the owner", fop(71, roleAccess=["owner"]), "low"),
                       ("fewer editors", fop(71, editRoles=["role1"]), "low"),
                       ("a first list on a formula that inherits a block", fop(72, roleAccess=["role2"]), "high"),
                       ("a first list on it for a role that sees it anyway", fop(72, roleAccess=["role1"]), "low")):
    got = norm_of([o])
    check("%s is %s" % (label, want), got["risk"] == want, got)
pid = propose([fop(71, roleAccess=["role1", "role2"])])
check("without a click: refused", lock(pid)[0] == 403)
call(lambda: rb.approve_proposal(pid, {}, OWNER))
check("after one click: locked", lock(pid)[0] == 200)
check("another list under the lock: refused",
      call(lambda: rf.put_field_meta(str(OPEN), {"_v": 1, "fields": {"field_71": {"displayLabel": "P"}}}, user=TOKEN))[0] == 403)
res = builder.apply_ops(fapi, ROWS[pid]["proposal"])
check("applied, the label is untouched", res["ok"] and fields(OPEN)["field_71"] ==
      {"roleAccess": ["role1", "role2"], "displayLabel": "P"}, (res, fields(OPEN)))
inv = rb.set_status(pid, {"to": "applied", "inverse_ops": res["inverse_ops"]}, TOKEN)["inverse_ops"]
back, why = builder.undo_all_or_nothing(fapi, inv, {})
check("undo closes it again", back == 1 and fields(OPEN)["field_71"]["roleAccess"] == ["role1"], why)
pid = propose([fop(71, roleAccess=["owner"])])
check("closing needs only a yes", lock(pid, body={"to": "applying", "confirm": True})[0] == 200)
res = builder.apply_ops(fapi, ROWS[pid]["proposal"])
inv = rb.set_status(pid, {"to": "applied", "inverse_ops": res["inverse_ops"]}, TOKEN)["inverse_ops"]
back, why = builder.undo_all_or_nothing(fapi, inv, {})
check("its undo would open: left to a person", back == 0 and "person" in why[0]["reason"], why)
st, d = call(lambda: rf.put_field_meta(str(OPEN), {"_v": 1, "fields": {"field_71": {"roleAccess": ["role1"],
                                                                                    "displayLabel": "P"}}}, user=TOKEN))
check("...the server refuses it too", st == 403 and "person" in str(d), d)
setf({"field_71": {"roleAccess": ["role1", "role2"]}})
pid = propose([fop(71, roleAccess=["role1"])])
setf({"field_71": {"roleAccess": ["owner"]}})
check("changed since: refused before the lock", lock(pid, body={"to": "applying", "confirm": True})[0] == 409)
setf({"field_71": {"roleAccess": ["role1", "role2"]}})
lock(pid, body={"to": "applying", "confirm": True})
setf({"field_71": {"roleAccess": ["owner"]}})
check("...and between the lock and the write", not builder.apply_ops(fapi, ROWS[pid]["proposal"])["ok"]
      and fields(OPEN)["field_71"]["roleAccess"] == ["owner"])
SWITCH["access_connector"] = False
pid = propose([fop(71, editRoles=["role1"])])
check("switch off: a connector changes nothing", lock(pid, body={"to": "applying", "confirm": True})[0] == 403)
SWITCH["access_connector"] = True

print("[6c] found by the security review")
for bad in ("$field:%d.Sum" % OPEN, "$fieldId:%d.Price" % OPEN, "$field:new.Copy", "x"):
    check("a field given as %s is refused" % bad, "numbers of an" in refused(lambda: norm_of([fop(bad, roleAccess=[])])) or bad == "x")
    check("...and never stamped", call(lambda: pfa.stamp({"ops": [fop(bad, roleAccess=[])]}, OWNER))[0] == 422)
check("an existing table behind $table: is refused", "as a number" in refused(lambda: norm_of([op("$table:%d" % SHUT, ["owner"])])))
check("a new table by its alias is not", pa.by_name([op("$table:tools", ["role1"])]) == [])
for spelled in (["Owner"], [" OWNER "]):
    ta.set_table_roles(T, SHUT, ["role1"])
    ta.set_table_roles(T, SHUT, spelled)
    check("%r is stored as owner only, not as everyone" % spelled, pa.roles_now(T, SHUT) == ["owner"])
setf({"field_71": {"roleAccess": ["role1", "role2"]}})
pid = propose([fop(71, roleAccess=["role1"])])
lock(pid, body={"to": "applying", "confirm": True})
SWITCH["access_connector"] = False
check("the switch turned off after the lock stops the write", not builder.apply_ops(fapi, ROWS[pid]["proposal"])["ok"]
      and fields(OPEN)["field_71"]["roleAccess"] == ["role1", "role2"])
SWITCH["access_connector"] = True
for odd in ("071", "field_071", " 71"):
    got = norm_of([fop(odd, roleAccess=["owner"])])["ops"][0]["target"]
    check("field id %r is stored as the number" % odd, got["fieldId"] == 71 and got["tableId"] == OPEN, got)
check("one field written two ways: refused", "twice" in refused(lambda: norm_of([fop(71, roleAccess=["owner"]), fop("071", roleAccess=[])])))
check("one table written two ways: refused", "twice" in refused(lambda: norm_of([op(OPEN, ["owner"]), op("0%d" % OPEN, ["role1"])])))
BACK = {"_v": 1, "fields": {"field_71": {"roleAccess": ["role1", "role2"]}}}
for later, want in ((["owner"], 409), (["role1"], 200)):      # a proposal each: a way back is used once
    setf({"field_71": {"roleAccess": ["role1", "role2"]}})
    pid = propose([fop(71, roleAccess=["role1"])])
    lock(pid, body={"to": "applying", "confirm": True})
    builder.apply_ops(fapi, ROWS[pid]["proposal"])
    setf({"field_71": {"roleAccess": later}})
    st, d = call(lambda: rf.put_field_meta(str(OPEN), BACK, user=TOKEN))
    check("a way back when the field is %s: %s" % (later, want), st == want, (st, d))
for later, want in ((["owner"], 409), (["role1"], 200)):
    ta.set_table_roles(T, SHUT, ["role1", "role2"])
    pid = propose([op(SHUT, ["role1"])])
    lock(pid, body={"to": "applying", "confirm": True})
    builder.apply_ops(api_as(TOKEN), ROWS[pid]["proposal"])
    ta.set_table_roles(T, SHUT, later)
    st, d = call(lambda: api_as(TOKEN)("PUT", "/api/table-access/%d" % SHUT, {"roles": ["role1", "role2"]}))
    check("the same for a table (%s since): %s" % (later, want), st == want or (want == 409 and "changed since" in str(d)), (st, d))

print("[6d] minor findings of the release review (T2565)")
from backend import audit, proposal_package_store as store   # noqa: E402
from backend.field_meta_schema import HUMAN_ONLY_KEYS   # noqa: E402


def replace_waiting(t, pid, prop, desc):
    ROWS[pid].update(proposal=dict(prop, id=pid), risk=prop["risk"], description=desc)
    return copy.deepcopy(ROWS[pid])


REAL_REPLACE, store.replace_waiting = store.replace_waiting, replace_waiting
audit.log_change, rap._with_owner, rap._require = (lambda *a, **k: None), (lambda row, c: row), (lambda c: c)


def drop(pid, i):
    return call(lambda: rap.drop_part(pid, {"index": i}, OWNER))


def call_inverse(inv):
    """The connector's own refusal of one inverse, or ""."""
    try:
        builder.check_inverse(fapi, inv)
    except builder.Stranded as e:
        return str(e)
    return ""


from backend import ai_backup   # noqa: E402
ai_backup._ensure_snapshot = lambda *a, **k: None   # preflight of new tables; no workspace to copy here
THREE = NEWOPS + [op(OPEN, ["owner"])]
reset()
pid = propose(THREE)
st, row = drop(pid, 1)
check("without its only opening step a package is no longer high", st == 200 and row["risk"] == "low"
      and row["proposal"]["risk"] == "low", row)
check("...so a plain yes in the chat locks it", lock(pid, body={"to": "applying", "confirm": True})[0] == 200)
pid = propose(THREE)
st, row = drop(pid, 2)
check("with an opening step left it stays high", st == 200 and row["risk"] == "high", row)
check("...and still waits for the click", lock(pid)[0] == 403)
st, row = drop(pid, 1)
check("two parts taken out one after the other: low again", st == 200 and row["risk"] == "low", row)
pid = propose(THREE, risk="medium")
check("the author's own risk comes back, not a lower one", drop(pid, 1)[1]["risk"] == "medium")
pid = propose(THREE)
ROWS[pid]["proposal"].pop("riskAsked", None)
check("a proposal stored before this change keeps its risk", drop(pid, 1)[1]["risk"] == "high")
pid = propose(NEWOPS + [op(SHUT, ["role1"])])
ta.set_table_roles(T, SHUT, ["role1", "role2"])
st, row = drop(pid, 1)
check("`before` stays what the person was shown", st == 200 and row["proposal"]["ops"][1]["target"]["before"] == ["owner"], row)
check("an author cannot send riskAsked", "riskAsked" not in proposal.validate_proposal(
    {"summary": "s", "risk": "high", "riskAsked": "low", "ops": [op(SHUT, [])]}))


class Conn:
    """Enough of a connection to see what replace_waiting writes."""
    def __enter__(self): return self
    def __exit__(self, *a): return False
    def cursor(self): return self
    def close(self): pass
    def fetchone(self): return None
    def execute(self, sql, args=()): SENT.append((sql, args))


SENT = []
saved, aip._conn, aip._ensure = (aip._conn, aip._ensure), Conn, lambda cur: None
REAL_REPLACE(T, "prp_1", {"ops": [op(OPEN, ["owner"])], "risk": "medium"}, None)
aip._conn, aip._ensure = saved
check("the risk column is written with the smaller proposal",
      "risk=%s" in SENT[-1][0] and "medium" in SENT[-1][1] and SENT[-1][0].count("%s") == len(SENT[-1][1]), SENT[-1])

FORMULA = {"to": "applying", "confirm": True}
reset()
setf({"field_71": {"displayLabel": "P"}})
pid = propose([fop(72, roleAccess=["role1"])])
check("a first list on a formula everybody sees is low", ROWS[pid]["risk"] == "low")
check("...locked", lock(pid, body=FORMULA)[0] == 200)
setf({"field_71": {"roleAccess": ["role2"]}})
res = builder.apply_ops(fapi, ROWS[pid]["proposal"])
check("what it inherits was closed after the lock: the write is refused", not res["ok"] and "field_72" not in fields(OPEN), res)
setf({"field_71": {"roleAccess": ["role2"]}})
pid = propose([fop(72, roleAccess=["role1"])])
call(lambda: rb.approve_proposal(pid, {}, OWNER))
check("the same opening, shown and approved, is written", lock(pid)[0] == 200
      and builder.apply_ops(fapi, ROWS[pid]["proposal"])["ok"] and fields(OPEN)["field_72"] == {"roleAccess": ["role1"]})
setf({})
pid = propose([fop(71, roleAccess=["owner"]), fop(72, roleAccess=["role1"])])
lock(pid, body=FORMULA)
res = builder.apply_ops(fapi, ROWS[pid]["proposal"])
check("an earlier step of the same proposal that closes the source is not a surprise", res["ok"], res)
setf({})
pid = propose([fop(71, roleAccess=["role1"]), fop(72, roleAccess=["role1", "role2"])])
lock(pid, body=FORMULA)
check("...for the roles that step took it from", builder.apply_ops(fapi, ROWS[pid]["proposal"])["ok"])
setf({})
pid = propose([fop(72, roleAccess=["role1"]), fop(71, editRoles=["role1"])])
lock(pid, body=FORMULA)
setf({"field_71": {"roleAccess": ["owner"]}})
check("...and only an earlier step that closes: another one excuses nothing",
      not builder.apply_ops(fapi, ROWS[pid]["proposal"])["ok"])

setf({"field_71": {"roleAccess": ["role1"]}})
pid = propose([fop(71, roleAccess=["role1", "role2"])])
call(lambda: rb.approve_proposal(pid, {}, OWNER))
lock(pid)
res = builder.apply_ops(fapi, ROWS[pid]["proposal"])
check("the connector says itself what it wrote", res["inverse_ops"][0]["applied"] == {"roleAccess": ["role1", "role2"]}, res)
inv = rb.set_status(pid, {"to": "applied", "inverse_ops": res["inverse_ops"]}, TOKEN)["inverse_ops"]
setf({"field_71": {"roleAccess": ["role1", "role2", "role3"]}})
back, why = builder.undo_all_or_nothing(fapi, inv, {})
check("a list a person changed since: undo changes nothing and says so", back == 0 and "changed after" in why[0]["reason"]
      and fields(OPEN)["field_71"]["roleAccess"] == ["role1", "role2", "role3"], why)
meta = {"kind": "field_meta.restore", "tableId": OPEN, "fieldId": 71, "restore": {"displayLabel": "A"}, "applied": {"displayLabel": "B"}}
for now, want in (("B", True), ("C", False)):
    setf({"field_71": {"displayLabel": now}})
    check("any other setting, now %s: undo %s" % (now, want), (call_inverse(meta) == "") is want)
setf({"field_71": {"displayLabel": "C"}})
check("an inverse from before `applied` is not refused for that", call_inverse({k: v for k, v in meta.items() if k != "applied"}) == "")
check("a switched-off setting (null) compares with an absent one",
      call_inverse(dict(meta, restore={"unique": True}, applied={"unique": None})) == "")

DOCS = open(os.path.join(ROOT, "backend", "ai_docs", "concepts.md"), encoding="utf-8").read()
REFUSED = HUMAN_ONLY_KEYS - set(pfa.KEYS)
for lang, end in (("EN", "always refused"), ("PL", "zawsze")):
    ends = [i for i in range(len(DOCS)) if DOCS.startswith(end, i) and "webhookSilent" in DOCS[max(0, i - 200):i]]
    said = {k for k in HUMAN_ONLY_KEYS if ends and "`%s`" % k in DOCS[DOCS.rindex("`ai_fill`", 0, ends[0]):ends[0]]}
    check("concepts %s names exactly the settings the code always refuses" % lang, len(ends) == 1 and said == REFUSED, (ends, said))

print("[7] other connectors")
for scope in personal_tokens.SCOPES if hasattr(personal_tokens, "SCOPES") else ("data", "designer", "backup"):
    want = scope == "designer"
    check("scope %s reaches the access routes: %s" % (scope, want),
          all(bool(personal_tokens.path_allowed(m, p, scope)) is want
              for m, p in (("GET", "/api/table-access"), ("PUT", "/api/table-access/11"))))
PROV["pid"] = None
ta.set_table_roles(T, SHUT, ["owner"])
check("a bare write from the owner's designer token is refused", put(SHUT, [])[0] == 403 and access(SHUT) == ["owner"])
check("the owner's own dialog works as before", put(SHUT, ["role1"], OWNER)[0] == 200)
check("a non-owner is refused by the route itself", put(SHUT, [], DTOKEN)[0] == 403 and put(SHUT, [], DESIGNER)[0] == 403)

print("[8] what the person reads")
reset()
access_report._people = lambda t: {"role1": 3, "role2": 1}
import backend.permissions_fields as perm_f                                            # noqa: E402
import backend.row_scope_store as rss                                                  # noqa: E402
perm_f._table_fields_and_links = lambda t: [(1, None), (2, None), (3, None)]
perm_f._table_access_cols = lambda t, hidden: {"field_1", "field_2", "field_3"} if t in hidden else set()
perm_f._dependency_graph = lambda: ({}, {}, {})
perm_f._field_meta_fields = lambda t, tenant=None: {"field_1": {"roleAccess": ["role2"]}, "field_2": {"roleAccess": ["role2"]}}
check("a closed table hides every field from the role (the gate is unchanged)",
      len(perm_f.field_role_blocked_cols(SHUT, {"role1"}, T)) == 3)
rss.rules_for_table = lambda t, tid: {"role2": [1]}
pi.BaserowProbe.row_count = lambda self, tid: 512


class Names:
    def table(self, tid):
        return {"10": "Repairs", "11": "Tools"}.get(str(tid))

    def table_access(self, o):
        return pa.facts(T, o)

    def __getattr__(self, name):
        return lambda *a: None


def words(ops):
    norm = norm_of(ops)
    names = pkg.names_for(norm, Names())
    return "\n".join(proposal_describe.lines(proposal_describe.describe(
        norm, proposal_describe.gather_all(norm, names), names)))


w = words([op(SHUT, [])])
for part in ('Open table "Tools": everyone in the workspace', "Before: only the owner", "Office (3 people), Driver (1 person)",
             "512 records", "Office: 2 hidden fields stay hidden", "Driver: only the records", "without Publish"):
    check("says: " + part, part in w, w)
w = words([op(OPEN, ["role1"])])
check("a role without hidden fields is not told of any", "Driver: 3 hidden" not in w and "Driver: 0" not in w, w)
check("closing names who loses it", w.startswith('Close table "Repairs": Office') and "Lose access: Driver" in w, w)
w = words(NEWOPS)
check("a new table opened here is not called closed", "Only the owner will see" not in w and 'Open table "Tools": Office' in w, w)
check("a new table alone still is", "Only the owner will see" in words(NEWOPS[:1]))

print("\n%d failed" % len(fails) if fails else "\nall passed")
sys.exit(1 if fails else 0)
