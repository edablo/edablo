#!/usr/bin/env python3
# SPDX-License-Identifier: AGPL-3.0-or-later
"""backend/scripts/test_row_scope_fail_closed.py -- T1744.

THE ROW BOUNDARY, AND THE FIVE WAYS IT COULD FAIL OPEN.

A row-visibility boundary is only worth the name if EVERY way it can fail
answers "no rows". The interesting direction is not "does the filter work" --
that is filters_sql's problem and filters_sql has its own tests -- it is what
happens when the rule cannot be applied. Five of those, and each one reads, in
code, exactly like the permissive answer:

  a. the rules file exists and will not parse   -> RowScopeUnreadable, then 503
  b. the rule names a field that no longer exists. filters_sql DROPS unknown
     fields (deliberately, T1155) and an empty WHERE fragment is "no
     restriction", so the one-condition rule "Owner = {{currentUser}}" on a
     renamed column would open the whole table                     -> DENY
  c. {{currentUser}} on a request with no resolvable identity. Substituted to
     '' it becomes `Owner = ''`, which matches every UNASSIGNED row -- a rule
     meant to narrow to one person WIDENS                          -> DENY
  d. the table is scoped and the caller holds no role at all       -> DENY
  e. no caller at all, or one with no tenant. tenant_paths resolves a missing
     tenant id to the DEFAULT tenant, so the permissive branch answers with
     ANOTHER tenant's rules -- none, in the usual case                -> DENY

Plus the three model rules that must NOT deny, because a boundary that is too
tight gets switched off and then protects nothing:

  1. a table with no rules is unrestricted, and so is a role with no rule on it
  2. the owner is never scoped, View-As included
  3. two roles OR, and one unrestricted role opens the table

Pure python: the compiler paths under test are text/number conditions, which
need no database, so the cursor here RAISES if anything reaches for one.

Run: python3 backend/scripts/test_row_scope_fail_closed.py
"""
import json
import os
import shutil
import sys
import tempfile

_ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), "..", ".."))
if _ROOT not in sys.path:
    sys.path.insert(0, _ROOT)

_STRICT = os.environ.get("EDABLO_STRICT_IMPORTS") == "1"

try:
    # KL-184: through the PACKAGE -- these modules use relative imports.
    from backend import row_scope as RS
    from backend import row_scope_store as STORE
    from backend import user_tokens as UT
    from backend import tenant_paths as TP
except Exception as e:                                  # noqa: BLE001
    print(f"{'FAIL' if _STRICT else 'SKIP'} test_row_scope_fail_closed: "
          f"backend import unavailable ({e})")
    sys.exit(1 if _STRICT else 0)

FAILS = []


def check(name, cond, detail=""):
    if cond:
        print(f"  ok   {name}")
    else:
        print(f"  FAIL {name} {detail}")
        FAILS.append(name)


class NoDbCursor:
    """Raises on any use -- every rule under test compiles without a DB."""

    def execute(self, *a, **k):
        raise AssertionError("cursor touched: " + repr(a[:1]))

    def fetchone(self):
        raise AssertionError("cursor touched (fetchone)")

    def fetchall(self):
        raise AssertionError("cursor touched (fetchall)")


TID = 999101
TENANT = "t1744test"
TMP = tempfile.mkdtemp(prefix="t1744rs_")

FIELD_ROWS = [
    (201, "Owner", "textfield"),
    (202, "Status", "textfield"),
]


def rule(field, value, oper="eq"):
    return {"filter_type": "AND",
            "filters": [{"type": "condition", "field": field,
                         "operator": oper, "value": value}],
            "groups": []}


def user(roles, name="Jan Kowalski", login="jan@example.com", tenant=TENANT):
    return {"tenant_id": tenant,
            "user": {"name": name, "roles": roles},
            "session": {"login": login}}


def _write_rules(tables):
    path = os.path.join(TMP, STORE.FILENAME)
    with open(path, "w", encoding="utf-8") as f:
        json.dump({"version": 1, "tables": tables}, f)
    st = os.stat(path)
    os.utime(path, (st.st_atime, st.st_mtime + 10))   # defeat mtime granularity
    STORE._CACHE.clear()


