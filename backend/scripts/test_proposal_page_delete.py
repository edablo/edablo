#!/usr/bin/env python3
# SPDX-License-Identifier: AGPL-3.0-or-later
# backend/scripts/test_proposal_page_delete.py -- T2228: page.delete and page.view.save.
#
#   A. page.delete travels ALONE, risk forced to high, takes no payload, names a page the
#      DRAFT menu lists (an orphan / a built-in is refused with the reason);
#   B. its inverse is page.restore_menu for exactly that page (proposal_inverse);
#   C. pat_inverse_guard: a token's menu save under a page.delete proposal passes, and its
#      deletePagesOnPublish may name only the pages that proposal deletes;
#   D. builder_partial page.view.save: add after a sibling, replace, remove -- and the last
#      view is never removed (that is page.delete).
#
#   python3 backend/scripts/test_proposal_page_delete.py
import os
import sys

sys.path.insert(0, os.path.abspath(os.path.join(os.path.dirname(__file__), "..", "..")))

from fastapi import HTTPException  # noqa: E402

from backend import builder_partial as bp  # noqa: E402
from backend import pat_inverse_guard as g  # noqa: E402
from backend import ai_proposals as aip  # noqa: E402
from backend import provenance as prov  # noqa: E402
from backend.proposal import OpError, SOLO_KINDS, validate_proposal_semantic  # noqa: E402
from backend.proposal_inverse import check_against  # noqa: E402

FAILS = []


def check(name, cond, detail=""):
    print(("PASS " if cond else "FAIL ") + name + ("" if cond else " -- " + str(detail)[:300]))
    if not cond:
        FAILS.append(name)


def reasons_of(prop, ctx):
    try:
        return validate_proposal_semantic(prop, ctx), None
    except OpError as e:
        return None, str(e)


class Ctx:
    def __init__(self, menu=("x_orders",)):
        self.menu = set(menu)

    def page_in_draft_menu(self, pid):
        return pid in self.menu

    def high_risk_enabled(self):
        return False   # page.delete is not gated by the high-risk switch


def op(pid="x_orders", payload=None):
    return {"kind": "page.delete", "method": "POST", "endpoint": "/api/sidebar/config/full",
            "target": {"pageId": pid}, "payload": payload}


print("[A] validation")
check("page.delete is a SOLO kind", "page.delete" in SOLO_KINDS)
norm, err = reasons_of({"summary": "x", "risk": "low", "ops": [op()]}, Ctx())
check("a lone page.delete of a menu page passes, risk forced to high", norm and norm["risk"] == "high", err)
_n, err = reasons_of({"summary": "x", "ops": [op(), op("x_other")]}, Ctx(("x_orders", "x_other")))
check("two ops with a page.delete -> refused (travels alone)", err and "ONLY op" in err, err)
_n, err = reasons_of({"summary": "x", "ops": [op(payload={"a": 1})]}, Ctx())
check("a payload -> refused", err and "takes no payload" in err, err)
_n, err = reasons_of({"summary": "x", "ops": [op("x_orphan")]}, Ctx())
check("a page the draft menu does not list -> refused, pointing at Health", err and "Unlinked pages" in err, err)
_n, err = reasons_of({"summary": "x", "ops": [op("home")]}, Ctx(("home",)))
check("a built-in page -> refused", err and "built in" in err, err)
_n, err = reasons_of({"summary": "x", "ops": [dict(op(), endpoint="/api/sidebar/unlinked-pages/{page_id}",
                                                  method="DELETE")]}, Ctx())
check("the file-delete route is NOT page.delete's (allowlist)", err and "not on the allowlist" in err, err)

print("[B] inverse")
prop = {"id": "prp_000000000aaa", "ops": [op()]}
inv = [{"kind": "page.restore_menu", "pageId": "x_orders", "before": {"sections": []}, "rev": 3, "junk": 1}]
SRV = {"before": {"sidebar": {"sections": ["server"]}}}   # T2434: read under the lock
out = check_against(inv, prop, None, SRV)
check("page.restore_menu for that page is accepted, stored in its documented keys",
      out == [{"kind": "page.restore_menu", "pageId": "x_orders", "before": {"sections": ["server"]}, "rev": 3}], out)
try:
    check_against([dict(inv[0], pageId="x_other")], prop, None, None)
    check("an inverse naming ANOTHER page is refused", False)
except ValueError as e:
    check("an inverse naming ANOTHER page is refused", "not the page" in str(e), e)
try:
    check_against([{"kind": "sidebar.restore", "before": {}, "rev": 1}], prop, None, None)
    check("a plain sidebar.restore is not page.delete's inverse", False)
except ValueError as e:
    check("a plain sidebar.restore is not page.delete's inverse", True)

