# SPDX-License-Identifier: AGPL-3.0-or-later
"""Tenant-wide health scan (T694 S1, T1149) -- "what is broken, and where".

Until now brokenness was only ever computed for the table you were LOOKING at
(T179: RawDataPage fetches /api/raw/tables/{id}/dependencies for the active
table), so finding a broken reference meant clicking through every table. This
module answers the same question for the WHOLE tenant in ONE query, so a badge
can sit next to every table name without N round-trips.

Why no ledger table: the scan is a single indexed aggregate over
database_fielddependency (0.7 ms measured over the northwind tenant, 5.7k dependency
rows, plan = bitmap index scan on the broken_reference_field_name index). A
materialised ledger would cost MORE than recomputing, and would trade accuracy
for nothing. The short in-process cache below exists only to stop N browser
tabs from hammering the same query; correctness never depends on it.
A ledger DOES earn its place later, for notification dedup (first_seen /
resolved_at) and for domains that cannot be answered by one SQL statement
(automations, webhooks) -- that is a separate slice, not this one.

Issue shape is domain-agnostic, and T1149 S4 cashed that in: `webhook` and
`automation` joined without reshaping a single consumer.

    {domain, code, severity, table_id, table_name, field_key, entity_key,
     title, detail}

`field_key` is set ONLY by the field domain -- it is what the Raw Data column
markers key on, so a webhook must not carry one or it would paint a triangle on
a column that is perfectly fine. `entity_key` is the ledger's identity for
domains that are not a field (see health_ledger.issue_key).

Dependency-light by design (mirrors dependencies.py): stdlib + psycopg2 via
pg.py. No FastAPI, no router coupling -- the router is a thin gate on top.
"""
import threading
import time

from .pg import pg_connect
from .tenant_manager import tenant_app_ids
from .tenant_context import tenant_app_id

# In-process memo. Not a source of truth -- purely a stampede guard for the
# common case of several open tabs polling at once (same pattern as the 15 s
# row cache in router_stat.py).
_TTL_S = 30
_CACHE = {}                    # tenant_id -> (monotonic_epoch, issues list)
_LOCK = threading.Lock()


# Usage kinds a dead reference actually BREAKS (dependencies._KIND_TOKENS
# vocabulary). Everything absent from this set -- Column above all -- is dead
# weight, not a fault: it changes nothing on screen and is cleaned up from Raw
# Data. Adding a kind here is a decision to interrupt somebody, so it belongs in
# one named list rather than in an `if` somewhere down the loop.
_BREAKING_KINDS = frozenset({
    "Filter", "Sort", "Group", "Visibility rule", "Chart axis",
    "Kanban stack", "Card photo", "Card field", "Color rule",
})


def _usage_is_reachable(usage, live_tables, in_menu=None):
    """T1280: can a designer actually GO to the place this reference lives in?

    A reference can outlive its whole table, not just its field. Measured on northwind
    2026-08-31: four of nine config rows were saved Raw Data views on table 929,
    deleted long ago -- unfixable by construction, and the row's own "open this
    table" answered API 404. A report whose promise is "everything here is
    something you can repair" must not carry them. (The orphaned config files
    still sit in the tenant tree; cleaning those up is a separate, deleting job.)

    A usage with no table at all is reachable by its PAGE, so it stays.

    T1859: and a PAGE is reachable only from the menu. Measured on northwind
    2026-10-12: deleting the sections "Plansza" and "Tabela" in the nav editor
    left their page configs in draft and live, and Health then listed twelve
    "filter points at a deleted field" rows for two pages nobody could open --
    every row unclickable, every repair impossible. Membership is
    `dependencies.sidebar_page_map` (passed in as `in_menu`), the SAME map that
    `unlinked_pages` and the dependency lists (T1084 S1) read, so a page hidden
    here is exactly a page the Unlinked pages list offers to delete. Only
    source=="page" carries a page_id; layouts, forms and raw views are addressed
    by their table and keep the table rule alone.
    """
    if (in_menu is not None and usage.get("source") == "page"
            and usage.get("page_id") and usage.get("page_id") not in in_menu):
        return False
    tid = usage.get("table_id")
    if tid is None:
        return True
    try:
        return int(tid) in live_tables
    except (TypeError, ValueError):
        return False


