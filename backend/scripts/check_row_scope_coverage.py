#!/usr/bin/env python3
# SPDX-License-Identifier: AGPL-3.0-or-later
"""Ratchet: every module that reads ROWS of a user table is accounted for (T1744).

WHY A GATE AND NOT A RULE IN A DOC. The whole defect T1744 fixes is a read path
that nobody remembered to put a boundary on. There were eleven of them, and each
one was written by somebody who had no reason to know the other ten existed --
/api/search does not look like /api/stat, and the person adding the link picker
was not thinking about the pivot. A convention cannot survive that, because the
next surface will be written by the next person, and the failure is SILENT: a
missing boundary looks exactly like a table nobody wrote a rule for.

So the list is the artefact. Every backend module that names a user row table
(`database_table_<id>` or `sql_ident.tbl(...)`) appears below exactly once, as
either:

  SCOPED  -- it serves rows to a user, so it must reference one of the
             row_scope entry points. The gate checks that the reference is
             still there, which is what makes deleting a boundary a red lint
             rather than a quiet regression.
  EXEMPT  -- with a REASON, in prose, saying why this read is not a
             user-facing row disclosure. A reason is required: "it seemed
             fine" is how the eleven happened.
  HOLE    -- a reason beginning "HOLE(T####):". A KNOWN gap that is not
             covered yet, with the ticket that covers it. This is a THIRD
             state and it exists because the register needed it: two entries
             here carried EXEMPT reasons that read like "reviewed, fine" while
             describing an actual hole, and an exemption that sounds like a
             clearance is how a gap stops being counted. These are listed
             separately in the output, every run, so they stay visible instead
             of ageing into background.

A module in NEITHER list fails the gate. That is the point: a new read surface
cannot be added without someone writing down which of the two it is.

WHAT THIS GATE CANNOT DO, said plainly so it is not oversold. It checks that a
module MENTIONS the boundary, not that it applies it to the right table, in the
right query, or at all on a second code path inside the same file. A file with
two reads and one scope call passes here. It is a ratchet against the whole
class disappearing, not a proof of correctness -- backend/scripts/
test_row_scope_fail_closed.py carries the behaviour.

Usage (normally invoked by edablo-lint, not by hand):
    check_row_scope_coverage.py --root <repo-root>
Exit: 0 = every row reader is accounted for, 1 = at least one is not.
"""
import argparse
import os
import re
import sys

# `database_table_` followed by an id or an interpolation is a USER ROW TABLE.
# `database_table` and `database_tablewebhook` (no separating underscore) are
# Baserow's own metadata tables and are not rows of anybody's data.
_ROW_TABLE = re.compile(r'database_table_(?=[\{%"\'\d])|_sid\.tbl\(')

# T2147 (audit 2026-11-04, S-16): a row's HISTORY is the row's content over
# time, and neither table that holds it is named `database_table_N` -- so
# /api/audit/record read past the row boundary for six weeks while this gate
# reported every row reader accounted for. A module that SELECTs from either is
# a row reader too. `FROM`, not a bare mention: audit.py's INSERT/UPDATE/DELETE
# write the log and disclose nothing.
_ROW_HISTORY = re.compile(r'FROM\s+(?:panel\.audit_log|database_rowhistory)\b')

# Any of these names in a module counts as "this module reaches the boundary".
_SCOPE_CALLS = ("scoped_where", "row_scope_where", "row_scope_id_clause",
                "row_scope_ids", "narrow_ids",
                # T1757's write-side entry point. It lives in
                # baserow_rows_common and calls row_scope_ids internally, so a
                # module reaching the boundary THROUGH it is as covered as one
                # calling row_scope directly -- and a router has no business
                # knowing which of the two it went via.
                "_require_rows_in_scope")

