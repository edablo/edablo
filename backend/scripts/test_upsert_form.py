#!/usr/bin/env python3
# SPDX-License-Identifier: AGPL-3.0-or-later
# backend/scripts/test_upsert_form.py -- T1071 S2/S3.
#
# Upsert turns a create endpoint into one that can WRITE SOMEBODY ELSE'S ROW, so
# the assertions here are mostly about the ways it must REFUSE. Three of them
# encode decisions the maintainer made on 2026-08-26 and one encodes a fail direction
# that is easy to get backwards:
#
#   - scope was the PANEL form only (decision 7). T1164's children widen it one
#     channel at a time, each behind its OWN gate, so the scope block near the
#     bottom now asserts those gates instead of the key's absence;
#   - two or more matches is a 422, never "take the first" -- `unique` is
#     panel-side and fail-open, so real duplicates can already sit in the data
#     (decision 2);
#   - the create-side `skip_edit_roles=True` exemption must NOT ride along onto
#     the update branch: _enforce_form justified it by building a FRESH row
#     (decision 4);
#   - a key lookup that FAILS must refuse, not insert. _unique_conflict swallows
#     a read error into False, which is right for a warning and exactly wrong
#     here: "no match" makes an upsert duplicate the row it meant to update.
#
# Pure stdlib: source/AST assertions plus real calls into the schema normalizer.
#
# T1203 -- the standing requirement, because it was broken for months and CI
# could not see it: this suite must give the SAME verdict with a database
# reachable and without one. It reads no credentials of its own, but importing
# the modules under test pulls in code that would happily connect, so every case
# about a failing connection FORCES the failure (see `_patched`) instead of
# assuming the runner has no `.env`. `edablo-build-ok` runs these as a bare
# `python3 <file>` with no environment, so an ambient-dependent case is green in
# the gate and red for a human, forever.
#   python3 backend/scripts/test_upsert_form.py
import ast, contextlib, os, sys

ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), "..", ".."))
sys.path.insert(0, ROOT)

PASS, FAIL = 0, []


def _raises_typeerror(fn):
    try:
        fn()
        return False
    except TypeError:
        return True


@contextlib.contextmanager
def _patched(obj, name, value):
    """Swap one attribute for the duration of a block, then put it back.

    T1203: the two cases below used to reach the branch they meant to test by
    ASSUMING the runner had no database -- table 0 was the stand-in for "the
    connection fails". That held in CI, which has no credentials, and nowhere
    else: with `.env` loaded the connection succeeds, the code walks past the
    give-up branch, and an assertion whose name says "no database" quietly
    starts measuring something else (table 0 exists as far as the lock is
    concerned; its schema simply has no fields). Same file, same sha, opposite
    verdicts, decided by the caller's environment. Forcing the branch here makes
    the answer the same in both worlds -- and reaches two paths the ambient
    version could never reach, the granted lock and the contended one.

    Fetching the old value first is deliberate: it also asserts the symbol is
    still there, so a rename in the module under test fails loudly instead of
    silently installing a stub nobody calls.
    """
    old = getattr(obj, name)
    setattr(obj, name, value)
    try:
        yield
    finally:
        setattr(obj, name, old)


class _FakeCursor:
    def __init__(self, conn):
        self._conn = conn

    def __enter__(self):
        return self

    def __exit__(self, *a):
        return False

    def execute(self, q, args=None):
        self._conn.sql.append(q)

    def fetchone(self):
        return (self._conn.granted,)


class _FakeConn:
    """Just enough of a psycopg2 connection for key_lock: the advisory lock
    answers yes or no, and closing is observable."""

    def __init__(self, granted):
        self.granted = granted
        self.autocommit = False
        self.closed = False
        self.sql = []

    def cursor(self):
        return _FakeCursor(self)

    def close(self):
        self.closed = True