def _narrow_to_menu(usage, menu_ns, builtins=()):
    """T1859: keep only the namespaces whose MENU lists this page.

    The reverse index says where the broken reference SITS (draft file, live
    file); a page is only broken where somebody can open it. Returns the usage
    with `namespaces` narrowed, the usage unchanged when there is nothing to
    narrow (not a page, a built-in page reachable without a nav entry, or no
    namespace info), or None when no namespace survives -- broken only in a
    copy no menu leads to, e.g. a draft edit on a page whose section the draft
    no longer has."""
    pid = usage.get("page_id")
    nss = usage.get("namespaces") or []
    if usage.get("source") != "page" or not pid or pid in builtins or not nss:
        return usage
    listed = menu_ns.get(pid) or set()
    kept = [ns for ns in nss if ns in listed]
    if not kept:
        return None
    if kept == list(nss):
        return usage
    return dict(usage, namespaces=kept)


def _config_row_title(usage, locations):
    """The one line that has to answer WHERE, not just WHAT.

    A page reference has a human path ("View > Section > Widget") and uses it. A
    saved Raw Data view has no page path at all -- `locations` is empty for it by
    nature -- so before T1280 it rendered as the bare view name: "All records",
    four times over, telling the reader nothing. Its address is the TABLE, so it
    says the table.
    """
    label = usage.get("label")
    if locations:
        # T1281: the location is a path INSIDE one item ("<section> > <widget>"),
        # so on its own it cannot separate two items that contain the same
        # section and widget names. Measured on northwind: two record layouts of table
        # 859 -- "Szczegoly rokordu pracownika" and "Test" -- produced two rows
        # reading identically, each needing its own repair. Name the item first.
        if label and not str(locations[0]).startswith(str(label)):
            return u"%s \u203a %s" % (label, locations[0])
        return locations[0]
    table = usage.get("table_name")
    if label and table:
        return u"%s \u203a %s" % (table, label)
    return label


