#!/usr/bin/env python3
# SPDX-License-Identifier: AGPL-3.0-or-later
"""backend/scripts/demo_reset.py -- T828 S4: put a demo tenant back the way it
started, without touching the panel someone polished for the last presentation.

WHY IT EXISTS. A demo is a place people click: rows get edited, statuses get
dragged across a kanban, a delivery gets marked done. The next presentation
then opens on a board that tells last week's story, and the dates have drifted
past -- every seed puts its dates RELATIVE to the run, so a tenant seeded three
weeks ago shows an empty "this week" and a pile of overdue.

WHAT IT DOES. Deletes every row of the tenant's DOMAIN tables (never the users
table -- the owner and the demo login survive), then re-runs that tenant's seed
so the rows come back dated from today. Page configs are NOT rewritten unless
you ask: `DEMO_SEED_SKIP_CONFIGS=1` is set for the seed run, because a demo
tenant is the one place a page gets improved by hand between demos, and
demo-catering's `pg_d0c006` was edited in the Designer on 2026-08-21. Pass
--configs to rewrite them anyway.

--rebuild (T2369) drops the domain TABLES instead of only their rows, for the one
case rows cannot cover: the seed itself changed its table or field names. It
implies --configs, because every page points at table ids that no longer exist.

THE GUARD IS THE POINT. This script deletes rows for a living. It refuses any
tenant id that does not start with `demo-`, refuses one that is not in the
registry, and refuses one it has no seed for -- so a mistyped argument cannot
reach a client tenant. It also prints what it is about to destroy and requires
--yes to proceed.

  cd /path/to/edablo && set -a && . ./.env && set +a \
    && PANEL_DATA_DIR=/path/to/edablo-data \
       python3 backend/scripts/demo_reset.py demo-marketing --yes
"""

import os
import runpy
import sys
import time

# T1807: the repo root, derived from THIS file. It used to be the literal
# "/path/to/edablo", which is the development machine -- a directory that
# does NOT exist on the production host since the T1628 split, and production is
# where the demo tenants' data actually lives. A seed that cannot run where the
# data is cannot fix anything.
sys.path.insert(0, os.path.dirname(os.path.dirname(
    os.path.dirname(os.path.realpath(__file__)))))
sys.path.insert(0, os.path.dirname(os.path.realpath(__file__)))

from fastapi import HTTPException                   # noqa: E402

from backend import tenant_manager as tm            # noqa: E402
from backend.baserow_admin import _br_j             # noqa: E402

HERE = os.path.dirname(os.path.realpath(__file__))

# tenant id -> the seed that owns it. A tenant absent from this map cannot be
# reset: without its seed there is nothing to put back, and emptying the tables
# would leave a demo that is merely broken.
SEEDS = {
    "demo-rental":   "seed_demo_rental.py",
    "demo-ux":        "seed_demo_ux.py",   # T2024: the UX-audit copy, reset after every session
    "demo-public":    "seed_demo_public.py",   # T2386: the public demo, reset every night
    "demo-rental":    "seed_demo_northfield.py",   # T2396: the rental demo built from the story generator
}


def _domain_tables(app_id, users_tid):
    out = []
    for t in _br_j(f"/api/database/tables/database/{int(app_id)}/") or []:
        if int(t["id"]) == int(users_tid):
            continue
        out.append((t["id"], t["name"]))
    return out


def _row_ids(tid):
    ids, page = [], 1
    while True:
        r = _br_j(f"/api/database/rows/table/{int(tid)}/?size=200&page={page}")
        got = r.get("results") or []
        ids += [x["id"] for x in got]
        if len(got) < 200:
            return ids
        page += 1


def _drop_table(app_id, tid, wait=300):
    """Baserow can need longer than one request to drop a big table and still finish it
    (T2396 S8: Bookings, 2264 rows). Stopping there left the tenant half taken down, so
    after a 502 the answer is whether the table is gone, not how long the request took."""
    try:
        _br_j(f"/api/database/tables/{int(tid)}/", "DELETE")
        return
    except HTTPException as e:
        if e.status_code != 502:
            raise
        end = time.monotonic() + wait
        while time.monotonic() < end:
            time.sleep(5)
            left = _br_j(f"/api/database/tables/database/{int(app_id)}/") or []
            if int(tid) not in {int(t["id"]) for t in left}:
                return
        raise


def _delete_rows(tid, ids):
    for i in range(0, len(ids), 100):
        _br_j(f"/api/database/rows/table/{int(tid)}/batch-delete/", "POST",
              {"items": ids[i:i + 100]})