def _lock_run(connect, timeout=None):
    """Run key_lock over a stubbed connector; return (body_ran, held, conn).

    An exception escaping the block comes back as body_ran=False rather than
    killing the suite: "the lock refused instead of running the body" is the
    exact regression these three cases exist to catch, and it has to report as
    one red line among the others, not as a traceback that hides the ~40
    assertions after it.
    """
    from backend import upsert as _U
    seen = []
    conn_box = []

    def _connect(*a, **kw):
        c = connect()
        conn_box.append(c)
        return c

    stack = [_patched(_U, "pg_connect", _connect)]
    if timeout is not None:
        stack.append(_patched(_U, "_LOCK_TIMEOUT_S", timeout))
    try:
        with contextlib.ExitStack() as es:
            for cm in stack:
                es.enter_context(cm)
            with _U.key_lock(7, {"id": "field_1", "model": "textfield"}) as lk:
                seen.append(lk.held)
    except Exception as e:
        return False, repr(e), (conn_box[0] if conn_box else None)
    return len(seen) == 1, (seen[0] if seen else None), (conn_box[0] if conn_box else None)


def _boom(*a, **kw):
    raise RuntimeError("stubbed failure")


def check(name, cond, detail=""):
    global PASS
    if cond:
        PASS += 1
        print("  ok  " + name)
    else:
        FAIL.append(name)
        print("  FAIL " + name + (("  -- " + str(detail)) if detail else ""))


# ── the form schema carries the key, and only in the canonical shape ──
from backend.recordlayout_schema import normalize_record_forms

def norm_key(v):
    f = normalize_record_forms({"forms": [{"name": "F", "upsertKeyFieldId": v}]}, 1)["forms"][0]
    return f.get("upsertKeyFieldId")

check("key survives normalize in canonical form", norm_key("field_123") == "field_123")
check("key is trimmed", norm_key("  field_9  ") == "field_9")
for junk in ("Name", "", 7, None, "field_", "../etc"):
    check("junk key %r is dropped, not stored" % (junk,), norm_key(junk) == "",
          repr(norm_key(junk)))
check("absent key stays absent (additive normalizer)",
      "upsertKeyFieldId" not in normalize_record_forms({"forms": [{"name": "F"}]}, 1)["forms"][0])

# ── the lookup answers with IDS, and says "unknown" instead of "none" ──
from backend.validate import unique_match_ids, _UNIQUE_MODELS

check("empty value never matches", unique_match_ids(1, "field_1", "textfield", "") == [])
check("None value never matches", unique_match_ids(1, "field_1", "textfield", None) == [])
check("blank-only value never matches", unique_match_ids(1, "field_1", "textfield", "   ") == [])
check("non-matchable field type never matches",
      unique_match_ids(1, "field_1", "singleselectfield", "x") == [])
check("select/link/date/boolean/file stay excluded from keys",
      not ({"singleselectfield", "linkrowfield", "datefield", "booleanfield",
            "filefield"} & _UNIQUE_MODELS))
# A lookup that cannot run returns None (table 0 does not exist) -- the value the
# caller must treat as "refuse", never as "create".
check("unrunnable lookup returns None, not []", unique_match_ids(0, "field_1", "textfield", "x") is None)

# ── the endpoint: how it branches, read off the source ──
SRC = os.path.join(ROOT, "backend/router_recordform.py")
src = open(SRC, encoding="utf-8").read()
tree = ast.parse(src)
# T1169 moved the match-or-insert branch out of the endpoint and into
# _upsert_submit, so it can be wrapped in the advisory lock. The assertions
# below are about that BRANCH, wherever it lives, so read both together --
# anchoring on the endpoint alone would have gone quietly green on an empty
# string the moment the code moved.
def _fn_src(name):
    n = next((x for x in ast.walk(tree)
              if isinstance(x, ast.FunctionDef) and x.name == name), None)
    return ast.get_source_segment(src, n) if n else ""


fn_names = ["submit_record_form", "_upsert_submit"]
for _n in fn_names:
    check("the upsert branch still lives in %s()" % _n, bool(_fn_src(_n)))
fn = next(n for n in ast.walk(tree)
          if isinstance(n, ast.FunctionDef) and n.name == "_upsert_submit")