def _config_ref_issues(tenant_id, app_ids):
    """T1277: an INTERFACE SETTING pointing at a field that no longer exists.

    The fourth domain, and the one the maintainer asked for in his own words after losing
    an afternoon to it: a pivot refused to render because its row GROUPING named
    a deleted field, he fixed the row AXIS instead (the setting one chapter up,
    which is where the panel shows a field picker), and nothing told him the rest
    of the widget was still broken. The three existing domains could not have
    helped -- none of them looks at panel configuration at all.

    Nothing here is scanned from scratch. dependencies._get_index already keeps a
    tenant-wide reverse index of every field reference in every page, record
    layout, form and miniature, mtime-cached, and it already carries the human
    location ("View > Section > Widget") that a row in the Health Center needs.
    This asks it one question the index was never asked: which of those referenced
    fields are dead?

    ONE ISSUE PER PLACE, not per field. A field deleted out of five widgets is
    five repairs in five panels, and a row that cannot say which one it means
    cannot send anyone anywhere. The cost is a longer list when one deletion hits
    many widgets, which is the truth about that deletion.

    AND ONLY THE KINDS THAT ACTUALLY BREAK SOMETHING -- measured on northwind
    2026-08-30, and the measurement decided this: 264 dead references, of which
    **261 were `Column`**. A dead id left in a column list changes nothing on
    screen (the grid skips it) and already has its own home and its own repair --
    the Dependencies cleanup in Raw Data. Reporting all 264 here would put a red
    261 on a badge whose whole job is to be believed, and the nine that MATTER
    would be buried in the noise. Filters, sorts, groupings, chart axes and
    visibility rules are different in kind: they decide what is shown, so a dead
    one silently changes the answer or, in the pivot's case, refuses to render.
    """
    try:
        from .dependencies import _get_index
    except Exception:   # silent-ok: no index module -> no config domain; the other three still answer
        return []
    try:
        fidx = _get_index(tenant_id).get("fields") or {}
    except Exception:   # silent-ok: an unreadable config tree must not blank the whole Health Center
        return []
    if not fidx:
        return []

    ids = []
    for fk in fidx:
        try:
            ids.append(int(str(fk).split("_", 1)[1]))
        except (IndexError, ValueError):
            pass
    if not ids:
        return []
    conn = pg_connect()
    try:
        cur = conn.cursor()
        cur.execute("SELECT id FROM database_field WHERE trashed = false AND id = ANY(%s)", (ids,))
        live = {r[0] for r in cur.fetchall()}
        # T1280: and which TABLES are still there. A reference can outlive its
        # whole table, not just its field -- measured on northwind 2026-08-31: four of
        # nine rows were saved Raw Data views belonging to table 929, deleted
        # long ago. Those rows are unfixable by construction (the place is gone)
        # and the row's own "open this table" navigated to /workspace/databases/929,
        # which answers API 404. Reporting them fails the badge's one promise:
        # everything on this list is something you can go and repair. The orphaned
        # config files still sit in the tenant tree -- hiding them here is the
        # right call for a REPORT, and cleaning them up is a separate, deleting job.
        # T2512: only this company's tables -- a config that names a foreign table
        # id neither counts as live nor gets a sample row number out of it.
        cur.execute("SELECT id FROM database_table WHERE trashed = false AND database_id = ANY(%s)", (list(app_ids or []),))
        live_tables = {r[0] for r in cur.fetchall()}
    finally:
        conn.close()
    # T1859: read once per scan; fail-safe empty (plus the built-ins) by contract.
    from .dependencies import sidebar_page_map
    in_menu = sidebar_page_map(tenant_id)
    # T1859 (the maintainer: "czytaj jedno i drugie, a ja bede widzial, czy blad jest live,
    # czy dev"): WHICH menu lists the page. The chip on a row is computed from the
    # namespaces the broken reference sits in; a page only reachable from one menu
    # is only broken there. Measured case: a section deleted in the draft menu,
    # not yet published -- its file is broken in draft AND live, but only LIVE
    # users can reach it, and Publish is what resolves it.
    from .unlinked_pages import _nav_entry_namespaces
    from .tenant_paths import BUILTIN_PAGE_LABELS
    menu_ns = _nav_entry_namespaces(tenant_id)

    # T1278 (the maintainer: "przeciez ten szczegol rekordu mozna otworzyc"): a record
    # LAYOUT has no address, but a RECORD does -- /<page>/r/<table>/<row> -- and
    # opening ANY record of that table lands the designer in the very layout that
    # is broken, because a layout is a property of the TABLE, not of the row. So
    # the scan carries one sample row id per table that needs one. A table with no
    # rows gets none, and its row then stays unclickable instead of promising a
    # jump into nothing.
    _sample = {}

    def _sample_row(tid):
        if tid is None or int(tid) not in live_tables:   # T2512
            return None
        if tid in _sample:
            return _sample[tid]
        rid = None
        c = None
        try:
            c = pg_connect()
            cur2 = c.cursor()
            cur2.execute('SELECT id FROM "database_table_%d" WHERE NOT trashed ORDER BY id LIMIT 1' % int(tid))
            got = cur2.fetchone()
            rid = int(got[0]) if got else None
        except Exception:   # silent-ok: no sample -> row not clickable; never a reason to lose the scan
            rid = None
        finally:
            if c is not None:
                try:
                    c.close()
                except Exception:   # silent-ok: closing a pooled handle we already finished with
                    pass
        _sample[tid] = rid
        return rid

    issues = []
    for fk, usages in fidx.items():
        try:
            fid = int(str(fk).split("_", 1)[1])
        except (IndexError, ValueError):
            continue
        if fid in live:
            continue
        for u in (usages or []):
            if not isinstance(u, dict):
                continue
            kinds = [k for k in (u.get("kinds") or []) if k in _BREAKING_KINDS]
            if not kinds:
                continue
            if not _usage_is_reachable(u, live_tables, in_menu):
                continue
            u = _narrow_to_menu(u, menu_ns, BUILTIN_PAGE_LABELS)
            if u is None:
                continue
            src = u.get("source") or "config"
            # The id that makes this row navigable, and keys it across rescans:
            # a page has its page id, everything else is a per-table item.
            where_id = u.get("page_id") or ("%s:%s" % (src, u.get("table_id")))
            # T1281: ONE ROW PER PLACE, which is what this module always claimed
            # to do and did not. The index groups by (field, item), so a layout
            # with the same dead reference in two widgets produced ONE row naming
            # the FIRST widget -- the maintainer fixed the place he was sent to, the row
            # stayed, and he reasonably concluded the report was pointing at
            # errors that do not exist. Worse, `kinds` was a union across the
            # whole item, so the row could name widget A and a kind that only
            # occurred in widget B. `kind_locations` (T1281) pairs them at the
            # source; without it -- raw views and forms have no location concept
            # -- the old single row is still the honest answer.
            pairs = [p for p in (u.get("kind_locations") or [])
                     if isinstance(p, dict) and p.get("kind") in _BREAKING_KINDS]
            for place in (pairs or [None]):
                self_kinds = [place["kind"]] if place else kinds
                self_loc = place["loc"] if place else None
                issues.append(_config_issue(u, fk, src, where_id, self_kinds, self_loc,
                                            _sample_row,
                                            (place or {}).get("section_id"),
                                            (place or {}).get("view_id")))
    return _merge_same_place(issues)


