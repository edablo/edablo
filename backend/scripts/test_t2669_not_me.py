#!/usr/bin/env python3
# SPDX-License-Identifier: AGPL-3.0-or-later
"""T2669 -- "not me" on a link to the people table means everybody else's rows.

row_scope.resolve_identity_leaves wrote the operator link_row_has whatever the filter
said, so "has none of me" showed MY records. The window that picks a linked record did
not resolve "me" to a person at all, so an option filter with "me" offered everything.

The schema reads are stubs; the compiled SQL itself runs in SQLite over six rows, so
NOT EXISTS, an empty link and a second person on one row answer for real.

T2730 (the maintainer, 2026-12-30): a role rule and the widget boundary read "not me" the same way,
and "is exactly me" / "has only me" leave out a record shared with somebody else. The last
part pins that, and that a person without a row in the people list is still denied.

Run: python3 backend/scripts/test_t2669_not_me.py
"""
import json
import os
import shutil
import sqlite3
import sys
import tempfile

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
sys.path.insert(0, ROOT)
DATA = tempfile.mkdtemp(prefix="t2669-")
os.environ["PANEL_DATA_DIR"] = DATA

from backend import link_scope as LS                            # noqa: E402
from backend import people_map as PM                            # noqa: E402
from backend import row_scope as RS                             # noqa: E402
from backend import row_scope_store as STORE                    # noqa: E402
from backend import sql_ident as SID                            # noqa: E402
from backend import widget_scope as WS                          # noqa: E402

FAILS = []


def check(name, cond, detail=""):
    print("  %s %s %s" % ("ok  " if cond else "FAIL", name, "" if cond else detail))
    if not cond:
        FAILS.append(name)


TASKS, PEOPLE, STAFF, HOST = 990100, 990200, 990300, 990400      # STAFF: a second list of people
FIELDS = {TASKS: [(501, "Assignee", "linkrowfield", False), (502, "Crew", "linkrowfield", False),
                  (504, "Mail", "textfield", True)],
          PEOPLE: [(601, "Email", "emailfield", True)], STAFF: [(701, "E-mail", "emailfield", True)],
          HOST: [(801, "Task", "linkrowfield", False)]}
ROWS3 = [f[:3] for f in FIELDS[TASKS]]
LINKS = [(501, PEOPLE, 777, 900, True), (502, STAFF, 778, 901, True)]
PERSON_ROW = {"jan@x": 3, "eva@x": 4}
# task -> the people on it. 5 is shared, 6 is nobody's.
ASSIGNED = {1: [3], 2: [3], 3: [4], 4: [5], 5: [3, 4], 6: []}
EVERY = set(ASSIGNED)

DB = sqlite3.connect(":memory:")
DB.execute('CREATE TABLE "database_table_%d" (id INTEGER, trashed BOOLEAN)' % TASKS)
DB.executemany('INSERT INTO "database_table_%d" VALUES (?, 0)' % TASKS, [(i,) for i in ASSIGNED])
for fid, target, rel, twin, _m in LINKS:
    src, dst = SID.link_relation_cols(TASKS, target, fid, twin)
    DB.execute('CREATE TABLE "%s" ("%s" INTEGER, "%s" INTEGER)' % (SID.rel(rel), src, dst))
    DB.executemany('INSERT INTO "%s" VALUES (?, ?)' % SID.rel(rel), [(t, p) for t, ps in ASSIGNED.items() for p in ps])


def run(sql, params):
    """The ids the compiled fragment (' AND ...', base table aliased t) lets through."""
    q = 'SELECT t.id FROM "database_table_%d" t WHERE NOT t.trashed%s' % (TASKS, sql)
    return {r[0] for r in DB.execute(q.replace("%s", "?"), params)}


class Cur:
    """The schema reads and the people lookup; anything else is a changed behaviour."""

    def execute(self, q, params=None):
        self.q, self.p = q, list(params or [])

    def fetchall(self):
        q, p = self.q, self.p
        if 'f."primary"' in q:
            return FIELDS[p[0]]
        if "link_row_limit_selection_view_id" in q:
            return [(TASKS, None)]
        if "database_linkrowfield" in q:
            return LINKS
        if "database_table_%d" % PEOPLE in q and "lower(" in q:
            return [(PERSON_ROW[p[0]],)] if p[0] in PERSON_ROW else []
        raise AssertionError("unexpected query: " + q[:120])

    def fetchone(self):
        r = self.fetchall()
        return r[0] if r else None


def user(login, name="Jan Kowalski", role="owner"):
    return {"tenant_id": "t2669", "user": {"name": name, "roles": [role], "role": role}, "session": {"login": login}}


ME = "{{currentUser}}"


def tree(op, field="field_501", value=ME, key="operator"):
    return {"logicalOperator": "and", "conditions": [{"id": "c", "type": "condition", "field": field, "operator": op, "value": value}]
            if key == "operator" else [{"field": field, "type": op, "value": value}]}


def write_rules(tables):
    with open(os.path.join(DATA, STORE.FILENAME), "w", encoding="utf-8") as fh:
        json.dump({"version": 1, "tables": tables, "identity": {"tableId": PEOPLE, "emailField": "field_601"}}, fh)
    STORE._CACHE.clear()
    PM.clear_cache()


STORE.tenant_settings_dir = lambda tenant_id=None: DATA