body = "\n".join(_fn_src(n) for n in fn_names)

check("submit branches on the form's key", "upsertKeyFieldId" in body)
check("update branch calls the shared core, not its own PATCH",
      "update_row_core(" in body and "requests.patch" not in body)
check("more than one match is refused", "len(matched) > 1" in body and "422" in body)
check("a failed lookup refuses instead of inserting", "_UPSERT_REFUSE" in body)
check("create branch keeps its skip_edit_roles exemption",
      "create_row_core(tid, data, user, None, None, skip_edit_roles=True, links=links, press=press)" in body)
# ── T1169: lookup and write are ONE critical section ──
check("the panel form takes the key lock before asking",
      "_ups.key_lock(tid, key_fld)" in body)
# The create must sit INSIDE the locked function, not after it. A lock around
# the lookup alone leaves the race exactly as it was: two submits both find
# nothing, both release, both insert.
check("the lock spans the CREATE too, not just the lookup",
      "create_row_core(tid, data, user, None, None, skip_edit_roles=True, links=links, press=press)"
      in _fn_src("_upsert_submit"))
check("every channel compares against ONE refuse sentinel",
      "from .upsert import REFUSE as _UPSERT_REFUSE" in src)
from backend.router_recordform import _UPSERT_REFUSE as _RF_REFUSE
from backend.upsert import REFUSE as _SHARED_REFUSE
check("the alias IS the shared sentinel, not a look-alike",
      _RF_REFUSE is _SHARED_REFUSE)
# All three channels that can now insert must take the SAME lock -- one lock key
# per (table, key field), so a form submit and a running import exclude each
# other. Two granularities would not compose and the race would survive in the
# mixed case the lock exists for.
for _f, _label in (("backend/router_recordform.py", "panel form"),
                   ("backend/router_public_form.py", "public link"),
                   ("backend/router_baserow_write.py", "import")):
    _t = open(os.path.join(ROOT, _f), encoding="utf-8").read()
    check("%s serialises its upsert on the shared lock" % _label, "key_lock(" in _t)
check("the lock key is (table, key field) -- one granularity for every channel",
      "self.k1 = int(tid)" in open(os.path.join(ROOT, "backend/upsert.py"), encoding="utf-8").read())

upd = [ln for ln in body.splitlines() if "update_row_core(" in ln and "import" not in ln]
check("update branch found in source", len(upd) == 1, upd)
check("update branch does NOT pass skip_edit_roles (decision 4)",
      bool(upd) and "skip_edit_roles" not in upd[0], upd)

# The refusal messages must not confirm what exists (decision 4: the message is
# itself a probe). "already match this key" is about the CALLER's own key value
# on a form they were given, which is not a disclosure; naming a record is.
#
# T1167 puts ONE deliberate exception in this function, and it is the maintainer's call
# (2026-08-26): when the link picker matches a row its own filter excludes, the
# refusal says a record with that value exists. Two things make that the right
# trade HERE and not a hole in decision 4. The reader is an AUTHENTICATED panel
# user with a role, not a stranger on a public URL -- that channel keeps the
# blanket rule and has its own gate further down. And the alternative is worse
# for the same person: staying silent means they create the duplicate this whole
# epic exists to prevent, then nobody can tell which of the two is real. So the
# ban is checked against the rest of the function, and the exception carries its
# own assertion about how far it may go.
# Read the sentence out of the AST rather than re-typing it: in the source it is
# an implicitly concatenated multi-line literal, so no contiguous copy of it
# exists in the text to match against.
_scope_refusal = next(
    (n.value.value for n in ast.walk(fn)
     if isinstance(n, ast.keyword) and n.arg == "detail"
     and isinstance(n.value, ast.Constant) and isinstance(n.value.value, str)
     and "outside what this list allows" in n.value.value), None)
check("the T1167 exception is present as one literal message",
      isinstance(_scope_refusal, str), repr(_scope_refusal))
