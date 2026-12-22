# SPDX-License-Identifier: AGPL-3.0-or-later
"""backend/unlinked_pages.py — T1084 S2a: inventory of page configs that hang
off NO sidebar entry.

Why this exists: such a page is invisible from every surface in the panel. It
cannot be opened from the menu, cannot be edited, cannot be deleted, and until
T1084 S1 it kept showing up in dependency lists as an unactionable row. The
answer to "there is no way to find these" is a place that lists them, not a
sweeper that guesses which ones are junk -- the 2026-08-21 survey found the
only tenant with real orphans is northwind (4 of 36 files), while all six other
tenants report exactly one, and in every case it is the 266-byte built-in
default.json.

Definition of "unlinked" comes from dependencies.sidebar_page_map(), NOT from
a second reading of full_config.json. That map already unions draft+live and
already seeds the built-in pages (home, default -- T1084 S4), so this module
inherits both rules for free and cannot drift from the filter that hides these
same pages from dependency lists.

Read-only by design: it reports, it does not delete. Whoever adds a delete must
also clear the leftovers this module surfaces (icon, legacy_slug).

T1084 S2d update: the delete exists now (delete_unlinked_page below) and does
exactly that, plus a copy into page_configs/.history first -- there is no trash
for panel config ("Recently deleted" is the Baserow trash: rows, fields,
tables), so the backup file IS the undo.
"""

import logging
import os
import threading
import time

from .dependencies import sidebar_page_map, _get_index, _safe_load_json, tenant_table_names
from .tenant_paths import (page_configs_dir, sidebar_config_dir, NS_DRAFT, NS_LIVE,
                           BUILTIN_PAGE_LABELS, tenant_data_root)
from .atomic_json import write_json_atomic
from .observability.swallow import swallow

_NAMESPACES = (NS_DRAFT, NS_LIVE)
log = logging.getLogger(__name__)


def _page_files(tenant_id):
    """{page_id: {namespace: (bytes, mtime)}} across draft and live."""
    out = {}
    for ns in _NAMESPACES:
        d = page_configs_dir(tenant_id, ns)
        try:
            names = os.listdir(d)
        # T1125: reporting this would fire on healthy tenants and teach the
        # reader to skip the line.
        # silent-ok: a namespace directory is created by the tenant's first page in it, so its absence is the normal state
        except Exception:
            continue
        for fn in names:
            if not fn.endswith(".json"):
                continue
            path = os.path.join(d, fn)
            try:
                st = os.stat(path)
            except Exception:
                # T1125: listdir just SAW this file, so failing to stat it is not
                # "it isn't there". The page drops out of the inventory and reads
                # as one that does not exist -- T944's 28-of-36 exactly, and this
                # inventory is what an operator uses to decide what to delete.
                swallow("unlinked_pages._page_files", tenant_id=tenant_id,
                        namespace=ns, filename=fn)
                continue
            out.setdefault(fn[:-5], {})[ns] = (st.st_size, int(st.st_mtime))
    return out


def _usage_summary(tenant_id):
    """{page_id: {"fields": n, "tables": [ids]}} from the RAW reverse index.

    Deliberately the raw index rather than the filtered view: these pages are
    exactly the ones the filtered view drops, so filtering here would report
    every orphan as empty."""
    fields, tables = {}, {}
    try:
        idx = _get_index(tenant_id)
    except Exception:
        swallow("unlinked_pages._usage_summary")
        return {}
    for key, usages in (idx.get("fields") or {}).items():
        for u in usages:
            if u.get("source") == "page" and u.get("page_id"):
                fields.setdefault(u["page_id"], set()).add(key)
    for tid, usages in (idx.get("tables") or {}).items():
        for u in usages:
            if u.get("source") == "page" and u.get("page_id"):
                tables.setdefault(u["page_id"], set()).add(tid)
    return {pid: {"fields": len(fields.get(pid, ())),
                  "tables": sorted(tables.get(pid, ()))}
            for pid in set(fields) | set(tables)}


def _sidebar_leftovers(tenant_id):
    """Traces a removed nav entry leaves behind: its icon and its legacy slug.

    They are what makes an orphan recognisable months later -- pg_f7d108 is
    unreadable, "prv_bom with a Layers icon" is not."""
    icons, legacy = {}, {}
    for ns in _NAMESPACES:
        d = sidebar_config_dir(tenant_id, ns)
        sub_icons = _safe_load_json(os.path.join(d, "sub_icons.json"))
        if isinstance(sub_icons, dict):
            for pid, icon in sub_icons.items():
                if icon:
                    icons.setdefault(pid, icon)
        mapping = _safe_load_json(os.path.join(d, "pg_mapping.json"))
        if isinstance(mapping, dict):
            for slug, pid in mapping.items():
                if isinstance(pid, str):
                    legacy.setdefault(pid, slug)
    return icons, legacy