print("[C] token menu save")
STORE = {}
PID = {"v": None}
prov.get_provenance = lambda: ({"origin": "ai", "proposalId": PID["v"]} if PID["v"] else None)
aip.get = lambda tid, pid: STORE.get(pid)
_USES = {}   # T2438: the one-write-per-op ledger, in memory
aip.consume_use = lambda t, p, a, k, lim: (_USES.get((p, k), 0) < lim) and not _USES.update({(p, k): _USES.get((p, k), 0) + 1})
aip.use_count = lambda t, p, a, prefix: sum(n for (pp, k), n in _USES.items() if pp == p and k.startswith(prefix))
PAT = {"session": {"login": "o@x", "pat": "tok1"}, "tenant_id": "sb"}


def status(fn):
    try:
        fn()
        return 200
    except HTTPException as e:
        return e.status_code


STORE["prp_000000000aaa"] = {"id": "prp_000000000aaa", "status": "applying", "token_id": "tok1",
                             "risk": "high", "proposal": {"ops": [op()]}}
PID["v"] = "prp_000000000aaa"
DRAFT = {"_rev": 4, "globalColor": "#111111", "sections": [
    {"id": "s1", "label": "Work", "subs": [{"id": "x_orders"}, {"id": "x_pay"}]}]}
AFTER = dict(DRAFT, sections=[{"id": "s1", "label": "Work", "subs": [{"id": "x_pay"}]}],
             deletePagesOnPublish=["x_orders"])


def menu_save(body, queue=("x_orders",)):
    return status(lambda: g.guard_sidebar_save(PAT, list(queue), body, stored=lambda: DRAFT))


for what, body in (("another section", dict(AFTER, sections=AFTER["sections"] + [{"id": "new"}])),
                   ("another page gone", dict(AFTER, sections=[dict(AFTER["sections"][0], subs=[])])),
                   ("another colour", dict(AFTER, globalColor="#222222")),
                   ("a setting dropped", {k: v for k, v in AFTER.items() if k != "globalColor"})):
    check("NEG page.delete: a menu with %s -> 403" % what, menu_save(body) == 403)
check("menu save under a page.delete lock passes, queueing that page", menu_save(AFTER) == 200)
check("NEG queueing ANOTHER page -> 403", status(lambda: g.guard_sidebar_save(PAT, ["x_orders", "x_pay"])) == 403)
STORE["prp_000000000bbb"] = {"id": "prp_000000000bbb", "status": "applying", "token_id": "tok1",
                             "proposal": {"ops": [{"kind": "sidebar.save", "target": {"menu": "s"}, "payload": {}}]}}
PID["v"] = "prp_000000000bbb"
check("a sidebar.save proposal saves the menu (its approved payload, T2438)",
      status(lambda: g.guard_sidebar_save(PAT, [], {})) == 200)
check("NEG ...but may queue NO page for deletion", status(lambda: g.guard_sidebar_save(PAT, ["x_orders"])) == 403)
PID["v"] = None
check("NEG bare token menu save -> 403", status(lambda: g.guard_sidebar_save(PAT, [])) == 403)

print("[D] page.view.save")
PAGE = {"_v": 3, "views": [{"id": "v1", "label": "A", "sections": []}, {"id": "v2", "label": "B", "sections": []}]}
cfg, path, vid = bp.splice("page.view.save", PAGE, {"pageId": "p", "viewId": "v3", "after": "v1"},
                           {"id": "v3", "label": "C", "sections": []})
check("a new view goes after its sibling", [v["id"] for v in cfg["views"]] == ["v1", "v3", "v2"] and path == "$.views[1]",
      (cfg, path))
cfg, path, _v = bp.splice("page.view.save", PAGE, {"pageId": "p", "viewId": "v2"}, {"label": "B2", "sections": []})
check("an existing view is replaced in place", cfg["views"][1] == {"id": "v2", "label": "B2", "sections": []}
      and path == "$.views[1]", cfg)
cfg, path, _v = bp.splice("page.view.save", PAGE, {"pageId": "p", "viewId": "v1", "remove": True}, None)
check("remove takes exactly that view, nothing left to validate", [v["id"] for v in cfg["views"]] == ["v2"]
      and path is None, cfg)
check("...and the stored config is not modified", len(PAGE["views"]) == 2)
try:
    bp.splice("page.view.save", {"views": [{"id": "v1"}]}, {"pageId": "p", "viewId": "v1", "remove": True}, None)
    check("the ONLY view is never removed", False)
except bp.PartialError as e:
    check("the ONLY view is never removed (points at page.delete)", "page.delete" in str(e), e)
try:
    bp.splice("page.view.save", PAGE, {"pageId": "p", "viewId": "v9", "remove": True}, None)
    check("removing a view that is not there is refused", False)
except bp.PartialError as e:
    check("removing a view that is not there is refused", "nothing to remove" in str(e), e)
check("page.view.save is a partial kind expanded to page.save",
      bp.PARTIAL_KINDS.get("page.view.save", ("",))[0] == "page.save")

print()
if FAILS:
    print("FAILED %d: %s" % (len(FAILS), FAILS))
    sys.exit(1)
print("page.delete / page.view.save OK")