_body_wo_exception = body
if _scope_refusal:
    for _piece in ("A record with this value already exists", "record that"):
        _body_wo_exception = _body_wo_exception.replace(_piece, "")
    _body_wo_exception = _body_wo_exception.replace(
        "Nothing was saved - ask whoever manages that record.", "")
# T1764 adds the SECOND exception, and it is the same trade as T1167 rather than
# a new one -- which is why it joins this mechanism instead of weakening the ban.
# The row boundary (T1744) can hide a row from an authenticated user; an upsert
# keyed on a value that hits such a row must refuse, because the two silent
# readings are both worse for that same user: create, and they duplicate a
# record they will never see (and nobody can later tell which is real); update,
# and they overwrite somebody else's row. The maintainer, 2026-09-19: the message says
# the key COLLIDED and nothing else. The public channel keeps the blanket rule;
# it has no boundary and is not scoped (see router_public_form).
_boundary_refusal = next(
    (n.value.value for n in ast.walk(fn)
     if isinstance(n, ast.keyword) and n.arg == "detail"
     and isinstance(n.value, ast.Constant) and isinstance(n.value.value, str)
     and "outside the rows" in n.value.value), None)
check("the T1764 exception is present as one literal message",
      isinstance(_boundary_refusal, str), repr(_boundary_refusal))
if _boundary_refusal:
    # Piece by piece, for the reason given above the T1167 block: the message is
    # an implicitly concatenated literal, so the joined string never appears
    # contiguously in the source text.
    for _piece in ("A record with this key already exists outside the rows ",
                   "you can see. Nothing was saved."):
        _body_wo_exception = _body_wo_exception.replace(_piece, "")

for bad in ("already exists", "record with this", "found record"):
    check("refusal does not announce an existing record (%r)" % bad,
          bad not in _body_wo_exception.lower())
# The exception may say THAT a record exists. It may not say WHICH: no name, no
# id, no field value. One bit is what the screen would reveal anyway; the record
# itself is what the link filter was configured to withhold.
check("the T1167 exception reveals existence and nothing about the record",
      not any(t in _scope_refusal for t in ("{", "%s", "matched", "row ", "id ")))
# The same bound on the T1764 one: it may say a key collided, never which row.
check("the T1764 exception reveals the collision and nothing about the row",
      isinstance(_boundary_refusal, str)
      and not any(t in _boundary_refusal for t in ("{", "%s", "matched", "row ", "id ")))

check("response says whether a row was created", "'created'" in body or '"created"' in body)
check("response carries the row id", "'rowId'" in body or '"rowId"' in body)

# ── scope: widened deliberately, one channel at a time ──
# This block used to assert that upsert had not LEAKED anywhere: decision 7
# (2026-08-26) scoped T1071 to the panel form, and "the key does not appear in
# these files" was the cheapest way to hold that line. T1165/T1166 widen the
# scope on purpose, so the assertion is CONVERTED rather than deleted -- each
# channel keeps a guard, but the guard is now the gate that channel actually
# needs, because "the key is absent" stopped being true the moment it was
# allowed in. Deleting it outright would have retired the protection along with
# the obsolete claim.
pub = open(os.path.join(ROOT, "backend/router_public_form.py"), encoding="utf-8").read()
check("public link: upsert is gated on the per-link opt-in, not the form's key",
      "allow_upsert" in pub and 'link.get("allow_upsert")' in pub)
check("public link: the opt-in defaults to false for every link ever minted",
      "ADD COLUMN IF NOT EXISTS allow_upsert boolean NOT NULL DEFAULT false" in pub)
check("public link: create and match answer with the SAME body (decision 2)",
      pub.count('return {"ok": True, "canRepeat": bool(can_repeat)}') == 1
      and "'created'" not in pub and '"created":' not in pub)
check("public link: every upsert refusal uses one indistinguishable message",
      pub.count("_GENERIC_SAVE_FAIL") >= 4)
check("public link: a blank box never clears what the row holds (decision 1)",
      "filled_only" in pub)

