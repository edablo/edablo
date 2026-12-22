#!/usr/bin/env python3
# SPDX-License-Identifier: AGPL-3.0-or-later
"""T2407: revoke "Send email (edablo)" keys that no automation step carries any more.

Until T2407, deleting a whole automation (DELETE /api/automations/{id}) left the
X-Automation-Key of each of its mail steps live in panel.automation_keys; only
deleting a single step revoked it. Such a key still sends mail through
/api/automations/email for its company.

A key is an ORPHAN when its digest matches no X-Automation-Key header of a
non-deleted step of a non-deleted workflow. Keys held only by steps in Baserow's
trash count as orphans: a workflow restored from the trash would then need its
mail step re-added (the step answers 401, nothing is sent by mistake).

Measured on LIVE 2026-12-17 (read-only): 19 live mail keys, 2 held by a live
step, 16 held only by trashed workflows (demo-ux), 1 held by nothing (trial6).

Usage:
  revoke_orphan_automation_keys.py              # dry run: counts per company
  revoke_orphan_automation_keys.py --list       # dry run + key ids and prefixes
  revoke_orphan_automation_keys.py --apply      # revokes (sets revoked_at)
"""
import argparse
import os
import sys

sys.path.insert(0, os.path.abspath(os.path.join(os.path.dirname(__file__), "..", "..")))

from backend.pg import pg_connect   # noqa: E402

ORPHANS_SQL = """
WITH node_keys AS (
  SELECT encode(sha256(trim(both '''' from (h.value::json->>'f'))::bytea), 'hex') AS sha
    FROM integrations_httpheader h
    JOIN automation_automationnode n ON n.service_id = h.service_id
    JOIN automation_automationworkflow w ON w.id = n.workflow_id
   WHERE h.key = 'X-Automation-Key' AND NOT n.trashed AND NOT w.trashed)
SELECT k.id, k.tenant_id, k.token_prefix, k.label
  FROM panel.automation_keys k
 WHERE k.scope = 'email' AND k.revoked_at IS NULL
   AND NOT EXISTS (SELECT 1 FROM node_keys nk WHERE nk.sha = k.token_sha256)
 ORDER BY k.tenant_id, k.id
"""


def find_orphans(cur):
    cur.execute(ORPHANS_SQL)
    return cur.fetchall()


def count_active(cur):
    cur.execute("SELECT count(*) FROM panel.automation_keys WHERE scope = 'email' AND revoked_at IS NULL")
    return int(cur.fetchone()[0])


def main(argv=None):
    ap = argparse.ArgumentParser()
    ap.add_argument("--apply", action="store_true", help="revoke (default: dry run)")
    ap.add_argument("--list", action="store_true", help="print key ids and prefixes")
    args = ap.parse_args(argv)
    conn = pg_connect(connect_timeout=5)
    try:
        with conn, conn.cursor() as cur:
            rows = find_orphans(cur)
            per = {}
            for _id, tid, _p, _l in rows:
                per[tid] = per.get(tid, 0) + 1
            print(f"orphan mail keys: {len(rows)}" + (" (dry run)" if not args.apply else ""))
            for tid in sorted(per):
                print(f"  {tid:<20} {per[tid]}")
            if args.list:
                for _id, tid, prefix, label in rows:
                    print(f"  id={_id} {tid} {prefix or '?'}... {label or ''}")
            held = count_active(cur) - len(rows)
            print(f"mail keys held by a live step: {held}")
            if args.apply and rows and held <= 0:
                # T2448: a changed header format (or a changed join) makes EVERY key look
                # orphaned; not one live key found = the query is wrong, not the keys.
                print("REFUSED: no key at all is held by a live step - the match is probably "
                      "broken (header format changed?). Nothing revoked.", file=sys.stderr)
                return 2
            if args.apply and rows:
                cur.execute("UPDATE panel.automation_keys SET revoked_at = now() "
                            "WHERE id = ANY(%s) AND revoked_at IS NULL",
                            ([r[0] for r in rows],))
                print(f"revoked: {cur.rowcount}")
    finally:
        conn.close()
    return 0


if __name__ == "__main__":
    sys.exit(main())