def _write_raw(text):
    path = os.path.join(TMP, STORE.FILENAME)
    with open(path, "w", encoding="utf-8") as f:
        f.write(text)
    st = os.stat(path)
    os.utime(path, (st.st_atime, st.st_mtime + 10))


_orig_dir = TP.tenant_settings_dir
try:
    STORE.tenant_settings_dir = lambda tenant_id=None: TMP

    # ── the token vocabulary ────────────────────────────────────────────
    print("{{currentUser}} resolves to the caller, and refuses when it cannot")
    ident = UT.identity_of(user(["role3"]))
    check("identity reads name from the user and email from the session login",
          ident == {"name": "Jan Kowalski", "email": "jan@example.com"}, repr(ident))
    check("{{currentUser}} -> display name", UT.substitute("{{currentUser}}", ident) == ("Jan Kowalski", True))
    check("{{currentUser.email}} -> login", UT.substitute("{{currentUser.email}}", ident) == ("jan@example.com", True))
    check("{{ currentUser }} with spaces and odd case resolves too",
          UT.substitute("{{ CurrentUser }}", ident)[0] == "Jan Kowalski")
    check("a nameless account falls back to the address",
          UT.substitute("{{currentUser}}", UT.identity("", "a@b.c")) == ("a@b.c", True))
    check("{{currentUser.name}} does NOT fall back -- it is the explicit form",
          UT.substitute("{{currentUser.name}}", UT.identity("", "a@b.c")) == ("", False))
    check("an empty identity REFUSES rather than yielding ''",
          UT.substitute("{{currentUser}}", UT.identity("", "")) == ("", False))
    check("a value with no token is untouched and ok",
          UT.substitute("Aktywne", ident) == ("Aktywne", True))

    print("an unresolvable token in a CLIENT filter narrows that leaf, not the whole filter")
    resolved = json.loads(UT.resolve_filters(json.dumps(
        {"filter_type": "AND", "filters": [
            {"type": "condition", "field": "Owner", "operator": "eq", "value": "{{currentUser}}"},
            {"type": "condition", "field": "Status", "operator": "eq", "value": "Aktywne"}]}),
        UT.identity("", "")))
    check("the broken leaf becomes always_false",
          resolved["filters"][0].get("operator") == "always_false", repr(resolved["filters"][0]))
    check("the sibling leaf is left alone",
          resolved["filters"][1].get("operator") == "eq", repr(resolved["filters"][1]))
    check("a filter with no token is returned byte-identical",
          UT.resolve_filters('{"a":1}', ident) == '{"a":1}')
    check("a malformed envelope carrying a token is passed through, not guessed at",
          UT.resolve_filters('{ {{currentUser}} broken', ident) == '{ {{currentUser}} broken')

    print("the same substitution on a DICT -- the shape the StatTile path passes")
    # router_stat holds its filter as a parsed object, not a string, and answers
    # one tile through either the SQL engine or the Python post-filter. Both had
    # to learn the token or the same saved value would mean two things.
    d_in = {"logicalOperator": "and", "conditions": [
        {"id": "c1", "type": "condition", "field": "Owner",
         "operator": "eq", "value": "{{currentUser}}"}]}
    d_out, d_ok = UT.substitute_tree(d_in, ident, deny_leaf=True)
    check("the dict form resolves too", d_out["conditions"][0]["value"] == "Jan Kowalski", repr(d_out))
    check("and reports success", d_ok is True)
    check("the input is NOT mutated (the caller may still hold it)",
          d_in["conditions"][0]["value"] == "{{currentUser}}")
    d_bad, d_bad_ok = UT.substitute_tree(d_in, UT.identity("", ""), deny_leaf=True)
    check("an unresolvable dict leaf becomes always_false, not ''",
          d_bad["conditions"][0].get("operator") == "always_false" and d_bad_ok is False,
          repr(d_bad["conditions"][0]))

    # ── rule 1: no rule means every row ─────────────────────────────────
    print("rule 1 -- absence of a rule is not absence of access")
    _write_rules({})
    check("no rules file content -> open", RS.rules_for_request(user(["role3"]), TID)[0] == "open")
    _write_rules({str(TID): {"role4": rule("Owner", "x")}})
    check("a rule for ANOTHER role -> open for role3",
          RS.rules_for_request(user(["role3"]), TID)[0] == "open")
    check("a rule on ANOTHER table -> open here",
          RS.rules_for_request(user(["role4"]), TID + 1)[0] == "open")
    _write_rules({str(TID): {"role4": None}})
    check("an explicit null rule -> open", RS.rules_for_request(user(["role4"]), TID)[0] == "open")
    _write_rules({str(TID): {"role4": {"filter_type": "AND", "filters": [], "groups": []}}})
    check("an EMPTY envelope is not a rule -> open",
          RS.rules_for_request(user(["role4"]), TID)[0] == "open")

    # ── rule 2: owner is never scoped ───────────────────────────────────
    print("rule 2 -- the owner writes the rules and is never caught by them")
    _write_rules({str(TID): {"role3": rule("Owner", "{{currentUser}}"),
                             "owner": rule("Owner", "nobody")}})
    check("owner -> open", RS.rules_for_request(user(["owner"]), TID)[0] == "open")
    owner_viewing = user(["owner"])
    owner_viewing["session"]["view_as"] = ["role3"]
    # T1857 reversed E4 here on purpose: a preview that shows rows the role is
    # refused is a preview that lies. The owner in View-As is scoped AS the role
    # (gate_roles), and only narrows -- leaving View-As is the owner again.
    check("owner with View-As role3 is scoped as role3 (T1857: the preview is enforced)",
          RS.rules_for_request(owner_viewing, TID)[0] != "open")
    owner_viewing["session"]["view_as"] = None
    check("owner who left View-As is open again",
          RS.rules_for_request(owner_viewing, TID)[0] == "open")

    # ── rule 3: more roles never see less ───────────────────────────────
    print("rule 3 -- roles OR, and an unrestricted role opens the table")
    _write_rules({str(TID): {"role3": rule("Owner", "a"), "role4": rule("Owner", "b")}})
    mode, trees = RS.rules_for_request(user(["role3", "role4"]), TID)
    check("two restricted roles -> both trees", mode == "rules" and len(trees) == 2, f"{mode} {len(trees)}")
    sql, params = RS.row_scope_where(NoDbCursor(), TID, user(["role3", "role4"]), FIELD_ROWS)
    check("and they compile to an OR", " OR " in sql, sql)
    check("with both operands bound", params == ["a", "b"], repr(params))
    check("holding role5 as well (no rule on this table) opens it outright",
          RS.rules_for_request(user(["role3", "role5"]), TID)[0] == "open")

    print("the happy path narrows and binds")
    _write_rules({str(TID): {"role3": rule("Owner", "{{currentUser}}")}})
    sql, params = RS.row_scope_where(NoDbCursor(), TID, user(["role3"]), FIELD_ROWS)
    check("the fragment is AND-able", sql.startswith(" AND ("), sql)
    check("the field is compiled by id, not interpolated", '"field_201"' in sql, sql)
    check("the caller's own name is the bound parameter", params == ["Jan Kowalski"], repr(params))
    other = RS.row_scope_where(NoDbCursor(), TID, user(["role3"], name="Ewa Nowak"), FIELD_ROWS)[1]
    check("a different caller gets a different parameter -- same rule, two answers",
          other == ["Ewa Nowak"], repr(other))

    # ── rule 4b: a rule that compiles to nothing DENIES ─────────────────
    print("rule 4b -- a rule whose field is gone compiles to NOTHING, which means 'no restriction'")
    _write_rules({str(TID): {"role3": rule("ColumnThatWasRenamed", "x")}})
    sql, params = RS.row_scope_where(NoDbCursor(), TID, user(["role3"]), FIELD_ROWS)
    check("it denies instead", sql == RS.DENY_SQL, repr(sql))
    check("and binds nothing", params == [], repr(params))
    check("sanity: the same tree really does compile to '' in filters_sql",
          RS._build_where_from_br_filters(
              NoDbCursor(), TID, json.dumps(rule("ColumnThatWasRenamed", "x")), FIELD_ROWS)[0] == "")

    print("one broken rule among several still denies -- OR must not rescue it")
    _write_rules({str(TID): {"role3": rule("Owner", "a"),
                             "role4": rule("GoneField", "b")}})
    check("role3+role4 -> deny",
          RS.row_scope_where(NoDbCursor(), TID, user(["role3", "role4"]), FIELD_ROWS)[0] == RS.DENY_SQL)

    print("rule 4b, the half that does NOT announce itself -- a rule keyed by a")
    print("field ID that is gone compiles to SQL for a MISSING COLUMN, not to nothing")
    # Measured on the beta run for T1744: the compiler drops a condition whose
    # field is named by TITLE and not found, but TRUSTS a `field_<id>` and emits
    # `"field_999999"::text = %s`. Postgres then raises on every read of the
    # table for that role -- the boundary holds, as a 500 nobody can diagnose.
    # And the realistic route there is not a typo: it is deleting a field months
    # after the rule was written.
    sanity = RS._build_where_from_br_filters(
        NoDbCursor(), TID, json.dumps(rule("field_999999", "x")), FIELD_ROWS)[0]
    # T1999 closed that half in the compiler too: an id that is not in the
    # catalogue is now dropped like an unknown title, never compiled. The guard
    # below stays -- it is what DENIES, the compiler only declines to 500.
    check("sanity: the compiler no longer emits SQL for the missing column (T1999)",
          'field_999999' not in sanity, repr(sanity))
    check("unknown_field_ids names it", RS.unknown_field_ids(rule("field_999999", "x"), FIELD_ROWS) == [999999])
    check("and says nothing about a field that IS there",
          RS.unknown_field_ids(rule("field_201", "x"), FIELD_ROWS) == [])
    _write_rules({str(TID): {"role3": rule("field_999999", "x")}})
    check("so row_scope DENIES instead of compiling it",
          RS.row_scope_where(NoDbCursor(), TID, user(["role3"]), FIELD_ROWS)[0] == RS.DENY_SQL)

    print("rule 4g -- an AND rule that loses ONE condition is enforced WIDER,")
    print("so losing any condition denies, not just losing them all")
    # Measured 2026-09-19: "GoneTitle = x AND Owner = me" compiles to
    # `"field_201"::text = %s` alone -- a rule of two conditions silently
    # enforced as one. The empty-fragment signature only catches the
    # single-condition case, which is why it read as sufficient.
    two = {"filter_type": "AND", "filters": [
        {"type": "condition", "field": "GoneTitle", "operator": "eq", "value": "x"},
        {"type": "condition", "field": "Owner", "operator": "eq", "value": "me"}], "groups": []}
    partial = RS._build_where_from_br_filters(NoDbCursor(), TID, json.dumps(two), FIELD_ROWS)[0]
    check("sanity: the compiler really does drop one and keep the other",
          '"field_201"' in partial and "GoneTitle" not in partial, repr(partial))
    _write_rules({str(TID): {"role3": two}})
    check("row_scope denies the partly-compiled rule",
          RS.row_scope_where(NoDbCursor(), TID, user(["role3"]), FIELD_ROWS)[0] == RS.DENY_SQL)

    print("rule 4f -- {{currentUser}} only counts where it identifies ONE person")
    check("text + eq is exact", RS.token_match_is_exact("textfield", "eq") is True)
    check("collaborator + user_is is exact",
          RS.token_match_is_exact("multiplecollaboratorsfield", "user_is") is True)
    check("a LINK field is never exact -- its only name operator is a substring",
          RS.token_match_is_exact("linkrowfield", "link_row_contains") is False)
    check("text + contains is not exact either",
          RS.token_match_is_exact("textfield", "link_row_contains") is False)
    LINK_ROWS = [(201, "Owner", "textfield"), (203, "Person", "linkrowfield")]
    bad = RS.inexact_token_leaves(rule("field_203", "{{currentUser}}", "link_row_contains"), LINK_ROWS)
    check("a token on a link leaf is reported", bad == [("field_203", "link_row_contains")], repr(bad))
    check("the same leaf WITHOUT a token is not our business",
          RS.inexact_token_leaves(rule("field_203", "Anna", "link_row_contains"), LINK_ROWS) == [])
    _write_rules({str(TID): {"role3": rule("field_203", "{{currentUser}}", "link_row_contains")}})
    check("and row_scope denies rather than matching a name PREFIX",
          RS.row_scope_where(NoDbCursor(), TID, user(["role3"]), LINK_ROWS)[0] == RS.DENY_SQL)

    # ── rule 4c: an unresolvable identity DENIES ────────────────────────
    print("rule 4c -- {{currentUser}} with no identity must not become Owner = ''")
    _write_rules({str(TID): {"role3": rule("Owner", "{{currentUser}}")}})
    anon = {"tenant_id": TENANT, "user": {"roles": ["role3"]}, "session": {}}
    sql, _p = RS.row_scope_where(NoDbCursor(), TID, anon, FIELD_ROWS)
    check("it denies", sql == RS.DENY_SQL, repr(sql))
    check("it did NOT compile Owner = ''", "''" not in sql and "%s" not in sql, repr(sql))

    # T2193: the owner's dry run ("What a role sees") measures a bare role set,
    # so this denial is its ANSWER there -- it must still deny, but must not
    # raise a GlitchTip issue. On a real read the swallow() must stay.
    print("rule 4c under the dry-run mark -- same denial, no swallow()")
    from backend import widget_scope as WS
    calls = []
    _orig_swallow = RS.swallow
    RS.swallow = lambda where, **ctx: calls.append(where)
    try:
        tree = rule("Owner", "{{currentUser}}")
        check("a real read: denied", RS._compile(NoDbCursor(), TID, tree, anon, FIELD_ROWS) is None)
        check("...and swallow() fired", calls == ["row_scope.unresolved_user_token"], repr(calls))
        del calls[:]
        dry = dict(anon, **{WS.DRY_RUN_KEY: True})
        check("the dry run: still denied", RS._compile(NoDbCursor(), TID, tree, dry, FIELD_ROWS) is None)
        check("...and swallow() did NOT fire", calls == [], repr(calls))
    finally:
        RS.swallow = _orig_swallow

    # ── rule 4d: scoped table, no roles ─────────────────────────────────
    print("rule 4d -- a scoped table and a caller with no role at all")
    noroles = {"tenant_id": TENANT, "user": {}, "session": {"login": "x@y.z"}}
    check("deny", RS.rules_for_request(noroles, TID)[0] == "deny")
    check("and the SQL says so",
          RS.row_scope_where(NoDbCursor(), TID, noroles, FIELD_ROWS)[0] == RS.DENY_SQL)

    print("a caller with no tenant DENIES -- it must not inherit the default tenant's rules")
    _write_rules({str(TID): {"role3": rule("Owner", "a")}})
    check("current=None -> deny", RS.rules_for_request(None, TID)[0] == "deny")
    check("and the SQL says so",
          RS.row_scope_where(NoDbCursor(), TID, None, FIELD_ROWS)[0] == RS.DENY_SQL)
    check("a dict with no tenant_id -> deny",
          RS.rules_for_request({"user": {"roles": ["role3"]}}, TID)[0] == "deny")
    # The point of the case: tenant_paths resolves a missing id to DEFAULT_TENANT,
    # so the permissive branch would answer with ANOTHER tenant's rules -- and
    # with that tenant configuring none, with no restriction at all.
    check("even on a table this tenant does NOT restrict, a tenant-less caller denies",
          RS.rules_for_request(None, TID + 99)[0] == "deny")
    check("an owner stub with a tenant is the open path a test harness wants",
          RS.rules_for_request(user(["owner"]), TID)[0] == "open")

    # ── rule 4a: the file is there and will not read ────────────────────
    print("rule 4a -- an unreadable rules file is never 'no rules'")
    STORE._CACHE.clear()
    _write_raw("{ not json at all")
    raised = None
    try:
        res = STORE.load(TENANT)
    except STORE.RowScopeUnreadable as exc:
        raised, res = exc, "<raised>"
    check("RowScopeUnreadable raised, not {}", raised is not None, f"returned {res!r}")

    print("stale beats open -- the last rules we read are still restrictions")
    STORE._CACHE.clear()
    _write_rules({str(TID): {"role3": rule("Owner", "a")}})
    STORE.load(TENANT)                       # warm the cache with the good file
    _write_raw("{ broken again")
    got = STORE.load(TENANT)
    check("the good rules are returned", (got.get(TID) or {}).get("role3") is not None, repr(got))
    check("and it is NOT the permissive answer", got != {})

    print("an ABSENT file still means 'nothing configured'")
    STORE._CACHE.clear()
    os.remove(os.path.join(TMP, STORE.FILENAME))
    check("no file -> {}", STORE.load(TENANT) == {})
    check("and the request is open", RS.rules_for_request(user(["role3"]), TID)[0] == "open")

    # ── the two composed helpers ────────────────────────────────────────
    print("scoped_where returns the client filter AND the boundary, in that order")
    _write_rules({str(TID): {"role3": rule("Owner", "{{currentUser}}")}})
    client = json.dumps(rule("Status", "Aktywne"))
    sql, params = RS.scoped_where(NoDbCursor(), TID, client, FIELD_ROWS, user(["role3"]))
    check("both fragments are present", '"field_202"' in sql and '"field_201"' in sql, sql)
    check("client params come first (SQL order == param order)",
          params == ["Aktywne", "Jan Kowalski"], repr(params))
    check("an empty client filter still carries the boundary",
          RS.scoped_where(NoDbCursor(), TID, "", FIELD_ROWS, user(["role3"]))[1] == ["Jan Kowalski"])
    check("the owner's scoped_where is the client filter alone",
          RS.scoped_where(NoDbCursor(), TID, client, FIELD_ROWS, user(["owner"]))[1] == ["Aktywne"])

    print("row_scope_id_clause wraps the same boundary for an alias-free query")
    frag, params = RS.row_scope_id_clause(NoDbCursor(), TID, user(["role3"]), FIELD_ROWS)
    check("it is an id subquery", frag.startswith(" AND id IN (SELECT t.id FROM"), frag)
    check("it names the right table", ('database_table_%d' % TID) in frag, frag)
    check("it keeps the trashed guard", "NOT t.trashed" in frag, frag)
    check("it binds the same parameter", params == ["Jan Kowalski"], repr(params))
    check("deny stays deny through the wrapper",
          RS.row_scope_id_clause(NoDbCursor(), TID, noroles, FIELD_ROWS)[0] == RS.DENY_SQL)
    check("open stays empty through the wrapper",
          RS.row_scope_id_clause(NoDbCursor(), TID, user(["owner"]), FIELD_ROWS) == ("", []))

    # ── storage normalisation ───────────────────────────────────────────
    print("the store drops what it cannot use rather than raising on it")
    _write_rules({"not-a-number": {"role3": rule("Owner", "a")},
                  str(TID): {"role3": "a string, not a tree", "role4": rule("Owner", "b")}})
    got = STORE.load(TENANT)
    check("a non-numeric table id is dropped", "not-a-number" not in got and 1 == len(got), repr(got))
    check("a non-tree rule is dropped", "role3" not in got[TID], repr(got[TID]))
    check("its sibling survives", "role4" in got[TID], repr(got[TID]))

    print("set_rule writes one rule and clears one rule")
    STORE.set_rule(TENANT, TID, "role7", rule("Owner", "z"))
    check("written", "role7" in STORE.rules_for_table(TENANT, TID))
    STORE.set_rule(TENANT, TID, "role7", None)
    check("cleared", "role7" not in STORE.rules_for_table(TENANT, TID))
    check("clearing one rule leaves the others", "role4" in STORE.rules_for_table(TENANT, TID))
finally:
    STORE.tenant_settings_dir = _orig_dir
    shutil.rmtree(TMP, ignore_errors=True)

print()
if FAILS:
    print(f"FAIL test_row_scope_fail_closed: {len(FAILS)} check(s) failed: {', '.join(FAILS)}")
    sys.exit(1)
print("PASS test_row_scope_fail_closed")