bw = open(os.path.join(ROOT, "backend/router_baserow_write.py"), encoding="utf-8").read()
# T2433: the whole-file verdicts moved to import_match, which the preview shares.
bw += open(os.path.join(ROOT, "backend/import_match.py"), encoding="utf-8").read()
check("import: upsert needs a chosen key column, never a form's setting",
      "keyFieldId" in bw and "upsertKeyFieldId" not in bw)
check("import: an import with no key column still just appends",
      "key_map = None" in bw or "key_map, key_fld, key_title = None, None, None" in bw)
check("import: a repeated key IN THE FILE refuses the whole run",
      "Nothing was imported - remove the repeats" in bw)
check("import: a key the TABLE already holds twice refuses the whole run",
      "Fix those duplicates first" in bw)
check("import: a lookup that did not answer refuses, it does not append",
      "Could not read the key column" in bw)
check("import: the lookup is ONE query for the run, not one per row",
      "match_ids_bulk" in bw)
check("import: a match goes through the shared row edits (T2728: row_batch), not a raw PATCH",
      "_imp.write_matched(current, tid, matched, links, updated, failures)" in bw and
      "row_batch.write_rows(tid, [(rid, values) for _i, rid, values in matched], current, links=links, slot=False)" in bw)
check("import: the run reports how many rows it UPDATED",
      '"updated": len(updated)' in bw)

# ── T1167: the link picker's "+ New record" ──
check("picker: a match outside the link filter is refused, not linked",
      "_match_within_link_scope" in body and "outside what this list allows" in body)
check("picker: the scope check reuses the picker's own resolver",
      "link_candidate_scope" in src)
check("picker: an unevaluable scope fails CLOSED",
      "return False" in ast.get_source_segment(
          src, next(n for n in ast.walk(tree)
                    if isinstance(n, ast.FunctionDef) and n.name == "_match_within_link_scope")))
check("picker: a parent link is merged into the row, never replacing its list",
      "_merge_parent_links" in body and "parent_link_titles" in src)
check("picker: only titles the parentRecord LOCK wrote are merged",
      "if not parent_link_titles:" in src)

# ── T1654: a rule about a COMPONENT reads the component's family ─────────────
# The comment at the calendar block below already named this class in T1479 ("a
# guard that points at a PATH goes green or red for reasons that have nothing to
# do with its subject") and fixed it there by hand-listing two files. That works
# until a third file appears -- and the function-size ratchet guarantees one:
# TableGrid::TableGrid sits at 1161 of a 1161 cap, CalendarWidget at 909/909,
# ListView at 706/707. Code in those files cannot grow; it can only move out.
#
# The ABSENCE checks are the reason this is not cosmetic. "recordUpdated not in
# js" pinned to one path does not merely lose coverage when the code moves -- it
# REPORTS SUCCESS for the exact regression it exists to prevent. Measured before
# this change: a second copy of the message dropped into components/table/ left
# the suite green, while the same copy inside TableGrid.jsx turned it red.
def family(*rels):
    """Concatenate files and whole directories, so the rule follows the code."""
    out = []
    for rel in rels:
        full = os.path.join(ROOT, rel)
        if os.path.isdir(full):
            for dirpath, dirnames, filenames in os.walk(full):
                dirnames[:] = [d for d in dirnames if d not in ("__pycache__", "node_modules")]
                for fn in sorted(filenames):
                    if fn.endswith((".js", ".jsx")):
                        out.append(open(os.path.join(dirpath, fn), encoding="utf-8").read())
        elif os.path.isfile(full):
            out.append(open(full, encoding="utf-8").read())
    return "\n".join(out)

GRID_FAMILY = ("frontend/src/components/TableGrid.jsx", "frontend/src/components/table")
LIST_FAMILY = ("frontend/src/widgets/ListView",)
CAL_FAMILY = ("frontend/src/widgets/Calendar",)

for fam, label in ((GRID_FAMILY, "grid"), (LIST_FAMILY, "list")):
    js = family(*fam)
    check("%s: a matched row is replaced in place, never appended as new" % label,
          "row?.created === false" in js)