# THE SECOND INVARIANT, and it is a different one -- learned the expensive way.
# "Reaches the boundary" and "resolves {{currentUser}}" are two properties, and
# for most readers ONE call has both: scoped_where compiles the client filter
# (resolving the token) and AND-s the boundary. That is why they were easy to
# confuse. router_stat cannot use scoped_where -- it needs an ID SET, not a
# WHERE of its own -- so it took narrow_ids for the boundary and silently got
# no token: a tile filtered on "Assigned = {{currentUser}}" compared the field
# to that LITERAL STRING and answered 0, next to a grid showing the rows. A
# counter reading zero over a full table is exactly the silent-config failure
# the boundary work was meant to end, and the helper written to prevent the
# class produced it on the one reader shaped differently.
#
# So: a module that calls the compiler DIRECTLY has opted out of the wrapper
# that resolves the token, and must resolve it itself.
# Checked AT THE CALL, not anywhere in the file. The first version of this
# check asked "does this module mention a token helper" and passed a
# deliberately broken router_stat, because the import line still said
# user_tokens -- a gate that cannot fail its own negative control is worse than
# none, since it reports OK about a property it never tested.
_COMPILER = "_build_where_from_br_filters"
_TOKEN_CALLS = ("resolve_filters", "substitute_tree", "settle_me")
# The window is the ENCLOSING FUNCTION, not a line count. The real shape is
# "resolve, then compile", and how far apart those two sit is a property of the
# function, not a number: scoped_where resolves one line up, _dry_run resolves
# at the top and compiles at the bottom. A fixed window of 15 lines flagged
# _compile as unresolved while it was correct -- and a gate that cries wolf on
# correct code gets widened until it catches nothing.
_DEF_RE = re.compile(r"^\s*def\s")