def unlinked_pages(tenant_id):
    """Every page config with no sidebar entry, newest write first.

    Each row carries enough to decide WITHOUT opening the file: how big it is,
    when it was last written, whether draft and live still agree, how much data
    it references, and the traces of the nav entry it used to hang off."""
    in_menu = sidebar_page_map(tenant_id)
    files = _page_files(tenant_id)
    usage = _usage_summary(tenant_id)
    icons, legacy = _sidebar_leftovers(tenant_id)
    names = tenant_table_names(tenant_id)

    rows = []
    for page_id, per_ns in files.items():
        if page_id in in_menu:
            continue
        sizes = {ns: v[0] for ns, v in per_ns.items()}
        use = usage.get(page_id) or {"fields": 0, "tables": []}
        rows.append({
            "page_id":     page_id,
            "namespaces":  sorted(per_ns.keys()),
            "bytes":       max(sizes.values()) if sizes else 0,
            "updated_at":  max(v[1] for v in per_ns.values()) if per_ns else None,
            # draft and live disagreeing means an unpublished edit is stranded
            # in there too -- worth seeing before anyone deletes anything.
            "same_in_both": len(per_ns) == 2 and len(set(sizes.values())) == 1,
            "field_count": use["fields"],
            "tables":      [{"table_id": t, "name": names.get(t)} for t in use["tables"]],
            "icon":        icons.get(page_id),
            "legacy_slug": legacy.get(page_id),
            # The SPA catch-all serves /panel/* ONLY (main.py) and the router
            # runs with basename="/panel", so a bare "/<page_id>" hits FastAPI
            # and answers {"detail":"Not Found"} -- which is exactly what the
            # first version of this endpoint handed the UI (T1084 S2c).
            "url":         f"/panel/{page_id}",
        })
    rows.sort(key=lambda r: (r["updated_at"] or 0), reverse=True)
    return rows


def delete_unlinked_page(tenant_id, page_id):
    """Delete one unlinked page config from BOTH namespaces, after backing it
    up, and clear the traces its nav entry left behind.

    Refuses anything still reachable: a page_id present in sidebar_page_map is
    either a real nav entry or a built-in (home / default), and neither is this
    function's business. That check is also what keeps a crafted page_id from
    deleting a live page.

    The backup is not decoration. Panel config has no trash -- "Recently
    deleted" is the Baserow trash and covers rows, fields and tables -- and
    page_configs/.history exists but ships empty, so without a copy this would
    be the one irreversible delete in the product. Each namespace's file is
    written to .history/<page_id>.<epoch>.json before it is removed.

    Returns what actually happened, per namespace, so the caller can report it
    rather than assume."""
    tenant_id = (tenant_id or "").strip()
    page_id = (page_id or "").strip()
    if not page_id or "/" in page_id or "\\" in page_id or page_id.startswith("."):
        raise ValueError("invalid page id")
    if page_id in sidebar_page_map(tenant_id):
        raise ValueError("page is in the menu (or built-in) -- not an orphan")

    stamp = int(time.time())
    removed, backups = [], []
    for ns in _NAMESPACES:
        path = os.path.join(page_configs_dir(tenant_id, ns), f"{page_id}.json")
        if not os.path.isfile(path):
            continue
        hist_dir = os.path.join(page_configs_dir(tenant_id, ns), ".history")
        try:
            os.makedirs(hist_dir, exist_ok=True)
            data = _safe_load_json(path)
            backup = os.path.join(hist_dir, f"{page_id}.{stamp}.json")
            write_json_atomic(backup, data, ensure_ascii=False, indent=2)
            backups.append(backup)
        except Exception:
            # No backup, no delete: an unrecoverable delete is worse than a
            # leftover file, and the row simply stays in the list.
            swallow("unlinked_pages.delete_backup")
            continue
        try:
            os.remove(path)
            removed.append(ns)
        except Exception:
            swallow("unlinked_pages.delete_remove")

    cleaned = _clear_sidebar_leftovers(tenant_id, page_id) if removed else {}
    return {"page_id": page_id, "removed": removed,
            "backups": len(backups), "cleaned": cleaned}