# T1479: the calendar's writes (and this rule with them) moved out of index.jsx
# into widgets/Calendar/useCalendarWrites.js. Read BOTH and assert on the pair:
# naming one file makes this guard depend on where the code lives rather than on
# what it does, which is how it broke -- a guard that points at a PATH goes green
# or red for reasons that have nothing to do with its subject.
cal = family(*CAL_FAMILY)   # T1654: the directory, so a THIRD file does not break it
check("calendar: no create-undo for a row this click did not create",
      "if (row?.created !== false) recordCreateUndo" in cal)

# ── T1168: the panel says which of the two happened -- and only the panel ──
rfm = open(os.path.join(ROOT, "frontend/src/components/RecordFormModal.jsx"), encoding="utf-8").read()
check("panel form: a match and an add produce DIFFERENT messages",
      "toast.recordUpdated" in rfm and "toast.recordCreated" in rfm)
check("panel form: the message lives in ONE place, not in each caller",
      rfm.count("toast.recordUpdated") == 1)
# LinkedRecordPicker has no family directory of its own, so it stays a single
# file -- widening it to components/ would sweep in RecordFormModal, which OWNS
# the message and must keep it. The grid gets its family; the picker gets a note.
for fam, label in ((GRID_FAMILY, "TableGrid.jsx"),
                   (("frontend/src/components/LinkedRecordPicker.jsx",), "LinkedRecordPicker.jsx")):
    js = family(*fam)
    check("%s does not grow a second copy of the message" % label,
          "recordUpdated" not in js and "recordCreated" not in js)
check("panel form: an answer WITHOUT the flag still reads as a creation",
      "res?.created === false" in rfm and "!res?.created" not in rfm)
for loc in ("en", "pl", "de", "es", "it"):
    _tj = __import__("json").load(open(
        os.path.join(ROOT, "frontend/src/i18n/locales", loc, "table.json"), encoding="utf-8"))
    check("%s has both messages and they differ" % loc,
          _tj["toast"].get("recordCreated") and _tj["toast"].get("recordUpdated")
          and _tj["toast"]["recordCreated"] != _tj["toast"]["recordUpdated"])
# T1165's rule is the INVERSE of T1168's and they must not converge: on a public
# link the difference between "created" and "updated" is what turns the form into
# a probe for which e-mail addresses are in the table.
pfb = open(os.path.join(ROOT, "frontend/src/components/PublicFormBody.jsx"), encoding="utf-8").read()
pfp = open(os.path.join(ROOT, "frontend/src/pages/PublicFormPage.jsx"), encoding="utf-8").read()
check("public form says the same thing either way (T1165 beats T1168 there)",
      not any(w in pfb + pfp for w in ("recordUpdated", "recordCreated", ".created")))

# ── the shared module: the rules every channel now inherits ──
from backend import upsert as U

check("REFUSE cannot be read as falsy (the bug it exists to prevent)",
      _raises_typeerror(lambda: bool(U.REFUSE)))
check("filled_only drops blanks so a match never clears a field",
      U.filled_only({"a": "x", "b": "", "c": None, "d": [], "e": "  "}) == {"a": "x"})
check("filled_only keeps False and 0 -- they are values, not blanks",
      U.filled_only({"e": False, "f": 0}) == {"e": False, "f": 0})
check("a blank key value can never match", U.norm_value("textfield", "   ") is None
      and U.norm_value("textfield", None) is None)
check("a numeric key compares as a number, so 7 and '7.0' are one key",
      U.norm_value("numberfield", 7) == U.norm_value("numberfield", "7.0"))
check("bulk lookup refuses a non-matchable field type outright",
      U.match_ids_bulk(1, {"id": "field_1", "model": "singleselectfield"}, ["x"]) == {})
check("bulk lookup with nothing to look up asks nothing",
      U.match_ids_bulk(1, {"id": "field_1", "model": "textfield"}, ["", None]) == {})
