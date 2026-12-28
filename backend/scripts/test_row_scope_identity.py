#!/usr/bin/env python3
# SPDX-License-Identifier: AGPL-3.0-or-later
"""backend/scripts/test_row_scope_identity.py -- T1762.

AN ACCOUNT IS NOT A PERSON, AND THE PANEL HAS TO JOIN THEM.

T1744 made "the caller" exact on a Collaborator / CreatedBy field, because
those hold a real account. Customers do not model people that way. In northwind a
person is a ROW in the tenant's own table and a task points at it with a LINK,
and nothing connects that row to a login -- so the one rule everybody actually
wants, "a foreman sees their own jobs", could not be written on the data as it
exists. T1744 refused such a rule rather than approximate it, because the only
link operator that accepts a name is a SUBSTRING match on the related table's
primary column.

T1762 adds the missing join: the tenant DECLARES which table holds people and
which column carries the login address, and {{currentUser}} on a link to that
table becomes the caller's ROW ID -- `link_row_has <id>`, an equality, exact.

WHAT THIS FILE PINS, and the order matters because it is the whole argument:

  1. RESOLUTION BEATS SUBSTITUTION. Identity runs BEFORE the text pass. If the
     text pass ran first the value would already be a NAME, and a name on a
     link is either dropped (the filter silently WIDENS) or matched as a
     substring (two people sharing a surname see each other). Both were
     measured in T1744 and both are why that pair was refused.
  2. WITHOUT A MAPPING, NOTHING CHANGES -- and nothing is queried. An unmapped
     tenant must behave exactly as it did before this ticket, including
     refusing link rules, and must not pay a lookup to discover that.
  3. EVERY WAY OF NOT KNOWING WHO SOMEBODY IS DENIES. No mapping, a link to a
     different table, an account with no row, two rows claiming one address --
     four different causes, one answer, because a boundary may not distinguish
     between kinds of not-knowing.

Pure python: a stub cursor answers the two queries the path makes (link
metadata, the people lookup) and RAISES on anything else, so a change that
starts reaching for the database elsewhere fails here rather than in
production.

Run: python3 backend/scripts/test_row_scope_identity.py
"""
import json
import os
import shutil
import sys
import tempfile
from types import SimpleNamespace

_ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), "..", ".."))
if _ROOT not in sys.path:
    sys.path.insert(0, _ROOT)

_STRICT = os.environ.get("EDABLO_STRICT_IMPORTS") == "1"

try:
    from backend import people_map as PM
    from backend import row_scope as RS
    from backend import row_scope_store as STORE
    from backend import tenant_paths as TP
except Exception as e:                                  # noqa: BLE001
    print(f"{'FAIL' if _STRICT else 'SKIP'} test_row_scope_identity: "
          f"backend import unavailable ({e})")
    sys.exit(1 if _STRICT else 0)

FAILS = []


def check(name, cond, detail=""):
    if cond:
        print(f"  ok   {name}")
    else:
        print(f"  FAIL {name} {detail}")
        FAILS.append(name)


TENANT = "t1762test"
TASKS = 990100        # the table the rule is on
PEOPLE = 990200       # the tenant's people table
OTHER = 990300        # some other linked table
PERSON_FID = 501      # "Person" -- a link on TASKS
OTHER_FID = 502       # a link on TASKS pointing somewhere else
EMAIL_COL = "field_601"

FIELD_ROWS = [(PERSON_FID, "Person", "linkrowfield"),
              (OTHER_FID, "Supplier", "linkrowfield"),
              (503, "Title", "textfield")]

TMP = tempfile.mkdtemp(prefix="t1762_")


class Cur:
    """Answers exactly the two queries this path may make, and raises on the
    rest -- an unexpected query is a behaviour change, not a detail."""

    def __init__(self, people_rows=(3,), other_mail="textfield"):
        self.other_mail = other_mail
        self.people_rows = list(people_rows)
        self.q = ""
        self.seen = []

    def execute(self, q, params=None):
        self.q = q
        self.seen.append(q.split()[0].upper())
        if "database_linkrowfield" in q or "f.\"primary\"" in q:   # T2659: the target's fields
            return
        if ("database_table_%d" % PEOPLE) in q:
            return
        raise AssertionError("unexpected query: " + q[:90])

    def fetchall(self):
        if "f.\"primary\"" in self.q:
            return [(701, "Name", "textfield", True), (702, "Mail", self.other_mail, False)]
        if "database_linkrowfield" in self.q:
            # (field_id, target_table_id, relation_id, related_field_id, multiple)
            return [(PERSON_FID, PEOPLE, 777, 900, True),
                    (OTHER_FID, OTHER, 778, 901, True)]
        return [(r,) for r in self.people_rows]

    def fetchone(self):
        return None