# ── The register. Path -> None (SCOPED) or a reason string (EXEMPT). ───────
REGISTER = {
    # ---- SCOPED: serves rows to a user, must reach row_scope ----
    "backend/ai_row_move.py": None,   # T2580: the neighbours of a record, row_scope_ids
    "backend/router_baserow.py": None,        # /data -- the grid, and the source every export/PDF/timeline re-reads
    "backend/router_search.py": None,         # /api/search -- global search across every table
    "backend/router_aggregate.py": None,      # footer aggregations
    "backend/router_chart.py": None,          # /chart-aggregate
    "backend/router_pivot.py": None,          # pivot matrix + subtotals
    "backend/router_stat.py": None,           # StatTile: single, batch and multi-source
    "backend/router_links.py": None,          # both pickers (link options, row options)
    "backend/link_targets.py": None,          # T2673: which records a write may link
    "backend/router_ai_article.py": None,     # enumerates the same candidates the picker does
    "backend/router_ai_fill.py": None,        # link candidates go into the prompt and come back as a link
    "backend/router_ai_nlfilter.py": None,    # resolves a typed name to a row id -- enumeration one guess at a time
    "backend/row_scope.py": None,             # the boundary itself
    "backend/router_audit.py": None,          # T2147: a record's history and the activity stream -- the row's content over time
    "backend/history_links.py": None,         # T2472: names the linked rows of a history, inside the caller's boundary
    "backend/sse_row_scope.py": None,         # T2391: which changed row ids a live stream may name
    "backend/row_link_mask.py": None,         # T2697: a link cell names only rows inside the caller's boundary
    "backend/file_cell_guard.py": None,       # T2604: a file is taken from another record only inside the caller's row boundary (row_scope_ids)
    "backend/widget_scope.py":
        "T2144 / T2147 / T2161: the WIDGET boundary, joined INTO row_scope_where "
        "(it is what makes the fragment, not a reader beside it). Its one query "
        "discloses no row: page_for_rows evaluates which widget's predicate "
        "admits row ids the caller ALREADY received through a scoped read and "
        "returns booleans. The host subqueries of _card_parts (T2161 pt 3) are "
        "part of the fragment itself and carry the host's own rules and "
        "boundary (_host_where).",
    "backend/widget_scope_preview.py":
        "T2161 pt 4: the owner-only dry run of the widget boundary. Returns "
        "COUNT(*) per table and per number widget, under the row-scope rules, "
        "for a role or account the owner names -- no row and no id leaves it.",

    # ---- EXEMPT: reads a row table, but not as a user-facing row disclosure ----
    "backend/app_template_ops.py":
        "T2593: read_rows returns the date fields of rows by id to its one caller, "
        "template_dates.move, which asks only for the sample rows an app template "
        "recorded as its own, shifts their dates and writes them back. The route is "
        "designer-gated and answers a number of rows and weeks -- no value and no id "
        "of a row leaves it.",
    "backend/row_order.py":
        "T2584: writes the order column of records that share one value; returns a count, no "
        "record. Its callers (move, new record at a place) ran _require_rows_in_scope first.",
    "backend/row_history.py":
        "T2147: the database_rowhistory READER, with no route of its own. It "
        "runs one SELECT on the cursor router_audit hands it, for a (table, "
        "row) pair that router has already put through _require_rows_in_scope "
        "-- the boundary sits in the only caller, which is registered SCOPED.",
    "backend/select_options_plan.py":
        "T2302: COUNT(*) per select option over the whole table, only for the "
        "options a schema write would delete (designer-gated field routes); "
        "deliberately unscoped -- a removal empties every row. No row id and "
        "no other value leaves it.",
    "backend/option_history.py":
        "T2475: reads the cells a field change empties (or its undo gives back) "
        "to WRITE one audit entry per record; deliberately unscoped, like the "
        "change itself. Nothing is returned to the caller; the entry is read "
        "back through router_audit, which is SCOPED.",
    "backend/audit.py":
        "T2147: the audit log's WRITER. Its one SELECT (actor_activity) counts "
        "entries per actor for the Users list (GET /api/provision/users) -- "
        "tenant-scoped, and it returns counts and a timestamp per login, never "
        "a row id or a field value.",
    "backend/router_trash_api.py":
        "T2147: restore-from-trash. It reads the audit log to re-insert a purged "
        "row from its delete snapshot (owner only); the snapshot goes back into "
        "the table, not to the caller. Who may see or restore a deleted row is "
        "asked in deleted_rows.py (T2629), which is SCOPED.",
    "backend/filters_sql.py":
        "the WHERE compiler. It emits SQL and executes nothing against a row "
        "table; row_scope is built ON it, so a dependency the other way would "
        "be a cycle.",
    "backend/link_scope.py":
        "resolves the link picker's SCOPE (limit view + developer filter) and "
        "returns a fragment; the boundary is applied by the two routers that "
        "run the query, outside the `keep` OR -- which is a placement this "
        "module cannot make.",
    "backend/link_reverse.py":
        "the link picker's SCOPE from the other side (T2713). It reads candidates "
        "to compare them with the filter and returns a fragment that only NARROWS; "
        "no value leaves it. The boundary is applied by the same two callers as "
        "link_scope's.",
    "backend/link_dim_filter.py":
        "a chart/pivot LINK DIMENSION: it narrows the main table by a property "
        "of a linked row, and the main table is already scoped. Scoping the "
        "join as well would drop rows of the visible table because a row the "
        "caller may not see sits on the other end -- a different and wrong "
        "answer, not a tighter one. The LABELS reachable this way are the same "
        "labels the visible row already shows.",
    "backend/stat_link_labels.py":
        "same as link_dim_filter: a label for a link the visible row carries.",
    "backend/people_map.py":
        "T1762: looks up the CALLER'S OWN row in the tenant's declared people "
        "table, by the address they logged in with, and returns its ID -- never "
        "row content, never anybody else's row. Scoping this would be circular: "
        "it is what the boundary calls in order to know who is asking. The one "
        "thing it must not do is guess, and it does not -- an unmapped tenant, "
        "an unmatched account and a duplicate address all return None, which "
        "every caller treats as deny.",
    "backend/permissions_linkfilter.py":
        "reads named columns of the SOURCE row the user is already looking at, "
        "to resolve a dynamic filter value. Discloses nothing the surface that "
        "handed out the row has not disclosed.",
    "backend/router_baserow_write.py": None,  # T1757: 7x _require_rows_in_scope
    "backend/validate.py":
        "write-side payload validation, and deliberately NOT the home of the "
        "write boundary. Measured 2026-09-19: validate_write sees only the paths "
        "that validate a PAYLOAD (PATCH, duplicate) -- a DELETE has none, so it "
        "never reaches here -- and it is handed a role SET, not `current`, which "
        "the boundary needs. T1757 put the check in "
        "baserow_rows_common._require_rows_in_scope instead, called from every "
        "endpoint that names an existing row, with its own AST gate "
        "(check_row_scope_write_coverage.py).",
    # T1764 CLOSED this. `match_ids` / `match_ids_bulk` take `current` and
    # return the OUT_OF_SCOPE sentinel when a key lands on a row the caller may
    # not see -- non-falsy on purpose, so `if not matched: create` raises rather
    # than writing a duplicate of an invisible record. The public form passes no
    # `current` BY DECISION (no session, no role, no boundary; the maintainer 2026-09-19)
    # and that is asserted, not assumed, in test_row_scope_upsert.py.
    "backend/upsert.py": None,
    "backend/import_match.py": None,   # T2433: old values of the rows an import will update, for its undo
    "backend/router_recordform.py":
        "existence check on a link target before a WRITE.",
    "backend/router_trash_api.py":
        "checks that a row is not alive before the owner's re-insert (T2577); the "
        "list and the restore run through deleted_rows.py, which is SCOPED.",
    "backend/op_reach.py":
        "T2706: own_new_rows COUNTS the caller's own 'create' entries for the row ids "
        "of a delete and answers yes or no, never a value. Both delete routes put the "
        "same ids through _require_rows_in_scope before they delete.",
    "backend/deleted_rows.py": None,   # T2629: rule() asks row_scope_where of the trashed row
    "backend/router_rawdata_convert.py":
        "Raw Data field conversion -- the builder surface (owner or the "
        "designer capability), deliberately outside the per-role row boundary: "
        "see the note in row_scope.py about why a builder screen is not scoped.",
    "backend/router_rawdata_fields.py":
        "Raw Data schema edit; same builder surface.",
    "backend/schema_lookup.py":
        "T2204: names database_table_<id> only to resolve its OID for a "
        "pg_attribute lookup (does the primary field have a column?). No row "
        "of the user table is read -- the answer is a field id from the schema.",
    "backend/router_rawdata_usage.py":
        "T2101: counts the rows holding a value in ONE column, for the undo of "
        "field.create (owner/designer only). Returns a number, never a row -- "
        "and it must see EVERY row, because the column is deleted for "
        "everybody: a count scoped to the caller's role would call a filled "
        "column empty. The filter tree is server-built (no {{currentUser}}).",
    "backend/router_auth.py":
        "reads the tenant's USERS table for login, avatar and display name. "
        "System identity, not tenant data -- and it runs before there is a "
        "caller to scope for.",
    "backend/tenant_users.py":
        "the users table again, as storage.",
    "backend/session_liveness.py":
        "reads only active/must_reset of the SIGNED-IN user's own row, to decide "
        "whether the session may continue (T2441); nothing is returned to a client.",
    "backend/tenant_manager.py":
        "tenant registry / users table plumbing.",
    "backend/newsletter.py":
        "T2641: the sign-up list of edablo.com, one table named in .env. No role reads "
        "through it: a signed link opens exactly its own row, and the mailing runs on the "
        "server's command line.",
    "backend/usage_collector.py":
        "T723 S1: platform job, no caller -- COUNT(*), pg_total_relation_size "
        "and a SUM of stored file sizes per tenant, computed inside Postgres; "
        "no row content is read out (T83).",
    "backend/control_plane.py":
        "T2340: builds the control-plane table NAMES (database_table_<id>); it "
        "reads no row itself. plan_limits (registry joined to Plans: operator "
        "metadata) and baserow_identity (the token table) read THROUGH these "
        "names since T2340, so they no longer match this gate's pattern and "
        "left the register -- neither serves a tenant's rows to a caller.",
    "backend/bootstrap.py":
        "T2340: first-run bootstrap -- COUNT(*) of the tenant registry, at "
        "process start, before there is a caller; no row content is read out.",
    "backend/invite_tokens.py":
        "reads the email of the ONE users row an invite token names, before login.",
    "backend/notify_assignee.py":
        "resolves an assignee's email to send them mail; server-side job, no caller.",
    "backend/thumbnail_prewarm.py":
        "background job over file cells; no caller, no response.",
    "backend/health_scan.py":
        "tenant-wide health probe (owner-gated detail); counts and reachability, not rows.",
    "backend/proposal_finish.py":
        "T2574: COUNT(*) of the rows a table was born with, for a table the proposal itself "
        "created; no row content leaves the server.",
    "backend/proposal_inverse.py":
        "T2097: MAX(id), COUNT(*) and an id-exists check to bind a reported inverse "
        "to its proposal; no row content leaves the server.",
    "backend/recovery_manager.py":
        "restore/recovery machinery -- owner-gated, and operates on whole tables.",
    "backend/recovery_restore.py":
        "same.",
    "backend/recovery_trash.py":
        "same -- which rows a restore writes, and their trash entries (T2634).",
    "backend/recovery_junctions.py":
        "same -- the junction half of a restore, carved out of recovery_restore (T1771).",
    "backend/schema_restore.py":
        "same.",
    "backend/schema_restore_values.py":
        "T2417: the value half of schema_restore (split for size); owner-gated, "
        "whole-column copies during a restore and its Undo.",
    "backend/restore_undo.py":
        "T2417 follow-up: owner-gated Undo of a restore; records and compares cells of "
        "the fields a restore changed, returns COUNTS to the preview, never row content.",
    "backend/undo_progress.py":
        "T2459: the resumable half of the owner-gated restore Undo; filters planned row ids "
        "by updated_on and returns ids and COUNTS, never row content.",
    "backend/ai_undo_cells.py":
        "T2450: designer/owner Undo of an AI type change; records what the change left in "
        "ONE field and compares it, returns row IDS and COUNTS to the Undo, never row content.",
    "backend/restore_preview.py":
        "T2417: owner-gated preview of a snapshot restore; returns COUNTS of rows "
        "and values per table/field, never row content.",
    "backend/copy_package.py":
        "OWNER(T2436: the whole company as one encrypted file; every route of router_copies is require_owner)",
    "backend/copy_import_job.py":
        "T2436: owner-only upload of a copy; looks at which tables a snapshot holds, never at their rows.",
    "backend/snapshot_manager.py":
        "snapshot schemas; whole-table copies, owner-gated.",
    "backend/sql_ident.py":
        "builds the identifier. It is the thing that names a table, not a reader of one.",
    "backend/pg.py":
        "the connection layer; the match is an example inside a docstring.",
}