def _clear_sidebar_leftovers(tenant_id, page_id):
    """Drop the deleted page from sub_icons.json and pg_mapping.json (T1084 S3).

    These two outlive the nav entry: northwind still carried a Layers icon and the
    legacy slug prv_bom for a page whose sub disappeared on 2026-08-04. Left
    alone after a delete they would point at a file that no longer exists."""
    out = {}
    for ns in _NAMESPACES:
        d = sidebar_config_dir(tenant_id, ns)
        for fname, drop in (("sub_icons.json", "key"), ("pg_mapping.json", "value")):
            path = os.path.join(d, fname)
            data = _safe_load_json(path)
            if not isinstance(data, dict):
                continue
            if drop == "key":
                pruned = {k: v for k, v in data.items() if k != page_id}
            else:
                pruned = {k: v for k, v in data.items() if v != page_id}
            if len(pruned) == len(data):
                continue
            try:
                write_json_atomic(path, pruned, ensure_ascii=False, indent=2)
                out[f"{ns}/{fname}"] = len(data) - len(pruned)
            except Exception:
                swallow("unlinked_pages.clear_leftovers")
    return out


# ---------------------------------------------------------------------------
# T1809: the MIRROR of everything above. `unlinked_pages` answers "which page
# files hang off no nav entry"; this answers "which nav entries hang off no page
# file". The two questions look symmetric and their failure modes are not.
#
# An unlinked page is INVISIBLE: nobody meets it by accident, and the cost is a
# file nobody can reach. A dangling nav entry is the opposite -- it is VISIBLE,
# in the menu, and clicking it does not look broken. `router_pageconfig.get_page_config`
# answers a missing file with `default_v3_page(page_id)`, deliberately (T44 S8:
# a page is born on first open and saved on first edit), so the reader gets
# "This page is still empty -- nothing has been added to it yet". That sentence
# is TRUE of a page somebody published empty and FALSE of a nav entry whose page
# was deleted, and the two are indistinguishable from the outside. Nobody reports
# it, because nothing looks wrong: it reads as work the owner has not done yet.
#
# Measured 2026-09-22 across all 17 tenants on production: `northwind` is the only one
# with any (3 of 50 nav entries), every other tenant reports zero. So this is a
# REPORT, not a sweeper -- the same conclusion T1084 reached for the inverse, and
# for the same reason: at this rate a person deciding per row is cheaper and
# safer than a rule guessing.
#
# Read-only, and with no delete twin on purpose. Removing a nav entry means
# editing full_config.json, which the nav editor already does -- a second writer
# for one row would be a second way to get the menu wrong.


def dangling_nav_entries(tenant_id):
    """Every sidebar entry whose page config does not exist in either namespace.

    Membership comes from `sidebar_page_map` -- the same map `unlinked_pages`
    uses, so the two can never disagree about what "in the menu" means, and the
    built-in pages (home, default) it seeds are excluded here rather than
    re-derived. The per-namespace annotation below is the only place this module
    opens full_config itself, and it is metadata, not the definition: an entry
    present only in draft disappears when the interface is published, which is a
    different repair from one that is live."""
    in_menu = sidebar_page_map(tenant_id)
    files = _page_files(tenant_id)
    icons, legacy = _sidebar_leftovers(tenant_id)
    per_ns = _nav_entry_namespaces(tenant_id)

    rows = []
    for page_id, where in in_menu.items():
        if page_id in BUILTIN_PAGE_LABELS or page_id in files:
            continue
        rows.append({
            "page_id":    page_id,
            "section":    where.get("section"),
            "label":      where.get("subsection") or page_id,
            "namespaces": sorted(per_ns.get(page_id, ())),
            "icon":       icons.get(page_id),
            "legacy_slug": legacy.get(page_id),
        })
    # Stable order: by section, then by the label a person actually reads.
    rows.sort(key=lambda r: ((r["section"] or ""), (r["label"] or "")))
    return rows


def _nav_entry_namespaces(tenant_id):
    """{page_id: {namespaces whose full_config lists it}}.

    Annotation only -- see `dangling_nav_entries`. A tenant whose namespaces
    collapse to one file reports that one namespace for every entry, which is
    correct rather than special-cased."""
    out = {}
    for ns in _NAMESPACES:
        cfg = _safe_load_json(os.path.join(sidebar_config_dir(tenant_id, ns),
                                           "full_config.json"))
        if not isinstance(cfg, dict):
            continue
        for sec in cfg.get("sections") or []:
            for sub in sec.get("subs") or []:
                sid = sub.get("id")
                if sid:
                    out.setdefault(sid, set()).add(ns)
    return out