class Explode_if_used:
    """Proves a cache HIT, by being unusable."""

    def execute(self, *a, **k):
        raise AssertionError("re-queried on a cache hit")

    def fetchall(self):
        raise AssertionError("re-queried on a cache hit")

    def fetchone(self):
        raise AssertionError("re-queried on a cache hit")


def user(email="jan@example.com", roles=("role1",), tenant=TENANT):
    return {"tenant_id": tenant,
            "user": {"name": "Jan Kowalski", "roles": list(roles)},
            "session": {"login": email}}


def rule(field, value, oper="equal"):
    return {"logicalOperator": "and",
            "conditions": [{"id": "c1", "type": "condition", "field": field,
                            "operator": oper, "value": value}]}


def _write_doc(tables=None, identity=None):
    path = os.path.join(TMP, STORE.FILENAME)
    doc = {"version": 1, "tables": tables or {}}
    if identity:
        doc["identity"] = identity
    with open(path, "w", encoding="utf-8") as f:
        json.dump(doc, f)
    st = os.stat(path)
    os.utime(path, (st.st_atime, st.st_mtime + 10))
    STORE._CACHE.clear()
    PM.clear_cache()


MAPPED = {"tableId": PEOPLE, "emailField": EMAIL_COL}
_orig_dir = TP.tenant_settings_dir
try:
    STORE.tenant_settings_dir = lambda tenant_id=None: TMP

    # ── the declaration ────────────────────────────────────────────────
    print("the mapping is DECLARED, and a malformed one is no mapping at all")
    _write_doc(identity=MAPPED)
    check("a good mapping reads back", PM.mapping_for(TENANT) == MAPPED, repr(PM.mapping_for(TENANT)))
    check("is_people_table says yes for it", PM.is_people_table(TENANT, PEOPLE) is True)
    check("and no for another table", PM.is_people_table(TENANT, OTHER) is False)
    _write_doc(identity={"tableId": PEOPLE, "emailField": "Email"})   # not field_<id>
    check("a column that is not field_<id> is dropped", PM.mapping_for(TENANT) == {})
    _write_doc(identity={"tableId": "people", "emailField": EMAIL_COL})
    check("a non-numeric table id is dropped", PM.mapping_for(TENANT) == {})

    print("writing a mapping must not eat the rules, and vice versa")
    _write_doc(tables={str(TASKS): {"role1": rule("Title", "x")}}, identity=MAPPED)
    STORE.set_rule(TENANT, TASKS, "role2", rule("Title", "y"))
    check("the identity survives a rule save", PM.mapping_for(TENANT) == MAPPED,
          repr(PM.mapping_for(TENANT)))
    STORE.set_identity_map(TENANT, PEOPLE, EMAIL_COL)
    check("and the rules survive an identity save",
          set(STORE.rules_for_table(TENANT, TASKS)) == {"role1", "role2"},
          repr(STORE.rules_for_table(TENANT, TASKS)))
    STORE.set_identity_map(TENANT, None, None)
    check("clearing the mapping leaves the rules", "role1" in STORE.rules_for_table(TENANT, TASKS))
    check("and the mapping is gone", PM.mapping_for(TENANT) == {})

    # ── the lookup ─────────────────────────────────────────────────────
    print("the account resolves to ONE row, by login, never by name")
    _write_doc(identity=MAPPED)
    check("the caller's row id", PM.row_id_for(Cur([3]), TENANT, user()) == 3)
    PM.clear_cache()
    check("no row -> None (deny), not a guess", PM.row_id_for(Cur([]), TENANT, user()) is None)
    PM.clear_cache()
    check("TWO rows for one address -> None, never 'pick the first'",
          PM.row_id_for(Cur([3, 9]), TENANT, user()) is None)
    PM.clear_cache()
    check("an account with no e-mail -> None",
          PM.row_id_for(Cur([3]), TENANT, {"tenant_id": TENANT, "user": {}, "session": {}}) is None)
    _write_doc(identity=None)
    check("no mapping -> None", PM.row_id_for(Cur([3]), TENANT, user()) is None)

    # ── rule 1: resolution beats substitution ──────────────────────────
    print("a link to the MAPPED people table compiles to link_row_has <row id>")
    _write_doc(identity=MAPPED)
    tree, unres = RS.resolve_identity_leaves(
        Cur([3]), TASKS, rule("field_%d" % PERSON_FID, "{{currentUser}}", "link_row_has"),
        user(), FIELD_ROWS)
    leaf = tree["conditions"][0]
    check("nothing is left unresolved", unres == [], repr(unres))
    check("the value became a ROW ID, not a name", json.loads(leaf["value"]) == [{"id": 3}],
          repr(leaf["value"]))
    check("the operator is link_row_has", leaf["operator"] == "link_row_has", repr(leaf))
    check("'Jan Kowalski' appears NOWHERE in it -- that is the whole point",
          "Jan" not in json.dumps(tree), json.dumps(tree))

    print("the cache is per (tenant, e-mail), and a changed mapping must not be served from it")
    PM.clear_cache()
    check("first lookup", PM.row_id_for(Cur([3]), TENANT, user()) == 3)
    check("second lookup does not re-query (a raising cursor is fine)",
          PM.row_id_for(Explode_if_used(), TENANT, user()) == 3)
    PM.clear_cache(TENANT)
    check("clear_cache(tenant) drops it", PM.row_id_for(Cur([7]), TENANT, user()) == 7)

    print("a link to ANOTHER table is not an identity, and says which problem it is")
    _t, unres = RS.resolve_identity_leaves(
        Cur([3]), TASKS, rule("field_%d" % OTHER_FID, "{{currentUser}}", "link_row_has"),
        user(), FIELD_ROWS)
    check("reported unresolved", len(unres) == 1, repr(unres))
    check("and the reason names the cause",
          "does not point at the mapped people table" in unres[0][1], repr(unres))

    print("mapped table, but this account has no row there")
    PM.clear_cache()   # the id is cached per (tenant, e-mail) -- see the TTL note
    _t, unres = RS.resolve_identity_leaves(
        Cur([]), TASKS, rule("field_%d" % PERSON_FID, "{{currentUser}}", "link_row_has"),
        user(), FIELD_ROWS)
    check("reported unresolved", len(unres) == 1, repr(unres))
    check("and the reason is the OTHER one", "no people row" in unres[0][1], repr(unres))

    print("probe mode: the OWNER saving a rule need not be a person in the table")
    # Measured on beta 2026-09-19 and it refused a correct rule: the dry run
    # resolved identity as the SAVER, and an owner writing a rule for
    # technicians has no reason to be a row in the customer's staff table.
    # Save-time must judge the RULE, not the author.
    _write_doc(identity=MAPPED)
    stranger = user("owner-not-a-person@example.com")
    _t, unres = RS.resolve_identity_leaves(
        Cur([]), TASKS, rule("field_%d" % PERSON_FID, "{{currentUser}}", "link_row_has"),
        stranger, FIELD_ROWS)
    check("without probe it is unresolved (read path denies)", len(unres) == 1, repr(unres))
    probed, unres_p = RS.resolve_identity_leaves(
        Cur([]), TASKS, rule("field_%d" % PERSON_FID, "{{currentUser}}", "link_row_has"),
        stranger, FIELD_ROWS, probe=True)
    check("with probe the rule is accepted for checking", unres_p == [], repr(unres_p))
    check("and the placeholder matches NO row, so nothing is widened",
          json.loads(probed["conditions"][0]["value"]) == [{"id": 0}],
          repr(probed["conditions"][0]["value"]))
    PM.clear_cache()
    _t, unres_other = RS.resolve_identity_leaves(
        Cur([3]), TASKS, rule("field_%d" % OTHER_FID, "{{currentUser}}", "link_row_has"),
        stranger, FIELD_ROWS, probe=True)
    check("probe does NOT excuse a link pointing at another table",
          len(unres_other) == 1, repr(unres_other))

    # ── T2482: a WIDGET filter's "me" for a caller with no people row ──
    # demo-rental's "Mechanic = me OR Mechanic stand-in = my e-mail" is opened
    # by accounts that are no Employees row (the owner, the shots login, the
    # public visitor). That is a fact about the account, not a defect: it must
    # not become a NAME ('Anna Lewis' -> JSONDecodeError #388, dropped operand
    # #402) nor file an ERROR (#400-#403). A link to the wrong table still must.
    print("T2482: widget filter, caller has no people row -> empty operand, nothing filed")
    from backend import filters_sql as FS
    from backend import filter_ops as FO
    filed = []
    _orig_sw = RS.swallow
    _orig_fs_sw, _orig_fo_sw = FS.swallow, FO.swallow
    RS.swallow = lambda where, **k: filed.append(where)
    FS.swallow = lambda where, **k: filed.append(where)
    FO.swallow = lambda where, **k: filed.append(where)
    try:
        _write_doc(identity=MAPPED)
        PM.clear_cache()
        widget = {"logicalOperator": "and", "conditions": [{
            "id": "g", "type": "group", "logicalOperator": "or", "conditions": [
                {"id": "a", "type": "condition", "field": "field_%d" % PERSON_FID,
                 "operator": "link_row_has", "value": "{{currentUser}}"},
                {"id": "b", "type": "condition", "field": "field_503",
                 "operator": "equal", "value": "{{currentUser.email}}"}]}]}
        out = RS.widget_filter_identity(Cur([]), TASKS, widget, user(), FIELD_ROWS)
        me = out["conditions"][0]["conditions"][0]
        check("the link leaf's operand is EMPTY, not the caller's name",
              me["value"] == "", repr(me))
        check("the e-mail leaf is left for the text pass",
              out["conditions"][0]["conditions"][1]["value"] == "{{currentUser.email}}")
        check("the caller's widget tree is not mutated", widget["conditions"][0]["conditions"][0]["value"]
              == "{{currentUser}}")
        check("an empty operand yields no ids and files nothing", FS._link_ref_ids("") == [] and not filed,
              repr(filed))
        FO.warn_dropped(FS._log, "filters_sql", me, "link_row_has", why="no builder")
        check("and dropping it is not filed as a defect (T2423)", not filed, repr(filed))
        check("before T2482 a NAME here was filed twice",
              FS._link_ref_ids("Anna Lewis") == [] and "filters_sql._link_ref_ids.json" in filed,
              repr(filed))
        filed.clear()
        PM.clear_cache()
        RS.widget_filter_identity(Cur([3]), TASKS, rule("field_%d" % OTHER_FID, "{{currentUser}}",
                                                        "link_row_has"), user(), FIELD_ROWS)
        check("a link to ANOTHER table is still filed",
              filed == ["row_scope.widget_filter_identity_unresolved"], repr(filed))

        # T2659: a SECOND list of people (a template in a workspace that has its own).
        filed.clear()
        RS.widget_filter_identity(Cur([3]), TASKS, rule("field_%d" % OTHER_FID, "{{currentUser}}",
                                                        "link_row_has"), user(), FIELD_ROWS)
        check("T2659: and filed ONCE, not on every read", not filed, repr(filed))
        for op in ("link_row_has", "link_row_has_not", "link_row_is_exactly", "link_row_has_only", "equal"):
            RS._ME_SAID.clear()
            filed.clear()
            src = rule("field_%d" % OTHER_FID, "{{currentUser}}", op)
            out = RS.widget_filter_identity(Cur([3], other_mail="emailfield"), TASKS, src, user(), FIELD_ROWS)
            leaf = out["conditions"][0]
            check("T2659: %s on a second people list -> empty, same operator, nothing filed" % op,
                  leaf["value"] == "" and leaf["operator"] == op and not filed, repr((leaf, filed)))
            sqls = []
            for value in ("Jan Kowalski", ""):
                c = SimpleNamespace(oper=FO.canonical_op(op), val=value, tid=TASKS, fid=OTHER_FID,
                                    link_meta=lambda: (OTHER, 778, 901))
                sqls.append(FS._link_set(c))
            check("T2659: %s -- the SQL for the name and for nothing is the same" % op, sqls[0] == sqls[1], repr(sqls))
        filed.clear()
        out = RS.widget_filter_identity(Cur([3], other_mail="emailfield"), TASKS,
                                        rule("field_%d" % OTHER_FID, "{{currentUser}}", "link_row_contains"),
                                        user(), FIELD_ROWS)
        check("T2659: an operator that compares the NAME keeps it (it filters today)",
              out["conditions"][0]["value"] == "{{currentUser}}" and not filed, repr(out))
        # T2667: the one function every reader of a widget filter calls (JSON text in and out).
        def settled(cur, fid, op="link_row_has", who=None):
            src = json.dumps(rule("field_%d" % fid, "{{currentUser}}", op))
            return json.loads(RS.settle_me(cur, TASKS, src, who or user(), FIELD_ROWS))["conditions"][0]
        PM.clear_cache()
        check("T2667: settle_me gives a linked person their ROW ID",
              json.loads(settled(Cur([3]), PERSON_FID)["value"]) == [{"id": 3}] and not filed, repr(filed))
        PM.clear_cache()
        check("T2667: a person without a row -> an empty operand, never the name",
              settled(Cur([]), PERSON_FID)["value"] == "" and not filed, repr(filed))
        check("T2667: a second people list -> an empty operand too",
              settled(Cur([3], other_mail="emailfield"), OTHER_FID)["value"] == "" and not filed, repr(filed))
        check("T2667: no caller -> the condition matches nothing",
              json.loads(RS.settle_me(Cur([3]), TASKS, json.dumps(rule("field_503", "{{currentUser}}", "equal")), None,
                                      FIELD_ROWS))["conditions"][0]["operator"] == "always_false")
        filed.clear()
        PM.clear_cache()
        out = RS.widget_filter_identity(Cur([3]), TASKS, rule("field_%d" % PERSON_FID, "{{currentUser}}",
                                                              "link_row_has"), user(), FIELD_ROWS)
        check("a caller WITH a row still gets the row id, nothing filed",
              json.loads(out["conditions"][0]["value"]) == [{"id": 3}] and not filed, repr(filed))
    finally:
        RS.swallow, FS.swallow, FO.swallow = _orig_sw, _orig_fs_sw, _orig_fo_sw

    # ── rule 2: an unmapped tenant is untouched, and unqueried ─────────
    print("without a mapping: unchanged behaviour AND no database lookup")
    _write_doc(identity=None)

    class Explode:
        def execute(self, *a, **k):
            raise AssertionError("queried the database with no mapping configured")
        def fetchall(self):
            raise AssertionError("queried the database with no mapping configured")
        def fetchone(self):
            raise AssertionError("queried the database with no mapping configured")

    tree, unres = RS.resolve_identity_leaves(
        Explode(), TASKS, rule("field_%d" % PERSON_FID, "{{currentUser}}", "link_row_has"),
        user(), FIELD_ROWS)
    check("the tree is handed back untouched", tree["conditions"][0]["value"] == "{{currentUser}}")
    check("nothing is reported unresolved -- the exactness check owns this case", unres == [])
    check("and the cursor was never touched", True)

    # ── rule 3: every not-knowing denies, end to end ───────────────────
    print("end to end: the rule DENIES for every way of not knowing who this is")
    for label, ident, cur_rows, field in (
            ("no mapping",              None,   [3], PERSON_FID),
            ("link to another table",   MAPPED, [3], OTHER_FID),
            ("account has no row",      MAPPED, [],  PERSON_FID),
            ("two rows, one address",   MAPPED, [3, 9], PERSON_FID)):
        _write_doc(tables={str(TASKS): {"role1": rule("field_%d" % field,
                                                      "{{currentUser}}", "link_row_has")}},
                   identity=ident)
        sql, _p = RS.row_scope_where(Cur(cur_rows), TASKS, user(), FIELD_ROWS)
        check("%s -> deny" % label, sql == RS.DENY_SQL, repr(sql))

    print("and it does NOT deny when it genuinely knows")
    _write_doc(tables={str(TASKS): {"role1": rule("field_%d" % PERSON_FID,
                                                  "{{currentUser}}", "link_row_has")}},
               identity=MAPPED)
    sql, params = RS.row_scope_where(Cur([3]), TASKS, user(), FIELD_ROWS)
    check("a real fragment is produced", sql not in ("", RS.DENY_SQL), repr(sql))
    check("it is an EXISTS over the link junction, bound to the row id",
          "EXISTS" in sql and 3 in params, "%r %r" % (sql, params))

    print("two different accounts get two different row ids from ONE rule")
    PM.clear_cache()
    a_params = RS.row_scope_where(Cur([3]), TASKS, user("a@example.org"), FIELD_ROWS)[1]
    PM.clear_cache()
    b_params = RS.row_scope_where(Cur([9]), TASKS, user("b@example.org"), FIELD_ROWS)[1]
    check("different bound ids", a_params != b_params and 3 in a_params and 9 in b_params,
          "%r vs %r" % (a_params, b_params))
finally:
    STORE.tenant_settings_dir = _orig_dir
    PM.clear_cache()
    shutil.rmtree(TMP, ignore_errors=True)

print()
if FAILS:
    print(f"FAIL test_row_scope_identity: {len(FAILS)} check(s) failed: {', '.join(FAILS)}")
    sys.exit(1)
print("PASS test_row_scope_identity")