# Anything under these prefixes is out of scope by construction: a test or a
# one-off migration is not a request surface. Named here rather than silently
# skipped so the exclusion is reviewable.
_SKIP_PREFIXES = ("backend/scripts/",)


def _hole_ticket(reason):
    """The ticket number a HOLE reason points at, or None."""
    m = re.match(r"HOLE\((T\d+)\)", str(reason or ""))
    return m.group(1) if m else None


def _ticket_is_done(code):
    """Unknown: the tracker these numbers come from is not part of this repository.
    The caller turns None into a warning, never a failure."""
    return None


def _compiler_calls_without_token(text):
    """Line numbers of `_build_where_from_br_filters(` calls with no token
    resolution in the preceding window or in the call itself.

    filters_sql DEFINES the compiler, so its own occurrences are the definition
    and the docstrings around it, not calls -- the caller skips that file."""
    lines = text.splitlines()
    out = []
    for i, line in enumerate(lines):
        if _COMPILER + "(" not in line or line.lstrip().startswith(("#", "*")):
            continue
        start = 0
        for j in range(i, -1, -1):                 # nearest enclosing def
            if _DEF_RE.match(lines[j]):
                start = j
                break
        end = len(lines)
        for j in range(i + 1, len(lines)):         # ...until the next one
            if _DEF_RE.match(lines[j]):
                end = j
                break
        window = "\n".join(lines[start:end])
        if not any(c in window for c in _TOKEN_CALLS):
            out.append(i + 1)
    return out