def _merge_same_place(issues):
    """T1909: one row per PLACE and KIND, not per dead field. A chart whose
    table was deleted loses its x AND y axis fields at once, and the loop above
    made one row per field -- two rows reading "Owner dashboard > chart widget,
    chart axis points at a deleted field", identical to the letter, for one
    repair. The rows are merged on everything that is the place (the entity key
    minus the field) and the dead fields are listed together. A single-field row
    keeps its old entity key byte for byte, so the ledger's first_seen holds."""
    merged = {}
    for i in issues:
        fk = i["detail"].get("field_key")
        place = i["entity_key"].replace("config:%s:" % fk, "config:", 1)
        got = merged.get(place)
        if got is None:
            i["detail"]["field_keys"] = [fk]
            merged[place] = i
        elif fk not in got["detail"]["field_keys"]:
            got["detail"]["field_keys"].append(fk)
    for i in merged.values():
        fks = i["detail"]["field_keys"]
        if len(fks) > 1:
            fks.sort()
            i["entity_key"] = "config:%s:%s" % (",".join(fks), i["entity_key"].split(":", 2)[2])
    return list(merged.values())


def _config_issue(u, fk, src, where_id, kinds, loc, sample_row,
                  section_id=None, view_id=None):
    """One Health row: one dead reference, in ONE place, carrying the kind that
    is actually wrong there."""
    locs = [loc] if loc else (u.get("locations") or [])
    # T1282 (the maintainer: "ja jestem w designer i nie odniesie mnie do publish").
    # WHERE it is broken decides WHAT TO DO, and they are different actions:
    #   draft+live -> fix it in the Designer, then publish
    #   draft only -> fix it in the Designer; users never saw it
    #   live only  -> ALREADY fixed in the Designer; only Publish applies it,
    #                 and sending anyone to the Designer here is wrong -- the
    #                 place they land on is already correct, which reads as
    #                 "pointing at an error that does not exist".
    nss = u.get("namespaces") or []
    fix_by = ("publish" if (nss == ["live"]) else "design")
    return {
        "domain":     "config",
        "code":       "config_dead_field_ref",
        # An error, not a warn: the setting is not degraded, it decides
        # nothing at all, and on a pivot it takes the whole widget down.
        "severity":   "error",
        "table_id":   u.get("table_id"),
        "table_name": u.get("table_name"),
        "field_key":  None,   # NOT a field issue -- see the module docs
        # T1281: the place and the kind are part of the identity now. Two broken
        # widgets in one layout are two repairs, so they must not share a key --
        # sharing one is precisely what made a fixed row look unfixed.
        # T1281: `where_id` is NOT unique on its own for a record layout -- it is
        # built from source+table, and one table owns several layouts, so
        # rl_default and rl_73f5d913 collided into one key (measured: 5 rows, 3
        # keys). The layout id is what tells them apart, and a colliding key is
        # the same "fixed one, the row stayed" failure one floor down.
        "entity_key": "config:%s:%s:%s:%s:%s" % (fk, where_id, u.get("item_id") or "",
                                                 ",".join(kinds), loc or ""),
        # T1280: a row that says only "All records" answers "what is broken" and
        # not "where do I go" -- a saved Raw Data view has no page path by
        # nature. Name the TABLE, which is the whole address such a view has.
        "title":      _config_row_title(u, locs) or str(where_id),
        "detail":     {"field_key": fk, "source": src,
                       "page_id": u.get("page_id"),
                       "label": u.get("label"),
                       "in_menu": u.get("in_menu"),
                       "locations": locs,
                       "namespaces": nss,
                       # What the reader must actually DO. Not derivable on the
                       # client without re-implementing the rule.
                       "fix_by": fix_by,
                       "kinds": kinds,
                       "all_kinds": u.get("kinds") or [],
                       # T1278: what the client needs to OPEN the place.
                       "layout_id": u.get("item_id"),
                       # T1284: where INSIDE the item to open. Landing in front
                       # of a collapsed section is half a navigation.
                       "section_id": section_id,
                       "view_id": view_id,
                       "sample_row_id": (sample_row(u.get("table_id"))
                                         if src in ("record_layout", "record_form") else None)},
    }