# ---------------------------------------------------------------------------
# T1859 S2: pages that go away WITH the next Publish.
#
# Deleting a section in the nav editor used to leave its pages behind as
# orphans (measured on northwind 2026-10-12: two sections gone, their page configs
# still in draft AND live, and Health listing twelve unrepairable rows for
# them). The maintainer's decision (2026-10-12): the pages disappear TOGETHER WITH
# PUBLISH, not before -- until then LIVE still shows the section and still
# serves the page, so removing the file earlier would break what end users see.
#
# So the nav editor only records the intent here, and Publish executes it after
# the draft->live swap, through `delete_unlinked_page` (backup into .history,
# sub_icons/pg_mapping cleanup) -- never a second deleter. Its guard stays as it
# is: after the swap a page that left the draft menu has left the live one too,
# so it passes; a page somebody put back into the menu is refused, skipped and
# reported, and Publish carries on.
#
# WHERE the list lives: the DRAFT namespace root, beside the subdirs rather than
# inside sidebar_config/. Publish swaps whole subdirs and freezes each into
# versions/, so a list inside sidebar_config would be copied into live and into
# every snapshot (a rollback would restore an old to-do list), and clearing it
# after a publish would leave draft != live -- an "unpublished change" the
# moment the publish finished. The draft root is touched by neither.

_PENDING_NAME = "pending_page_deletes.json"
_PENDING_LOCK = threading.Lock()


def pending_page_deletes_path(tenant_id):
    d = os.path.join(tenant_data_root(tenant_id), NS_DRAFT)
    os.makedirs(d, exist_ok=True)
    return os.path.join(d, _PENDING_NAME)


def read_pending_page_deletes(tenant_id):
    """{"pending": [page ids], "skipped": [{"page_id", "reason"}]} -- empty lists
    when nothing was ever recorded."""
    data = _safe_load_json(pending_page_deletes_path(tenant_id))
    if not isinstance(data, dict):
        data = {}
    pending = [p for p in (data.get("pending") or []) if isinstance(p, str)]
    skipped = [x for x in (data.get("skipped") or []) if isinstance(x, dict)]
    return {"pending": pending, "skipped": skipped}


def _valid_page_id(page_id):
    return (isinstance(page_id, str) and page_id and "/" not in page_id
            and "\\" not in page_id and not page_id.startswith(".")
            and page_id not in BUILTIN_PAGE_LABELS)


def _draft_menu_ids(tenant_id):
    """Page ids the DRAFT menu lists. Not sidebar_page_map: that one unions draft
    and live, and live keeps the deleted section until Publish -- so it would
    report every pending page as "back in the menu" the moment it was queued."""
    return {pid for pid, nss in _nav_entry_namespaces(tenant_id).items() if NS_DRAFT in nss}


def sync_pending_page_deletes(tenant_id, add=()):
    """Queue `add` for deletion at the next Publish and drop every queued id the
    draft menu lists again (restored by undo, re-added), so the list never claims
    a page will go that will not. Called on EVERY sidebar save. Returns the
    pending list as written."""
    with _PENDING_LOCK:
        cur = read_pending_page_deletes(tenant_id)
        in_draft = _draft_menu_ids(tenant_id)
        pending = list(cur["pending"])
        for pid in add or ():
            if _valid_page_id(pid) and pid not in pending:
                pending.append(pid)
        kept = [p for p in pending if p not in in_draft]
        if kept != cur["pending"]:
            write_json_atomic(pending_page_deletes_path(tenant_id),
                              {"pending": kept, "skipped": cur["skipped"]},
                              ensure_ascii=False, indent=2)
        return kept


def apply_pending_page_deletes(tenant_id):
    """Run by Publish AFTER the draft->live swap. Deletes every queued page with
    `delete_unlinked_page` and reports what actually happened -- read from its
    return value, never assumed. A refusal (the page is in the menu again) or a
    page with no file is skipped and logged; it never stops the Publish. The
    list is then cleared, keeping only this run's skipped ids with their reason
    (they are NOT retried: a page that came back to the menu must not be deleted
    by a later publish nobody connected to this one)."""
    with _PENDING_LOCK:
        cur = read_pending_page_deletes(tenant_id)
        if not cur["pending"]:
            return {"deleted": [], "skipped": []}
        deleted, skipped = [], []
        for pid in cur["pending"]:
            try:
                res = delete_unlinked_page(tenant_id, pid)
            except ValueError as e:
                log.warning("T1859 publish: page %s not deleted (%s), tenant=%s", pid, e, tenant_id)
                skipped.append({"page_id": pid, "reason": str(e)})
                continue
            if res.get("removed"):
                deleted.append({"page_id": pid, "removed": res["removed"],
                                "backups": res.get("backups", 0)})
            else:
                log.warning("T1859 publish: page %s had no file to delete, tenant=%s", pid, tenant_id)
                skipped.append({"page_id": pid, "reason": "no page file (or backup failed)"})
        write_json_atomic(pending_page_deletes_path(tenant_id),
                          {"pending": [], "skipped": skipped},
                          ensure_ascii=False, indent=2)
        return {"deleted": deleted, "skipped": skipped}