def scan(root):
    found = []
    for dirpath, dirnames, filenames in os.walk(os.path.join(root, "backend")):
        dirnames[:] = [d for d in dirnames if d != "__pycache__"]
        for name in sorted(filenames):
            if not name.endswith(".py"):
                continue
            full = os.path.join(dirpath, name)
            rel = os.path.relpath(full, root).replace(os.sep, "/")
            if rel.startswith(_SKIP_PREFIXES):
                continue
            with open(full, encoding="utf-8") as f:
                text = f.read()
            if _ROW_TABLE.search(text) or _ROW_HISTORY.search(text):
                found.append((rel, text))
    return found


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--root", default=".")
    ap.add_argument("files", nargs="*", help="ignored; this gate always scans the tree")
    args = ap.parse_args()
    root = os.path.abspath(args.root)

    problems = []
    seen = set()
    _resolving = 0
    for rel, text in scan(root):
        seen.add(rel)
        if rel != "backend/filters_sql.py" and _COMPILER + "(" in text:
            _resolving += 1
        if rel not in REGISTER:
            problems.append(
                "%s reads a user row table and is in NEITHER list.\n"
                "    Decide which it is and add it to REGISTER in this file:\n"
                "      * it serves rows to a user -> apply the boundary\n"
                "        (row_scope.scoped_where for a WHERE you own, or\n"
                "        row_scope_id_clause for a query with no `t` alias)\n"
                "        and register it with None;\n"
                "      * it is not a user-facing row read -> register it with a\n"
                "        one-sentence REASON saying why." % rel)
            continue
        # The token invariant applies to every module that compiles a filter,
        # scoped or not: filters_sql DEFINES the compiler (it is the thing being
        # called, not a caller), and everyone else who calls it directly owns
        # the substitution.
        for lineno in (_compiler_calls_without_token(text)
                       if rel != "backend/filters_sql.py" else []):
            problems.append(
                "%s:%d calls %s directly but never resolves {{currentUser}}.\n"
                "    Calling the compiler yourself means opting out of\n"
                "    row_scope.scoped_where, which is what resolves the token for\n"
                "    everyone else -- so a saved \"= {{currentUser}}\" would compare\n"
                "    the field to that literal text and quietly match nothing.\n"
                "    Wrap the filter: row_scope.settle_me(cur, tid, <filter>, current,\n"
                "    field_rows) -- it also knows a LINK to the people table (T2667)." % (rel, lineno, _COMPILER))

        reason = REGISTER[rel]
        # `c + "("`, not `c`: a bare mention is satisfied by the IMPORT LINE,
        # which survives deleting every call. Demonstrated 2026-09-19 -- with
        # all seven calls in router_baserow_write renamed away, the file still
        # passed, because line 24 still imported the helper. The token
        # invariant below was fixed for exactly this and this one was left
        # behind, so the gate held two standards at once.
        if reason is None and not any(c + "(" in text for c in _SCOPE_CALLS):
            problems.append(
                "%s is registered as SCOPED but references none of %s.\n"
                "    Either the boundary was removed (put it back) or this module\n"
                "    stopped serving rows (move it to the EXEMPT half, with a reason)."
                % (rel, ", ".join(_SCOPE_CALLS)))

    stale = [p for p in REGISTER if p not in seen]
    if stale:
        problems.append(
            "these paths are registered but no longer read a row table: %s\n"
            "    Drop them from REGISTER -- a register nobody prunes stops being read."
            % ", ".join(sorted(stale)))

    holes = sorted(p for p in seen
                   if isinstance(REGISTER[p], str) and REGISTER[p].startswith("HOLE("))
    # A hole pointing at a CLOSED ticket reads as "fixed" and stops being
    # counted -- which is the failure the HOLE state was introduced to prevent,
    # arriving one level up. It happened within an hour of the state existing
    # (HOLE(T1757) survived T1757 closing) and was caught by a person noticing,
    # not by anything here. So the register now checks its own references.
    for h in holes:
        code = _hole_ticket(REGISTER[h])
        if not code:
            problems.append(
                "%s is registered as a HOLE but names no ticket. Write it as "
                "HOLE(T####): <reason> -- a gap with nobody tracking it is an "
                "exemption wearing a warning label." % h)
            continue
        done = _ticket_is_done(code)
        if done is True:
            problems.append(
                "%s says HOLE(%s), and %s is DONE. Either the gap is closed -- move "
                "it to the SCOPED half (value None) -- or it outlived its ticket and "
                "needs a new one. A hole pointing at a closed ticket reads as fixed."
                % (h, code, code))
        elif done is None:
            print("check_row_scope_coverage: WARN -- could not read %s to confirm "
                  "%s is still open (backlog unreachable; not failing on that)"
                  % (code, h))

    if problems:
        print("check_row_scope_coverage: %d problem(s)\n" % len(problems))
        for p in problems:
            print("  " + p + "\n")
        print("The register lives in backend/scripts/check_row_scope_coverage.py;")
        print("the model it enforces is documented at the top of backend/row_scope.py.")
        return 1
    if holes:
        print("check_row_scope_coverage: %d KNOWN HOLE(S), tracked, not covered:"
              % len(holes))
        for h in holes:
            print("    %s  -- %s" % (h, REGISTER[h].split(")", 1)[0] + ")"))
    print("check_row_scope_coverage: OK (%d row-reading module(s), %d scoped, "
          "%d compiling a filter and resolving the token)"
          % (len(seen), sum(1 for p in seen if REGISTER[p] is None),
             _resolving))
    return 0


if __name__ == "__main__":
    sys.exit(main())