def _broken_field_issues(app_ids):
    """Every field in the tenant whose formula / lookup / rollup / count / link
    still points at a deleted field, straight from Baserow's own dependency
    graph (database_fielddependency.broken_reference_field_name is set by
    Baserow when the target dies). Rename-safe for the same reason T179 is: we
    read the graph, never stored titles.

    ONE grouped query across every base the tenant owns -- the per-table
    variant in dependencies.table_dependencies() is the same scan with a
    table_id filter, so results agree by construction.
    """
    conn = pg_connect()
    try:
        cur = conn.cursor()
        cur.execute("""
            SELECT fa.table_id,
                   t.name,
                   fa.id,
                   fa.name,
                   array_agg(DISTINCT d.broken_reference_field_name)
            FROM database_fielddependency d
            JOIN database_field fa ON fa.id = d.dependant_id
                 AND fa.trashed = false
            JOIN database_table t ON t.id = fa.table_id
                 AND t.trashed = false
                 AND t.database_id = ANY(%s)
            WHERE d.broken_reference_field_name IS NOT NULL
            GROUP BY fa.table_id, t.name, fa.id, fa.name
        """, (app_ids,))
        rows = cur.fetchall()
    finally:
        conn.close()

    issues = []
    for table_id, table_name, field_id, field_name, dead_names in rows:
        missing = sorted(n for n in (dead_names or []) if n)
        # Baserow sometimes records a broken dependency WITHOUT the dead
        # target's name (empty string instead of NULL) -- observed only on
        # count/rollup fields, i.e. exactly the "stale rollup/count after an
        # external write" class described in INSTRUKCJA Key learnings. The
        # reference IS broken either way, so we surface it; but "something
        # broke and Baserow forgot what" is a weaker claim than "this points
        # at the deleted field X", so it lands as warn rather than error and
        # the UI can colour it differently. T179's header triangles filtered
        # these out entirely, which is why the old badge read 17 where the
        # tenant actually carries 27.
        named = bool(missing)
        issues.append({
            "domain":    "field",
            "code":      "broken_reference" if named else "broken_reference_unnamed",
            "severity":  "error" if named else "warn",
            "table_id":  int(table_id),
            "entity_key": None,      # the field domain keys on field_key
            # T1149: the table NAME rides along. The scan already joins
            # database_table, so this costs nothing here -- whereas asking the
            # client to resolve ids cost it a whole /api/raw/tables round-trip
            # that a designer who is not owner is REFUSED (see the gate note in
            # rawdata_common), leaving the drawer reading "Table 1132".
            "table_name": table_name,
            "field_id":  int(field_id),
            "field_key": "field_%d" % field_id,
            "title":     field_name,
            "detail":    {"broken_of": missing},
        })
    return issues


def _webhook_issues(app_ids):
    """Baserow's own webhook health, straight from database_tablewebhook.

    Baserow counts consecutive delivery failures per webhook and DEACTIVATES it
    after a run of them. That is the single most invisible failure in the
    product: the webhook stops firing, nothing in the panel says so, and the
    first sign is a downstream system quietly missing rows. `failed_triggers`
    with `active` false is therefore an error (it is off and will stay off);
    still active with failures is a warn (it is failing but trying).

    Scoped per APP, exactly like the field scan -- a webhook belongs to a table,
    a table to a database, and a database to one tenant. No workspace anywhere
    near this join, for the reason spelled out in _automation_issues.
    """
    conn = pg_connect()
    try:
        cur = conn.cursor()
        cur.execute("""
            SELECT w.id, w.name, w.url, w.active, w.failed_triggers,
                   t.id, t.name
              FROM database_tablewebhook w
              JOIN database_table t ON t.id = w.table_id AND t.trashed = false
             WHERE t.database_id = ANY(%s)
               AND COALESCE(w.failed_triggers, 0) > 0
        """, (app_ids,))
        rows = cur.fetchall()
    finally:
        conn.close()

    issues = []
    for wid, name, url, active, fails, table_id, table_name in rows:
        dead = not active
        issues.append({
            "domain":     "webhook",
            "code":       "webhook_disabled" if dead else "webhook_failing",
            "severity":   "error" if dead else "warn",
            "table_id":   int(table_id),
            "table_name": table_name,
            "field_key":  None,
            "entity_key": "webhook:%d" % wid,
            "title":      name or url or ("webhook %d" % wid),
            "detail":     {"failed_triggers": int(fails or 0), "url": url,
                           "webhook_id": int(wid), "active": bool(active)},
        })
    return issues