# Table 0 exists in no environment, so this one already answered the same way
# with a database and without -- only its NAME claimed otherwise (T1203).
check("a bulk lookup that FAILS REFUSES, never an empty match map",
      U.match_ids_bulk(0, {"id": "field_1", "model": "textfield"}, ["x"]) is U.REFUSE)
# T1169, forced three ways (T1203): the lock must never be the reason a write
# does not happen. Losing it costs a rare duplicate that the next submit reports
# loudly; refusing the write costs an outage. Only the first of these was
# reachable before -- and only on a machine that happened to have no database.
_ran, _held, _conn = _lock_run(_boom)
check("the lock is best effort: an unreachable database still runs the body",
      _ran and _held is False, (_ran, _held))

_ran, _held, _conn = _lock_run(lambda: _FakeConn(False), timeout=0.0)
check("a lock held by somebody else still runs the body once the wait is over",
      _ran and _held is False, (_ran, _held))
check("the give-up path does not leak the connection it opened",
      _conn is not None and _conn.closed, _conn)

_ran, _held, _conn = _lock_run(lambda: _FakeConn(True))
check("a lock that IS granted reports held, so the two states are told apart",
      _ran and _held is True, (_ran, _held))
check("leaving the block unlocks and closes",
      _conn is not None and _conn.closed
      and any("pg_advisory_unlock" in q for q in _conn.sql), _conn.sql if _conn else None)

# ── the branch must actually RUN, not merely read correctly ──
# The first version of this suite was all source/AST assertions, and they were
# all green while the endpoint answered 500: the update branch imported
# _fetch_schema from router_baserow, where it does not live. A structural test
# cannot see an unresolvable import inside a function body -- only executing the
# path can. Here the call has no database, so it must come back with the REFUSE
# sentinel (the fail-closed answer), never an exception.
from backend.router_recordform import _upsert_match, _UPSERT_REFUSE, _tag_created

from backend import ai_common as _aic

try:
    _upsert_match(0, "t", "field_1", {"Name": "x"}, {"tenant_id": "t"})
    check("upsert match path executes (imports resolve at call time)", True)
except Exception as e:
    check("upsert match path executes (imports resolve at call time)", False, repr(e))

# ...and now the decision table, with the schema read forced rather than assumed
# (T1203). `_patched` fetches the old attribute first, so the symbol having moved
# out of ai_common fails here loudly -- which is the other half of what the
# unpatched call above is for.
_KEY = {"id": "field_1", "fid": 1, "title": "Name", "model": "textfield"}

with _patched(_aic, "_fetch_schema", _boom):
    got = _upsert_match(0, "t", "field_1", {"Name": "x"}, {"tenant_id": "t"})
check("a schema read that FAILS -> REFUSE, never a silent empty match",
      got is _UPSERT_REFUSE, repr(got))

with _patched(_aic, "_fetch_schema", lambda tid: ("t", [])):
    got = _upsert_match(0, "t", "field_1", {"Name": "x"}, {"tenant_id": "t"})
check("a key field that no longer exists -> plain create, not a refusal", got == [], repr(got))

with _patched(_aic, "_fetch_schema",
              lambda tid: ("t", [dict(_KEY, model="singleselectfield")])):
    got = _upsert_match(0, "t", "field_1", {"Name": "x"}, {"tenant_id": "t"})
check("a key field of a non-matchable type -> plain create", got == [], repr(got))

with _patched(_aic, "_fetch_schema", lambda tid: ("t", [_KEY])):
    got = _upsert_match(0, "t", "field_1", {"Other": "x"}, {"tenant_id": "t"})
check("the form did not submit the key -> plain create, nothing looked up",
      got == [], repr(got))

check("create tagger marks created and carries the id",
      (lambda r: r.get("created") is True and r.get("rowId") == 7)(
          __import__("json").loads(_tag_created({"id": 7, "Name": "x"}).body)))

print()
print("%d passed, %d failed%s" % (PASS, len(FAIL), (": " + ", ".join(FAIL)) if FAIL else ""))
sys.exit(1 if FAIL else 0)