def table(t, who):
    PM.clear_cache()
    return run(*RS.scoped_where(Cur(), TASKS, json.dumps(t), ROWS3, who))


LS.require_field_in_table = lambda *a: None
LS._perm_field_blocked = lambda *a: set()
LS._link_display_col = lambda *a: ("field_504", None)


def picker(lf, who):
    PM.clear_cache()
    LS._perm_link_filter = lambda *a, **k: lf
    _tid, _label, sql, params = LS.link_candidate_scope(Cur(), who, HOST, 801)
    return run(sql.replace(" AND id IN", " AND t.id IN"), params)


try:
    write_rules({})
    JAN, EVA, BOSS = user("jan@x"), user("eva@x", "Eva"), user("boss@x", "Boss")
    NOT_OPS = ("link_row_has_not", "link_row_not_contains", "not_equal", "contains_not", "doesnt_contain_word", "nanyof")
    STRICT = ("link_row_is_exactly", "link_row_has_only")
    print("the table (every reader of settle_me)")
    for who, mine in ((JAN, {1, 2, 5}), (EVA, {3, 5})):
        login = who["session"]["login"]
        check("%s: me" % login, table(tree("link_row_has"), who) == mine, table(tree("link_row_has"), who))
        for op in NOT_OPS:
            got = table(tree(op), who)
            check("%s: not me (%s) = all the others, the empty link too" % (login, op), got == EVERY - mine, got)
            check("%s: not me (%s), the envelope spelling" % (login, op), table(tree(op, key="type"), who) == EVERY - mine)
        got = table(tree("link_row_is_not_exactly"), who)
        want = EVERY - {i for i in mine if len(ASSIGNED[i]) == 1}
        check("%s: is not exactly me keeps the shared row" % login, got == want, got)
    for op in ("link_row_contains", "equal", "link_row_has_all_of"):
        check("me, %s: as before" % op, table(tree(op), JAN) == {1, 2, 5}, table(tree(op), JAN))
    for op in STRICT:
        for who, alone in ((JAN, {1, 2}), (EVA, {3})):
            got = table(tree(op), who)
            check("%s: %s me leaves out the shared row and the empty link" % (who["session"]["login"], op), got == alone, got)
    check("a person without a row: nothing is theirs, so 'not me' is every row",
          all(table(tree(op), BOSS) == EVERY for op in NOT_OPS))
    check("the workspace's OWN people list: 'has none of me' is skipped, as 'me' is (T2659)",
          table(tree("link_row_has_not", "field_502"), JAN) == EVERY == table(tree("link_row_has", "field_502"), JAN))

    print("the window that picks a linked record")
    check("CONTROL no option filter: every row", picker(None, JAN) == EVERY)
    check("me", picker(tree("link_row_has"), JAN) == {1, 2, 5}, picker(tree("link_row_has"), JAN))
    check("me, another person", picker(tree("link_row_has"), EVA) == {3, 5})
    check("not me", picker(tree("link_row_has_not"), JAN) == {3, 4, 6}, picker(tree("link_row_has_not"), JAN))
    check("a person without a row: the filter is skipped, as in a table", picker(tree("link_row_has"), BOSS) == EVERY)

    print("who may read what: a role rule and the widget boundary say the same as the filter (T2730)")
    WANT = {**{op: {3, 4, 6} for op in NOT_OPS}, "link_row_is_not_exactly": {3, 4, 5, 6},
            **{op: {1, 2} for op in STRICT}, "link_row_has": {1, 2, 5}, "link_row_contains": {1, 2, 5}}
    for op, want in WANT.items():
        write_rules({str(TASKS): {"role1": tree(op)}})
        tech, nobody = user("jan@x", role="role1"), user("boss@x", "Boss", role="role1")
        got = run(*RS._rules_where(Cur(), TASKS, tech, ROWS3))
        check("role rule %s" % op, got == want, got)
        PM.clear_cache()
        frag, params = WS._compile_as_boundary(Cur(), TASKS, tree(op), tech, ROWS3)
        got = run(" AND " + frag, params)
        check("widget boundary %s" % op, got == want, got)
        PM.clear_cache()
        check("role rule %s, no row in the people list: denied" % op,
              RS._rules_where(Cur(), TASKS, nobody, ROWS3)[0] == RS.DENY_SQL)
        PM.clear_cache()
        frag, params = WS._compile_as_boundary(Cur(), TASKS, tree(op), nobody, ROWS3)
        check("widget boundary %s, no row in the people list: no rows" % op,
              not frag or run(" AND " + frag, params) == set(), (frag, params))
        PM.clear_cache()
        check("role rule %s on another list of people: denied" % op,
              (write_rules({str(TASKS): {"role1": tree(op, "field_502")}}),
               RS._rules_where(Cur(), TASKS, tech, ROWS3)[0])[1] == RS.DENY_SQL)
    PM.clear_cache()
    frag, params = WS._compile_as_widget(Cur(), TASKS, tree("link_row_has_not"), JAN, ROWS3)
    check("the owner's preview counts what the widget shows", run(" AND " + frag, params) == {3, 4, 6}, frag)
finally:
    shutil.rmtree(DATA, ignore_errors=True)

print("FAILED (%d): %s" % (len(FAILS), FAILS) if FAILS else "all ok")
sys.exit(1 if FAILS else 0)
