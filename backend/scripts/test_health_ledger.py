#!/usr/bin/env python3
# SPDX-License-Identifier: AGPL-3.0-or-later
"""
Regression guard for the T1149 S3 health ledger + producer.
Run: cd /path/to/edablo && python3 backend/scripts/test_health_ledger.py

Pins the PURE decisions -- WHAT counts as "the same breakage" and WHAT the owner
is told. The PG side (upsert / resolve / re-arm) is covered by a live pass, not
here (no DB, no network in this test).

Covered:
  issue_key -- identity is GRADE-FREE. This is the whole dedup claim: Baserow can
               lose a dead target's name on a later write, flipping the same
               broken field from error to warn. If the grade were part of the
               key, that flip would read as a brand-new problem and notify a
               second time about a breakage nobody touched -- the exact failure
               mode a dedup ledger exists to prevent.
  issue_key -- and it still SEPARATES different fields, tables and domains, so
               the dedup cannot swallow a genuinely different issue.
  _title/_body -- the sentences that land in the bell, including the branch where
               the deleted field's name was never kept (the warn grade). That
               branch must not print "references deleted field " with a blank.
  S4 domains -- webhook and automation identity + wording. The webhook key must
               come from its ID, not its name: keying on the name would turn a
               RENAME into "the old one is fixed and a new one broke", i.e. two
               wrong notifications for a change that broke nothing.
"""
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__)))))
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

from backend.health_ledger import issue_key            # noqa: E402
from health_scan_sweep import _title, _body            # noqa: E402

failed = 0


def ok(name, cond):
    global failed
    if cond:
        print("  ok  " + name)
    else:
        failed += 1
        print("FAIL  " + name)


def iss(**kw):
    base = {"domain": "field", "code": "broken_reference", "severity": "error",
            "table_id": 868, "table_name": "Rejestr", "field_key": "field_9165",
            "title": "Suma", "detail": {"broken_of": ["Stawka"]}}
    base.update(kw)
    return base


# --- identity is grade-free -------------------------------------------------
named   = iss()
unnamed = iss(code="broken_reference_unnamed", severity="warn", detail={"broken_of": []})
ok("same field, error vs warn -> SAME key", issue_key(named) == issue_key(unnamed))
ok("key does not mention the grade",
   "error" not in issue_key(named) and "warn" not in issue_key(unnamed))
ok("title/detail changes do not move the key",
   issue_key(iss(title="Renamed", detail={"broken_of": ["X", "Y"]})) == issue_key(named))

# --- but it still separates real differences --------------------------------
ok("different field -> different key", issue_key(iss(field_key="field_1")) != issue_key(named))
ok("different table -> different key", issue_key(iss(table_id=869)) != issue_key(named))
ok("different domain -> different key", issue_key(iss(domain="webhook")) != issue_key(named))

# --- wording ----------------------------------------------------------------
ok("title names the field and the table",
   _title(named) == "Broken field: Suma (Rejestr)")
ok("title falls back to the table id when the name is missing",
   "table 868" in _title(iss(table_name=None)))
ok("title falls back to the field key when the title is missing",
   "field_9165" in _title(iss(title=None)))
ok("body names the single dead target",
   "deleted field Stawka" in _body(named))
ok("body pluralises several dead targets",
   "deleted fields Stawka, Kurs" in _body(iss(detail={"broken_of": ["Stawka", "Kurs"]})))
ok("unnamed grade never prints a blank target",
   "name was not kept" in _body(unnamed) and "deleted field " not in _body(unnamed))
ok("body survives a missing detail block", isinstance(_body(iss(detail=None)), str))

# --- S4: identity for domains that are not a field --------------------------
def wh(**kw):
    base = {"domain": "webhook", "code": "webhook_failing", "severity": "warn",
            "table_id": 868, "table_name": "Rejestr", "field_key": None,
            "entity_key": "webhook:7", "title": "Send to n8n",
            "detail": {"failed_triggers": 3, "active": True, "url": "https://x/y"}}
    base.update(kw)
    return base


def au(**kw):
    base = {"domain": "automation", "code": "automation_last_run_failed",
            "severity": "error", "table_id": None, "table_name": "Panel Automations",
            "field_key": None, "entity_key": "automation:62", "title": "Nightly sync",
            "detail": {"workflow_id": 62, "last_run": "2026-08-18T09:42:05+00:00",
                       "message": "node 3 timed out"}}
    base.update(kw)
    return base


ok("webhook keyed on its id, not its name",
   issue_key(wh()) == issue_key(wh(title="Renamed hook")))
ok("two webhooks on one table stay distinct",
   issue_key(wh(entity_key="webhook:8")) != issue_key(wh()))
ok("webhook and automation never collide",
   issue_key(wh()) != issue_key(au()))
ok("automation key survives a rename",
   issue_key(au()) == issue_key(au(title="Renamed workflow")))
ok("a table-less automation still gets a stable key",
   issue_key(au()) == issue_key(au(table_name="Something else")))

# --- S4: wording -------------------------------------------------------------
ok("webhook title names the hook and its table",
   _title(wh()) == "Webhook failing: Send to n8n (Rejestr)")
ok("automation title does not invent a table",
   _title(au()) == "Automation failing: Nightly sync" and "None" not in _title(au()))
ok("still-active webhook says how many failed",
   "3 failed deliveries" in _body(wh()))
ok("singular delivery reads correctly",
   "1 failed delivery" in _body(wh(detail={"failed_triggers": 1, "active": True})))
ok("switched-off webhook says it stopped firing",
   "switched it off" in _body(wh(detail={"failed_triggers": 9, "active": False}))
   and "no longer firing" in _body(wh(detail={"failed_triggers": 9, "active": False})))
ok("automation body carries when it failed and what Baserow said",
   "2026-08-18 09:42 UTC" in _body(au()) and "node 3 timed out" in _body(au()))
ok("automation body reads as prose, not ISO",
   "T09:42" not in _body(au()))
ok("Baserow's message is terminated so the next sentence does not run into it",
   "node 3 timed out. Open" in _body(au()))
ok("an already-punctuated message is not double-stopped",
   ".." not in _body(au(detail={"last_run": None, "message": "it failed."})))
ok("automation body survives a missing message",
   isinstance(_body(au(detail={"last_run": None})), str))

print()
if failed:
    print("%d FAILED" % failed)
    sys.exit(1)
print("all passed")