def _story_seed(tenant):
    """(seed module, its tenant) for the demos built from the story generator, else None."""
    if tenant not in ("demo-rental", "demo-public"):
        return None
    import seed_demo_northfield as N
    if tenant == "demo-rental":
        return N, N.CFG
    import seed_demo_public as P
    return N, P.CFG


def main(argv=None):
    argv = list(sys.argv[1:] if argv is None else argv)
    if not argv:
        print(__doc__.strip().split("\n\n")[0])
        print("\nusage: demo_reset.py <demo-tenant-id> [--yes] [--configs] [--rebuild]")
        print("known:", ", ".join(sorted(SEEDS)))
        return 2
    tenant = argv[0]
    confirm = "--yes" in argv
    rebuild = "--rebuild" in argv
    # The public demo's pages belong to its seed, nobody polishes them in the Designer, and
    # the seed makes the No. fields afresh: pages left alone would name fields that are gone.
    with_configs = "--configs" in argv or rebuild or tenant == "demo-public"

    if not tenant.startswith("demo-"):
        print(f"REFUSED: {tenant!r} is not a demo tenant (id must start with 'demo-').")
        return 1
    if tenant not in SEEDS:
        print(f"REFUSED: no seed registered for {tenant!r}. Known: {', '.join(sorted(SEEDS))}")
        return 1
    rec = tm.get_tenant(tenant)
    if not rec:
        print(f"REFUSED: {tenant!r} is not in the tenant registry.")
        return 1
    app_id = int(rec.get("baserow_app_id"))
    users_tid, _ = tm.tenant_users_table(tenant)
    if not users_tid:
        print(f"REFUSED: cannot resolve the users table for {tenant!r}; "
              "without it this script cannot tell which table to spare.")
        return 1

    tables = _domain_tables(app_id, users_tid)
    counts = [(tid, name, len(_row_ids(tid))) for tid, name in tables]
    total = sum(c for _, _, c in counts)
    print(f"tenant {tenant!r} (app {app_id}), users table {users_tid} will be SPARED")
    for tid, name, n in counts:
        print(f"  {name:<24} id={tid:<6} {n:>4} row(s) -> {'DROP TABLE' if rebuild else 'delete'}")
    print(f"  TOTAL {total} row(s) across {len(counts)} table(s)")
    print(f"  page configs: {'REWRITTEN by the seed' if with_configs else 'left alone'}")
    if not confirm:
        print("\nnothing done -- re-run with --yes to proceed")
        return 0

    story = _story_seed(tenant)
    if story:                        # everything that can refuse does so while the rows still stand (T2396 S7)
        seed_mod, cfg = story
        if cfg.public_demo and not cfg.demo_login_password:
            print("REFUSED: DEMO_LOGIN_PASSWORD is empty, the public demo would have no sign-in.")
            return 1
        seed_mod.checked_story()
        import seed_demo_northfield_s5 as S5
        S5.stop(cfg, {name: tid for tid, name in tables})    # or every deleted row runs an automation
    for tid, name, n in counts:
        if rebuild:
            _drop_table(app_id, tid)
            print(f"  - dropped {name!r}")
            continue
        if not n or story:           # a story seed empties its own tables, children first: parents first,
            continue                 # 100 bookings take their links along for longer than a request may last
        _delete_rows(tid, _row_ids(tid))
        print(f"  - emptied {name!r} ({n} rows)")

    if rebuild and counts:
        time.sleep(8)   # Baserow answers 409 while it is still letting go of the dropped tables
    seed = os.path.join(HERE, SEEDS[tenant])
    print(f"re-seeding from {os.path.basename(seed)} ...")
    if not with_configs:
        os.environ["DEMO_SEED_SKIP_CONFIGS"] = "1"
    sys.argv = [seed]
    try:
        runpy.run_path(seed, run_name="__main__")
    except SystemExit as e:
        if e.code:
            raise
    if tenant == "demo-public":
        _public_history(story[1])
    return 0


def _public_history(cfg):
    """Comments and a change history for the cards. The demo stands without them, so a
    failure here is a line in the log and not a failed reset."""
    import seed_demo_northfield_activity as activity
    try:
        refused = activity.history(cfg.tenant_id, f"https://{cfg.subdomain}.example.com", beta=False)
        print("activity:", "some edits were refused" if refused else "OK")
    except (Exception, SystemExit) as e:  # noqa: BLE001
        print(f"activity: NOT written ({e})")


if __name__ == "__main__":
    try:
        raise SystemExit(main())
    except SystemExit as e:
        # The seed ends with raise SystemExit(0); that is success, not an error.
        raise SystemExit(e.code if isinstance(e.code, int) else 0)