def _automation_issues(tenant_id):
    """Automations whose most recent REAL run failed.

    Scope is the workspace of the tenant's PRIMARY app, NOT the workspaces of
    every app it owns. That is not a shortcut, it is the only safe join here: a
    tenant may own extra databases (T38-S5) and one of them can sit in a
    workspace shared with another tenant -- measured, sandbox owns an app in
    workspace 161, which is EDABLO's -- so scoping by "every workspace this
    tenant touches" would report another tenant's automations as this tenant's
    problem. The panel's own resolver (router_automations) already picks exactly
    one automation app per tenant by the primary app's workspace; this agrees
    with it by construction.

    "Broken" = the LATEST non-test run errored. Deliberately not "has ever
    errored" (that would flag a workflow forever over a failure already fixed)
    and deliberately not filtered on publish state: Baserow keeps a published
    COPY per publish, runs are recorded against the copy and linked back through
    original_workflow_id, and the state field on those copies is not something I
    could pin down well enough to filter on. Filtering on a field I do not fully
    understand is how the wrong gate gets shipped -- so the rule stays the one I
    can defend, and `detail.last_run` carries the timestamp so a reader can
    judge staleness themselves.
    """
    app_id = tenant_app_id(tenant_id)
    if not app_id:
        return []
    conn = pg_connect()
    try:
        cur = conn.cursor()
        cur.execute("""
            WITH ws AS (
                SELECT workspace_id FROM core_application WHERE id = %s
            ),
            latest AS (
                SELECT DISTINCT ON (h.original_workflow_id)
                       h.original_workflow_id AS wf, h.status, h.started_on, h.message
                  FROM automation_automationworkflowhistory h
                 WHERE h.is_test_run = false
                   AND h.original_workflow_id IS NOT NULL
                 ORDER BY h.original_workflow_id, h.started_on DESC
            )
            SELECT w.id, w.name, l.started_on, l.message, ap.name
              FROM latest l
              JOIN automation_automationworkflow w
                    ON w.id = l.wf AND w.trashed = false
              JOIN core_application ap
                    ON ap.id = w.automation_id AND ap.trashed = false
             WHERE l.status = 'error'
               AND ap.workspace_id IS NOT NULL
               AND ap.workspace_id = (SELECT workspace_id FROM ws)
        """, (app_id,))
        rows = cur.fetchall()
    finally:
        conn.close()

    issues = []
    for wf_id, wf_name, started, message, app_name in rows:
        issues.append({
            "domain":     "automation",
            "code":       "automation_last_run_failed",
            "severity":   "error",
            "table_id":   None,
            "table_name": app_name or "Automations",
            "field_key":  None,
            "entity_key": "automation:%d" % wf_id,
            "title":      wf_name or ("workflow %d" % wf_id),
            "detail":     {"workflow_id": int(wf_id),
                           "last_run": started.isoformat() if started else None,
                           "message": (message or "")[:400]},
        })
    return issues


def scan_tenant(tenant_id, force=False):
    """All issues for a tenant, fresh scan or memo (<= _TTL_S old).

    force=True bypasses the memo -- that is what a manual "Rescan" affordance
    is for, and what a caller should use right after a schema mutation.
    """
    if not force:
        with _LOCK:
            hit = _CACHE.get(tenant_id)
        if hit and (time.monotonic() - hit[0]) < _TTL_S:
            return hit[1]

    app_ids = tenant_app_ids(tenant_id)
    issues = []
    if app_ids:
        issues += _broken_field_issues(app_ids)
        issues += _webhook_issues(app_ids)
    issues += _automation_issues(tenant_id)
    issues += _config_ref_issues(tenant_id, app_ids)

    with _LOCK:
        _CACHE[tenant_id] = (time.monotonic(), issues)
    return issues


# T1149: summary() (counts-only, no field names) lived here to feed a second
# endpoint with a lower bar. That split died with /api/issues/summary -- the
# bar turned out to be identical, and the ONE remaining consumer shape (the
# Raw Data status dots) counts the issue list client-side anyway. Anything
# needing counts should reduce scan_tenant(), not grow a second projection
# that can drift from the list it summarises.
def invalidate(tenant_id=None):
    """Drop the memo so the next read rescans. Call after schema mutations
    (field delete / type change) -- cheap, and keeps the badge honest without
    waiting out the TTL."""
    with _LOCK:
        if tenant_id is None:
            _CACHE.clear()
        else:
            _CACHE.pop(tenant_id, None)
